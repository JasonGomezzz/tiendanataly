"""Página «Ventas» del panel: números, filtro de fechas, permisos y consultas sin N+1."""
from datetime import datetime, timedelta
from decimal import Decimal

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.orders.models import Order, OrderItem
from apps.orders.reports import sales_report
from tests.factories import make_customer, make_product, make_user

pytestmark = pytest.mark.django_db
URL = "/api/v1/admin/sales/"
E = Order.Estado


def addr(dep, prov, dist):
    return {"departamento": dep, "provincia": prov, "distrito": dist, "direccion": "Calle 123", "referencia": ""}


def make_sale(lines, *, estado, total, direccion=None, utm=("", "", ""), creado_en=None):
    order = Order.objects.create(
        cliente=make_customer(), estado=estado, total_pen=Decimal(total), subtotal_pen=sum((Decimal(p) * q for _, q, p in lines), Decimal("0")),
        direccion_entrega=direccion or {}, metodo_entrega="recojo" if not direccion else "delivery_lima",
        utm_source=utm[0], utm_medium=utm[1], utm_campaign=utm[2],
    )
    OrderItem.objects.bulk_create([
        OrderItem(pedido=order, variante=v, nombre_snapshot=v.producto.nombre, sku_snapshot=v.sku, precio_unitario=Decimal(p), cantidad=q)
        for v, q, p in lines
    ])
    if creado_en:
        Order.objects.filter(pk=order.pk).update(creado_en=creado_en)
    return order


@pytest.fixture
def ventas(db):
    """9 pedidos en los últimos 30 días (6 vendidos) y 1 vendido hace 40 días."""
    _, (a,) = make_product(slug="bolso-a", stock_units=0, precio=Decimal("100"))
    _, (b,) = make_product(slug="splash-b", stock_units=0, precio=Decimal("50"))
    ig, fb = ("instagram", "social", "black-friday"), ("facebook", "cpc", "black-friday")
    make_sale([(a, 2, "100")], estado=E.PAGADO, total="210", direccion=addr("Lima", "Lima", "Miraflores"), utm=ig)
    make_sale([(b, 1, "50")], estado=E.ENTREGADO, total="50", direccion=addr("  lima ", "LIMA", "MIRAFLORES "), utm=ig)
    make_sale([(a, 1, "100")], estado=E.PAGADO, total="120", direccion=addr("Arequipa", "Arequipa", "Cayma"))
    make_sale([(a, 1, "100")], estado=E.COMPRADO, total="100", direccion=addr("Áncash", "Huaraz", "Huaraz"))
    make_sale([(b, 1, "50")], estado=E.EN_LIMA, total="50", direccion=addr("ancash", "huaraz", "huaraz"))
    make_sale([(b, 2, "50")], estado=E.PAGADO, total="100", utm=fb)  # recojo: sin dirección
    make_sale([(a, 1, "100")], estado=E.PENDIENTE_PAGO, total="100", direccion=addr("Lima", "Lima", "Santiago de Surco"), utm=ig)
    make_sale([(a, 1, "100")], estado=E.EXPIRADO, total="100", direccion=addr("Lima", "Lima", "Surco"))
    make_sale([(a, 1, "100")], estado=E.CANCELADO, total="100", direccion=addr("Lima", "Lima", "Surco"), utm=("facebook", "cpc", ""))
    make_sale([(a, 5, "100")], estado=E.PAGADO, total="500", direccion=addr("Cusco", "Cusco", "Cusco"), creado_en=timezone.now() - timedelta(days=40))
    return a, b


@pytest.fixture
def as_admin(api, admin_role):
    api.force_authenticate(admin_role)
    return api


# --- Permisos ----------------------------------------------------------------------

def test_staff_recibe_403(api, staff_role):
    api.force_authenticate(staff_role)
    assert api.get(URL).status_code == 403


def test_clientas_y_anonimas_no_entran(api, customer_user):
    assert api.get(URL).status_code in (401, 403)
    api.force_authenticate(customer_user)
    assert api.get(URL).status_code == 403


def test_staff_sin_rol_no_entra(api):
    api.force_authenticate(make_user("suelta", staff=True))
    assert api.get(URL).status_code == 403


def test_administradora_y_superusuario_entran(api, admin_role, superuser):
    for user in (admin_role, superuser):
        api.force_authenticate(user)
        assert api.get(URL).status_code == 200


def test_con_2fa_activo_una_sesion_sin_verificar_no_entra(as_admin, settings):
    settings.ADMIN_REQUIRE_2FA = True
    assert as_admin.get(URL).status_code == 403


# --- Números -----------------------------------------------------------------------

def test_resumen_conversion_y_ticket_promedio(as_admin, ventas):
    data = as_admin.get(URL).json()
    r = data["resumen"]
    assert (r["pedidos_creados"], r["pedidos_pagados"], r["conversion_pct"]) == (9, 6, "66.7")
    assert (r["ingresos"], r["ticket_promedio"], r["unidades"]) == ("630.00", "105.00", 8)
    assert r["por_estado"] == {
        "PENDIENTE_PAGO": 1, "PAGADO": 3, "COMPRADO": 1, "EN_CAMINO": 0, "EN_LIMA": 1, "ENTREGADO": 1, "CANCELADO": 1, "EXPIRADO": 1,
    }
    today = timezone.localdate()
    assert (data["desde"], data["hasta"]) == (str(today - timedelta(days=29)), str(today))


def test_ventas_por_departamento_agrupa_mayusculas_espacios_y_tildes(as_admin, ventas):
    deps = as_admin.get(URL).json()["departamentos"]
    assert [(d["nombre"], d["pedidos"], d["ingresos"], d["sin_direccion"]) for d in deps] == [
        ("Lima", 2, "260.00", False),
        ("Áncash", 2, "150.00", False),
        ("Arequipa", 1, "120.00", False),
        ("", 1, "100.00", True),  # recojo: sin dirección, siempre al final
    ]


def test_ventas_por_distrito_solo_cuenta_pedidos_pagados(as_admin, ventas):
    dists = as_admin.get(URL).json()["distritos"]
    assert [(d["distrito"], d["provincia"], d["departamento"], d["pedidos"], d["ingresos"]) for d in dists] == [
        ("Miraflores", "Lima", "Lima", 2, "260.00"),
        ("Huaraz", "Huaraz", "Áncash", 2, "150.00"),
        ("Cayma", "Arequipa", "Arequipa", 1, "120.00"),
    ]


def test_productos_mas_vendidos(as_admin, ventas):
    a, b = ventas
    prods = as_admin.get(URL).json()["productos"]
    assert [(p["id"], p["unidades"], p["pedidos"], p["ingresos"]) for p in prods] == [
        (a.producto_id, 4, 3, "400.00"),
        (b.producto_id, 4, 3, "200.00"),
    ]


def test_pedidos_por_canal_y_campana(as_admin, ventas):
    data = as_admin.get(URL).json()
    assert [(c["fuente"], c["medio"], c["creados"], c["pagados"], c["conversion_pct"], c["ingresos"]) for c in data["canales"]] == [
        ("", "", 4, 3, "75.0", "270.00"),  # directo o sin etiqueta
        ("instagram", "social", 3, 2, "66.7", "260.00"),
        ("facebook", "cpc", 2, 1, "50.0", "100.00"),
    ]
    assert [(c["campana"], c["creados"], c["pagados"], c["ingresos"]) for c in data["campanas"]] == [("black-friday", 4, 3, "360.00")]


def test_filtro_de_fechas(as_admin, ventas):
    today = timezone.localdate()
    data = as_admin.get(URL, {"desde": str(today - timedelta(days=45)), "hasta": str(today - timedelta(days=35))}).json()
    r = data["resumen"]
    assert (r["pedidos_creados"], r["pedidos_pagados"], r["ingresos"], r["ticket_promedio"]) == (1, 1, "500.00", "500.00")
    assert [d["nombre"] for d in data["departamentos"]] == ["Cusco"]
    everything = as_admin.get(URL, {"desde": str(today - timedelta(days=45))}).json()["resumen"]
    assert (everything["pedidos_creados"], everything["ingresos"]) == (10, "1130.00")


def test_el_dia_se_cuenta_en_hora_de_lima(as_admin):
    _, (v,) = make_product(stock_units=0)
    lima = timezone.get_current_timezone()
    # 23:30 en Lima ya es el día siguiente en UTC: igual pertenece al día 20.
    make_sale([(v, 1, "80")], estado=E.PAGADO, total="80", creado_en=timezone.make_aware(datetime(2026, 11, 20, 23, 30), lima))
    day20 = as_admin.get(URL, {"desde": "2026-11-20", "hasta": "2026-11-20"}).json()["resumen"]
    day21 = as_admin.get(URL, {"desde": "2026-11-21", "hasta": "2026-11-21"}).json()["resumen"]
    assert (day20["pedidos_pagados"], day20["ingresos"]) == (1, "80.00")
    assert (day21["pedidos_creados"], day21["ingresos"], day21["conversion_pct"]) == (0, "0.00", None)


def test_sin_pedidos_devuelve_ceros(as_admin):
    data = as_admin.get(URL).json()
    assert data["resumen"]["ticket_promedio"] == "0.00" and data["resumen"]["conversion_pct"] is None
    assert data["departamentos"] == data["distritos"] == data["productos"] == data["canales"] == data["campanas"] == []


@pytest.mark.parametrize(
    "params",
    [{"desde": "27/11/2026"}, {"hasta": "2026-13-01"}, {"desde": "2026-11-20", "hasta": "2026-11-10"}, {"desde": "2020-01-01", "hasta": "2026-11-01"}],
)
def test_fechas_invalidas_dan_400(as_admin, params):
    r = as_admin.get(URL, params)
    assert r.status_code == 400 and r.json()["detail"]


def test_numero_fijo_de_consultas_sin_importar_cuantos_pedidos(ventas):
    today = timezone.localdate()

    def count():
        with CaptureQueriesContext(connection) as ctx:
            sales_report(today - timedelta(days=29), today)
        return len(ctx.captured_queries)

    before = count()
    a, b = ventas
    for i in range(15):
        make_sale([(a, 1, "100"), (b, 1, "50")], estado=E.PAGADO, total="150", direccion=addr("Piura", "Piura", f"Distrito {i}"), utm=(f"fuente{i}", "social", f"campana{i}"))
    assert count() == before <= 6
