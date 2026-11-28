"""Ubigeos (carga, listas en cascada, deducción desde Google), panel de tarifas con CSV y migración de zonas."""
import uuid
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

from apps.core.models import AuditLog
from apps.shipping import places
from apps.shipping import ubigeo as ubigeos
from apps.shipping.models import ShippingRate, Ubigeo
from apps.shipping.rates_admin import clean_alcance
from tests.factories import make_order, make_product

pytestmark = pytest.mark.django_db
D = Decimal
A = "/api/v1/admin/shipping-rates/"

CSV_UBIGEO = (
    "ubigeo,departamento,provincia,distrito\n"
    "150101,Lima,Lima,Lima\n150122,Lima,Lima,Miraflores\n150601,Lima,Huaral,Huaral\n"
    "040101,Arequipa,Arequipa,Arequipa\n040110,Arequipa,Arequipa,Miraflores\n"
    "070101,Callao,Callao,Callao\n080101,Cusco,Cusco,Cusco\n"
)


@pytest.fixture
def ubigeo_csv(tmp_path):
    f = tmp_path / "ubigeo.csv"
    f.write_text(CSV_UBIGEO, encoding="utf-8")
    return f


@pytest.fixture
def cargado(ubigeo_csv):
    call_command("load_ubigeo", file=str(ubigeo_csv), verbosity=0)


@pytest.fixture
def as_admin(api, admin_role):
    api.force_authenticate(admin_role)
    return api


# --- load_ubigeo ----------------------------------------------------------------------------------

def test_load_ubigeo_es_idempotente_y_sincroniza(ubigeo_csv, capsys):
    call_command("load_ubigeo", file=str(ubigeo_csv))
    assert "7 distritos, 5 provincias, 4 departamentos (7 nuevos, 0 actualizados, 0 quitados)" in capsys.readouterr().out
    call_command("load_ubigeo", file=str(ubigeo_csv))
    assert "(0 nuevos, 0 actualizados, 0 quitados)" in capsys.readouterr().out
    assert Ubigeo.objects.count() == 7

    ubigeo_csv.write_text(CSV_UBIGEO.replace("Huaral,Huaral", "Huaral,Huaral Centro").replace("080101,Cusco,Cusco,Cusco\n", ""), encoding="utf-8")
    call_command("load_ubigeo", file=str(ubigeo_csv))
    assert "(0 nuevos, 1 actualizados, 1 quitados)" in capsys.readouterr().out
    assert Ubigeo.objects.get(codigo="150601").distrito == "Huaral Centro" and not Ubigeo.objects.filter(codigo="080101").exists()


def test_load_ubigeo_rechaza_archivos_malos(tmp_path):
    from django.core.management import CommandError

    for body in ("codigo,nombre\n1,x\n", "ubigeo,departamento,provincia,distrito\n15012,Lima,Lima,Miraflores\n",
                 "ubigeo,departamento,provincia,distrito\n150122,Lima,Lima,Miraflores\n150122,Lima,Lima,Otra\n"):
        f = tmp_path / "u.csv"
        f.write_text(body, encoding="utf-8")
        with pytest.raises(CommandError):
            call_command("load_ubigeo", file=str(f), verbosity=0)
    assert not Ubigeo.objects.exists()


def test_el_csv_del_repo_tiene_todo_el_peru():
    call_command("load_ubigeo", verbosity=0)
    codes = list(Ubigeo.objects.values_list("codigo", flat=True))
    assert len(codes) == 1891 and len({c[:2] for c in codes}) == 25 and len({c[:4] for c in codes}) == 196
    assert Ubigeo.objects.get(codigo="070107").distrito == "Mi Perú"
    assert Ubigeo.objects.get(codigo="150135").distrito == "San Martín de Porres"


# --- Listas en cascada ----------------------------------------------------------------------------

def test_listas_en_cascada_con_cache(api, cargado):
    r = api.get("/api/v1/ubigeo/departamentos/")
    assert r.status_code == 200 and "max-age=86400" in r["Cache-Control"]
    assert [d["nombre"] for d in r.json()] == ["Arequipa", "Callao", "Cusco", "Lima"]
    assert api.get("/api/v1/ubigeo/departamentos/15/provincias/").json() == [{"codigo": "1506", "nombre": "Huaral"}, {"codigo": "1501", "nombre": "Lima"}]
    assert api.get("/api/v1/ubigeo/provincias/1501/distritos/").json() == [{"codigo": "150101", "nombre": "Lima"}, {"codigo": "150122", "nombre": "Miraflores"}]
    assert api.get("/api/v1/ubigeo/150122/").json() == {"codigo": "150122", "departamento": "Lima", "provincia": "Lima", "distrito": "Miraflores"}
    assert api.get("/api/v1/ubigeo/departamentos/99/provincias/").status_code == 404
    assert api.get("/api/v1/ubigeo/999999/").status_code == 404


def test_la_cache_se_renueva_al_recargar(api, cargado, ubigeo_csv):
    assert len(api.get("/api/v1/ubigeo/departamentos/").json()) == 4
    ubigeo_csv.write_text(CSV_UBIGEO + "250101,Ucayali,Coronel Portillo,Callería\n", encoding="utf-8")
    call_command("load_ubigeo", file=str(ubigeo_csv), verbosity=0)
    assert len(api.get("/api/v1/ubigeo/departamentos/").json()) == 5


@pytest.mark.parametrize("dep, prov, dist, esperado", [
    ("Lima", "Lima", "Miraflores", "150122"),
    ("Provincia de Lima", "Lima Province", "MIRAFLORES", "150122"),
    ("Arequipa", "Arequipa", "Miraflores", "040110"),
    ("", "", "Miraflores", None),  # hay dos Miraflores: se deja elegir a la clienta
    ("Lima", "Lima", "Cercado de Lima", "150101"),
    ("Provincia Constitucional del Callao", "Callao", "Callao", "070101"),
    ("Lima", "Lima", "Distrito inventado", None),
])
def test_deducir_el_ubigeo_desde_los_nombres(cargado, dep, prov, dist, esperado):
    assert ubigeos.resolve(dep, prov, dist) == esperado


def test_la_sugerencia_de_google_preselecciona_el_ubigeo(api, cargado, monkeypatch, settings):
    settings.GOOGLE_PLACES_KEY = "llave"
    monkeypatch.setattr(places, "_request_json", lambda *a, **k: {
        "formattedAddress": "Av. Larco 345, Miraflores 15074, Perú",
        "addressComponents": [
            {"longText": "Miraflores", "types": ["locality"]},
            {"longText": "Lima", "types": ["administrative_area_level_2"]},
            {"longText": "Lima Province", "types": ["administrative_area_level_1"]},
        ],
    })
    r = api.get("/api/v1/places/detail/", {"id": "ChIJabcdefghij12345", "session": str(uuid.uuid4())})
    assert r.json()["ubigeo"] == "150122"


# --- Panel: permisos ----------------------------------------------------------------------------

def nueva(**kw):
    return {"nombre": "Olva Arequipa", "metodo": "courier_provincia", "alcance": "04", "courier": "Olva", "costo": "15", "plazo_dias": 3, **kw}


def test_la_administradora_gestiona_tarifas(as_admin, cargado):
    r = as_admin.post(A, nueva(), format="json")
    assert r.status_code == 201, r.json()
    data = r.json()
    assert data["alcance_nombre"] == "Arequipa" and data["usada"] is False
    pk = data["id"]
    assert as_admin.patch(f"{A}{pk}/", {"alcance": "40101", "costo": "13.50"}, format="json").json()["alcance"] == "040101"
    assert as_admin.get(A).json()[0]["alcance_nombre"] == "Arequipa › Arequipa › Arequipa"
    assert as_admin.delete(f"{A}{pk}/").status_code == 204
    assert AuditLog.objects.filter(modelo="shipping.ShippingRate").count() == 3


def test_el_staff_no_puede_ver_ni_editar_tarifas(api, staff_role, cargado):
    rate = ShippingRate.objects.create(nombre="Delivery", metodo="delivery_lima", alcance="1501", costo=D("10"))
    api.force_authenticate(staff_role)
    assert api.get(A).status_code == 403
    assert api.post(A, nueva(), format="json").status_code == 403
    assert api.patch(f"{A}{rate.pk}/", {"costo": "1"}, format="json").status_code == 403
    assert api.delete(f"{A}{rate.pk}/").status_code == 403
    assert api.get(f"{A}export/").status_code == 403
    assert api.post(f"{A}import/", {"archivo": SimpleUploadedFile("t.csv", b"alcance,metodo,nombre,costo_base\n")}, format="multipart").status_code == 403
    assert api.get("/api/v1/admin/me/").json()["permisos"]["shipping.change_shippingrate"] is False
    rate.refresh_from_db()
    assert rate.costo == D("10")


def test_anonimas_no_entran(api):
    assert api.get(A).status_code in (401, 403)


@pytest.mark.parametrize("payload, campo", [
    (nueva(alcance="123"), "alcance"),
    (nueva(alcance="99"), "alcance"),  # no existe ese departamento
    (nueva(metodo="recojo"), "alcance"),  # el recojo no depende del destino
    (nueva(costo="-5"), "costo"),
    (nueva(nombre="  "), "nombre"),
])
def test_el_panel_valida_las_tarifas(as_admin, cargado, payload, campo):
    r = as_admin.post(A, payload, format="json")
    assert r.status_code == 400 and campo in r.json()


def test_no_se_duplican_tarifas_activas_del_mismo_destino_metodo_y_courier(as_admin, cargado):
    assert as_admin.post(A, nueva(), format="json").status_code == 201
    assert as_admin.post(A, nueva(courier="olva "), format="json").status_code == 400
    assert as_admin.post(A, nueva(activa=False), format="json").status_code == 201  # inactiva sí
    assert as_admin.post(A, nueva(courier="Shalom"), format="json").status_code == 201


def test_una_tarifa_usada_en_pedidos_no_se_borra(as_admin):
    rate = ShippingRate.objects.create(nombre="Delivery", metodo="delivery_lima", alcance="1501", costo=D("10"))
    _, (v,) = make_product(stock_units=1)
    order = make_order(v)
    order.zona_envio = rate
    order.save()
    assert as_admin.delete(f"{A}{rate.pk}/").status_code == 409
    assert as_admin.get(A).json()[0]["usada"] is True


# --- Panel: CSV ---------------------------------------------------------------------------------

def subir(api, text, encoding="utf-8"):
    return api.post(f"{A}import/", {"archivo": SimpleUploadedFile("tarifas.csv", text.encode(encoding), content_type="text/csv")}, format="multipart")


def test_importar_crea_y_actualiza_tarifas(as_admin, cargado):
    existente = ShippingRate.objects.create(nombre="Shalom", metodo="courier_provincia", alcance="04", courier="Shalom", costo=D("20"))
    csv_text = (
        "alcance,metodo,courier,nombre,costo_base,incluye_kg,costo_kg_adicional,plazo_dias,gratis_desde,activa\n"
        "4,courier_provincia,Shalom,Shalom (agencia),14.50,1,3.5,3,,si\n"  # Excel le quitó el cero: es 04
        "1501,delivery,,Delivery en Lima,10,2,0,1,150,sí\n"
        ",recojo,,Recojo en Miraflores,0,,,,,si\n"
    )
    r = subir(as_admin, csv_text)
    assert r.status_code == 200, r.json()
    assert r.json() == {"creadas": 2, "actualizadas": 1}
    existente.refresh_from_db()
    assert existente.costo == D("14.50") and existente.nombre == "Shalom (agencia)" and existente.costo_kg_adicional == D("3.5") and existente.plazo_dias == 3
    lima = ShippingRate.objects.get(alcance="1501")
    assert lima.metodo == "delivery_lima" and lima.envio_gratis_desde == D("150") and lima.peso_base_kg == D("2")
    assert subir(as_admin, csv_text).json() == {"creadas": 0, "actualizadas": 3}  # volver a subirlo no duplica


def test_importar_acepta_punto_y_coma_y_coma_decimal_de_excel(as_admin, cargado):
    r = subir(as_admin, "alcance;metodo;courier;nombre;costo_base\n040101;courier_provincia;Olva;Olva Arequipa;12,50\n", encoding="cp1252")
    assert r.status_code == 200 and ShippingRate.objects.get().costo == D("12.50")


def test_importar_con_errores_no_guarda_nada_y_dice_la_fila(as_admin, cargado):
    csv_text = (
        "alcance,metodo,courier,nombre,costo_base,activa\n"
        "04,courier_provincia,Olva,Olva Arequipa,12,si\n"
        "99,courier_provincia,Olva,Olva X,12,si\n"
        "08,camion,,Camión,abc,quizas\n"
        "04,courier_provincia,olva,Olva repetida,13,si\n"
    )
    r = subir(as_admin, csv_text)
    assert r.status_code == 400
    errores = r.json()["errores"]
    assert any(e.startswith("Fila 3, alcance") for e in errores)
    assert any(e.startswith("Fila 4, activa") for e in errores)
    assert any(e.startswith("Fila 4, metodo") for e in errores)
    assert any(e.startswith("Fila 4, costo_base") for e in errores)
    assert any(e.startswith("Fila 5") and "fila 2" in e for e in errores)
    assert not ShippingRate.objects.exists()


def test_importar_rechaza_columnas_desconocidas(as_admin):
    r = subir(as_admin, "alcance,metodo,nombre,costo\n04,courier,Olva,12\n")
    assert r.status_code == 400 and "costo_base" in r.json()["errores"][0]


def test_exportar_e_importar_el_mismo_archivo(as_admin, cargado):
    ShippingRate.objects.create(nombre="=HYPERLINK(\"x\")", metodo="courier_provincia", alcance="04", courier="Olva", costo=D("12"), plazo_dias=3)
    ShippingRate.objects.create(nombre="Recojo", metodo="recojo", costo=D("0"), activa=False)
    r = as_admin.get(f"{A}export/")
    assert r.status_code == 200 and r["Content-Type"].startswith("text/csv") and "attachment" in r["Content-Disposition"]
    body = r.content.decode("utf-8-sig")
    assert body.splitlines()[0].startswith("id,alcance,lugar,metodo")
    assert "'=HYPERLINK" in body and ",Arequipa," in body  # sin fórmulas al abrir en Excel; con el nombre del lugar
    assert subir(as_admin, body).json() == {"creadas": 0, "actualizadas": 2}
    assert ShippingRate.objects.get(metodo="courier_provincia").nombre == '=HYPERLINK("x")'


@pytest.mark.parametrize("raw, esperado", [("4", "04"), ("401", "0401"), ("40101", "040101"), (" 15 01 ", "1501"), ("", ""), ("150122", "150122")])
def test_el_cero_inicial_que_borra_excel_se_recupera(raw, esperado):
    assert clean_alcance(raw) == esperado


# --- Migración de las zonas antiguas ----------------------------------------------------------------

@pytest.mark.django_db(transaction=True)
def test_la_migracion_convierte_las_zonas_en_tarifas_sin_romper_los_pedidos():
    executor = MigrationExecutor(connection)
    leaves = executor.loader.graph.leaf_nodes()
    before = [("shipping", "0001_initial"), ("orders", "0002_order_descuento_pen")]
    executor.migrate(before)
    try:
        old = executor.loader.project_state(before).apps
        Zone = old.get_model("shipping", "ShippingZone")
        Customer = old.get_model("accounts", "Customer")
        Order = old.get_model("orders", "Order")
        delivery = Zone.objects.create(nombre="Delivery en Lima", metodo="delivery_lima", costo=D("10"), cobertura="Lima Metropolitana", orden=1)
        recojo = Zone.objects.create(nombre="Recojo", metodo="recojo", costo=D("0"), instrucciones="Parque Kennedy", orden=2)
        provincias = Zone.objects.create(nombre="Envío a provincias", metodo="courier_provincia", costo=D("20"), courier="Shalom", activa=False, orden=3)
        cliente = Customer.objects.create(nombre="Ana", telefono="999999999")
        pedido = Order.objects.create(cliente=cliente, zona_envio_id=delivery.pk, envio_pen=D("10"), total_pen=D("110"))
    finally:
        executor = MigrationExecutor(connection)
        executor.migrate(leaves)

    rates = {r.pk: r for r in ShippingRate.objects.all()}
    assert set(rates) == {delivery.pk, recojo.pk, provincias.pk}
    assert rates[delivery.pk].alcance == "1501" and rates[delivery.pk].costo == D("10") and rates[delivery.pk].cobertura == "Lima Metropolitana"
    assert rates[recojo.pk].alcance == "" and rates[recojo.pk].instrucciones == "Parque Kennedy"
    assert rates[provincias.pk].alcance == "" and rates[provincias.pk].courier == "Shalom" and rates[provincias.pk].activa is False
    assert rates[provincias.pk].costo_kg_adicional == D("0") and rates[provincias.pk].peso_base_kg == D("1")
    from apps.orders.models import Order as NewOrder

    order = NewOrder.objects.get(pk=pedido.pk)
    assert order.zona_envio == rates[delivery.pk] and order.envio_pen == D("10") and order.ubigeo == ""
