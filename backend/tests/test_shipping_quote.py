"""Cotización de envíos por ubigeo: reglas puras (sin base) y su uso en el endpoint y en el checkout."""
from decimal import Decimal

import pytest
from rest_framework.throttling import ScopedRateThrottle

from apps.orders.models import Order
from apps.shipping import quote as q
from apps.shipping.models import ShippingRate, Ubigeo
from tests.factories import make_product

D = Decimal
MIRAFLORES, LIMA_CERCADO, HUARAL, AREQUIPA, CUSCO = "150122", "150101", "150601", "040101", "080101"


def rate(id, metodo="delivery_lima", alcance="", costo="10", **kw):
    return q.Rate(id=id, nombre=f"Tarifa {id}", metodo=metodo, alcance=alcance, costo=D(costo), **kw)


def ids(quote):
    return [o.tarifa_id for o in quote.opciones]


ONE = [q.Parcel(cantidad=1, peso_g=400)]


# --- Reglas puras -------------------------------------------------------------------------------

def test_gana_la_regla_mas_especifica_distrito_sobre_provincia_y_departamento():
    rates = [rate(1, alcance="15", costo="20"), rate(2, alcance="1501", costo="15"), rate(3, alcance=MIRAFLORES, costo="8"), rate(4, alcance="", costo="30")]
    result = q.quote(rates, MIRAFLORES, ONE, D("100"))
    assert ids(result) == [3] and result.opciones[0].costo == D("8.00")


def test_sin_regla_de_distrito_cae_a_la_provincia_y_luego_al_departamento():
    rates = [rate(1, alcance="15", costo="20"), rate(2, alcance="1501", costo="15"), rate(3, alcance=MIRAFLORES, costo="8")]
    assert ids(q.quote(rates, LIMA_CERCADO, ONE, D("0"))) == [2]  # otra provincia de Lima Metropolitana
    assert ids(q.quote(rates, HUARAL, ONE, D("0"))) == [1]  # otra provincia del departamento
    assert ids(q.quote(rates, AREQUIPA, ONE, D("0"))) == []  # otro departamento: nada


def test_entre_metodos_gana_el_mas_especifico_y_los_couriers_del_mismo_nivel_compiten():
    rates = [
        rate(1, "delivery_lima", "1501", "10"),
        rate(2, "courier_provincia", "", "20", courier="Shalom"),
        rate(3, "courier_provincia", "04", "18", courier="Olva", plazo_dias=3),
        rate(4, "courier_provincia", "04", "15", courier="Shalom", plazo_dias=4),
    ]
    assert ids(q.quote(rates, MIRAFLORES, ONE, D("0"))) == [1]  # en Lima no se ofrece courier general
    assert ids(q.quote(rates, AREQUIPA, ONE, D("0"))) == [4, 3]  # Shalom Arequipa reemplaza al general; el más barato primero
    assert ids(q.quote(rates, CUSCO, ONE, D("0"))) == [2]


def test_con_el_mismo_alcance_se_ofrecen_ambos_metodos():
    rates = [rate(1, "delivery_lima", "1501", "10"), rate(2, "courier_provincia", "1501", "12", courier="Olva")]
    assert ids(q.quote(rates, MIRAFLORES, ONE, D("0"))) == [1, 2]


def test_empate_en_el_mismo_alcance_usa_el_orden():
    rates = [rate(1, alcance="1501", costo="10", orden=5), rate(2, alcance="1501", costo="12", orden=1)]
    assert ids(q.quote(rates, MIRAFLORES, ONE, D("0"))) == [2]


def test_el_recojo_se_ofrece_siempre_y_sin_tarifa_de_envio_queda_solo_recojo():
    rates = [rate(1, "delivery_lima", "1501", "10"), rate(9, "recojo", "", "0")]
    assert ids(q.quote(rates, MIRAFLORES, ONE, D("0"))) == [1, 9]
    sin_envio = q.quote(rates, CUSCO, ONE, D("0"))
    assert ids(sin_envio) == [9] and sin_envio.envios == () and sin_envio.recojos[0].gratis
    assert ids(q.quote(rates, MIRAFLORES, ONE, D("0"), include_delivery=False)) == [9]


def test_peso_volumetrico_gana_cuando_la_caja_es_grande():
    # Mochila: 600 g reales; caja 40 × 30 × 15 cm = 18 000 cm³ / 5000 = 3.6 kg facturables.
    peso, estimado = q.billable_weight_kg([q.Parcel(cantidad=1, peso_g=600, largo_cm=D("40"), ancho_cm=D("30"), alto_cm=D("15"))], divisor=5000, default_g=500)
    assert peso == D("3.600") and not estimado
    # Con divisor 6000 el volumétrico baja a 3 kg.
    assert q.billable_weight_kg([q.Parcel(cantidad=2, peso_g=600, largo_cm=D("40"), ancho_cm=D("30"), alto_cm=D("15"))], divisor=6000, default_g=500)[0] == D("6.000")
    # Costo: base S/ 12 hasta 1 kg + 3 kg adicionales (2.6 redondeado hacia arriba) × S/ 4.
    r = rate(1, alcance="", costo="12", peso_base_kg=D("1"), costo_kg_adicional=D("4"))
    assert q.rate_cost(r, D("3.6"), D("0")) == (D("24.00"), False)


def test_peso_real_gana_si_es_mayor_y_sin_peso_se_usa_el_de_ajustes():
    assert q.billable_weight_kg([q.Parcel(cantidad=3, peso_g=1200, largo_cm=D("10"), ancho_cm=D("10"), alto_cm=D("10"))], divisor=5000, default_g=500) == (D("3.600"), False)
    assert q.billable_weight_kg([q.Parcel(cantidad=2), q.Parcel(cantidad=1, peso_g=300)], divisor=5000, default_g=500) == (D("1.300"), True)


def test_envio_gratis_desde_un_monto():
    r = rate(1, alcance="1501", costo="10", envio_gratis_desde=D("150"))
    assert q.quote([r], MIRAFLORES, ONE, D("149.99")).opciones[0].costo == D("10.00")
    gratis = q.quote([r], MIRAFLORES, ONE, D("150")).opciones[0]
    assert gratis.costo == D("0.00") and gratis.gratis and gratis.gratis_desde == D("150")


def test_destino_desconocido_solo_usa_tarifas_para_todo_el_peru():
    rates = [rate(1, alcance="", costo="20"), rate(2, alcance="1501", costo="10")]
    assert ids(q.quote(rates, "", ONE, D("0"))) == [1]


# --- Endpoint de cotización ---------------------------------------------------------------------

@pytest.fixture
def ubigeos(db):
    rows = [
        ("150101", "Lima", "Lima", "Lima"), ("150122", "Lima", "Lima", "Miraflores"), ("150601", "Lima", "Huaral", "Huaral"),
        ("040101", "Arequipa", "Arequipa", "Arequipa"), ("040110", "Arequipa", "Arequipa", "Miraflores"),
        ("070101", "Callao", "Callao", "Callao"), ("080101", "Cusco", "Cusco", "Cusco"),
    ]
    Ubigeo.objects.bulk_create([Ubigeo(codigo=c, departamento=d, provincia=p, distrito=x) for c, d, p, x in rows])


@pytest.fixture
def tarifas(db):
    return {
        "lima": ShippingRate.objects.create(nombre="Delivery en Lima", metodo="delivery_lima", alcance="1501", costo=D("10"), plazo_dias=1),
        "miraflores": ShippingRate.objects.create(nombre="Delivery Miraflores", metodo="delivery_lima", alcance="150122", costo=D("7"), plazo_dias=1),
        "provincias": ShippingRate.objects.create(
            nombre="Shalom", metodo="courier_provincia", alcance="04", courier="Shalom", costo=D("12"),
            peso_base_kg=D("1"), costo_kg_adicional=D("4"), plazo_dias=3,
        ),
        "recojo": ShippingRate.objects.create(nombre="Recojo en punto de encuentro", metodo="recojo", costo=D("0"), instrucciones="Parque Kennedy"),
        "apagada": ShippingRate.objects.create(nombre="Delivery barato", metodo="delivery_lima", alcance="150122", costo=D("1"), activa=False),
    }


def cotizar(api, ubigeo, variants, qty=1):
    return api.post("/api/v1/shipping/quote/", {"ubigeo": ubigeo, "items": [{"variante_id": v.pk, "cantidad": qty} for v in variants]}, format="json")


def test_cotizacion_devuelve_metodo_courier_costo_y_plazo(api, ubigeos, tarifas):
    _, (v,) = make_product(stock_units=3, precio=D("100"))
    data = cotizar(api, "150122", [v]).json()
    assert data["destino"]["distrito"] == "Miraflores"
    envio, recojo = data["opciones"]
    assert envio == {
        "tarifa_id": tarifas["miraflores"].pk, "metodo": "delivery_lima", "nombre": "Delivery Miraflores", "courier": "",
        "costo": "7.00", "gratis": False, "gratis_desde": None, "plazo_dias": 1, "instrucciones": "", "pago_en_destino": False,
    }
    assert recojo["metodo"] == "recojo" and data["mensaje"] == "" and data["envio_disponible"] is True


def test_cotizacion_a_provincia_cobra_el_peso_volumetrico(api, ubigeos, tarifas):
    _, (v,) = make_product(stock_units=3)
    v.peso_g, v.largo_cm, v.ancho_cm, v.alto_cm = 600, D("40"), D("30"), D("15")
    v.save()
    data = cotizar(api, "040110", [v]).json()
    assert data["peso_kg"] == "3.600" and data["peso_estimado"] is False
    assert data["opciones"][0]["costo"] == "24.00" and data["opciones"][0]["courier"] == "Shalom"


def test_sin_tarifa_para_el_destino_queda_solo_recojo_con_mensaje(api, ubigeos, tarifas):
    _, (v,) = make_product(stock_units=1)
    data = cotizar(api, "080101", [v]).json()
    assert [o["metodo"] for o in data["opciones"]] == ["recojo"]
    assert "Todavía no tenemos envío a Cusco (Cusco, Cusco)" in data["mensaje"] and "recojo" in data["mensaje"]


def test_sin_distrito_solo_se_ofrece_recojo(api, ubigeos, tarifas):
    _, (v,) = make_product(stock_units=1)
    data = cotizar(api, "", [v]).json()
    assert [o["metodo"] for o in data["opciones"]] == ["recojo"] and "Elige tu distrito" in data["mensaje"]


def test_ubigeo_inexistente_o_mal_formado(api, ubigeos, tarifas):
    _, (v,) = make_product(stock_units=1)
    assert cotizar(api, "999999", [v]).status_code == 400
    assert cotizar(api, "15012", [v]).status_code == 400
    assert api.post("/api/v1/shipping/quote/", {"ubigeo": "150122", "items": [{"variante_id": v.pk, "cantidad": 99}]}, format="json").status_code == 400


def test_la_cotizacion_tiene_limite_de_peticiones(api, ubigeos, tarifas, monkeypatch):
    monkeypatch.setattr(ScopedRateThrottle, "THROTTLE_RATES", {"shipping_quote": "3/min", "anon": "1000/min", "user": "1000/min"})
    _, (v,) = make_product(stock_units=1)
    codes = [cotizar(api, "150122", [v]).status_code for _ in range(5)]
    assert codes[:3] == [200, 200, 200] and codes[-1] == 429


# --- Checkout: el servidor recalcula el envío ------------------------------------------------------

CHECKOUT = {
    "nombre": "Ana Pérez", "telefono": "987654321", "metodo_entrega": "delivery_lima",
    "acepta_privacidad": True, "acepta_terminos": True,
}


def comprar(api, v, *, qty=1, **payload):
    assert api.post("/api/v1/cart/items/", {"variante_id": v.pk, "cantidad": qty}, format="json").status_code == 201
    return api.post("/api/v1/checkout/", {**CHECKOUT, **payload}, format="json")


def direccion(ubigeo="150122", **kw):
    return {"departamento": "Lima", "provincia": "Lima", "distrito": "Miraflores", "direccion": "Av. Larco 123", "ubigeo": ubigeo, **kw}


def test_el_checkout_ignora_el_costo_que_manda_el_navegador(api, ubigeos, tarifas):
    _, (v,) = make_product(stock_units=1, precio=D("100"))
    r = comprar(api, v, tarifa_id=tarifas["miraflores"].pk, direccion=direccion(), envio_pen="0", costo="0", total_pen="1")
    assert r.status_code == 201, r.json()
    order = Order.objects.get()
    assert order.envio_pen == D("7.00") and order.total_pen == D("107.00")
    assert order.ubigeo == "150122" and order.direccion_entrega["ubigeo"] == "150122"
    assert order.zona_envio == tarifas["miraflores"]
    assert order.envio_detalle["tarifa"] == "Delivery Miraflores" and order.envio_detalle["plazo_dias"] == 1
    assert r.json()["envio"] == {"nombre": "Delivery Miraflores", "courier": "", "plazo_dias": 1, "pago_en_destino": False}


@pytest.mark.parametrize("tarifa, ubigeo", [
    ("lima", "150122"),  # Miraflores tiene tarifa propia: no vale la general de Lima
    ("miraflores", "040101"),  # la de Miraflores no aplica en Arequipa
    ("apagada", "150122"),  # desactivada
    ("recojo", "150122"),  # recojo pedido como delivery
])
def test_no_se_puede_elegir_una_tarifa_que_no_corresponde_al_destino(api, ubigeos, tarifas, tarifa, ubigeo):
    _, (v,) = make_product(stock_units=1)
    r = comprar(api, v, tarifa_id=tarifas[tarifa].pk, direccion=direccion(ubigeo))
    assert r.status_code == 400 and r.json()["code"] == "envio_no_disponible"
    assert not Order.objects.exists()


def test_con_la_tabla_cargada_el_distrito_debe_ser_de_la_lista(api, ubigeos, tarifas):
    _, (v,) = make_product(stock_units=1)
    r = comprar(api, v, tarifa_id=tarifas["lima"].pk, direccion=direccion("", distrito="Miraflorez"))
    assert r.status_code == 400 and r.json()["code"] == "ubigeo"


def test_sin_ubigeo_se_deduce_de_los_nombres_y_se_guardan_los_oficiales(api, ubigeos, tarifas):
    _, (v,) = make_product(stock_units=1)
    r = comprar(api, v, tarifa_id=tarifas["provincias"].pk, metodo_entrega="courier_provincia",
                direccion=direccion("", departamento="AREQUIPA", provincia="arequipa", distrito="miraflores"))
    assert r.status_code == 201, r.json()
    order = Order.objects.get()
    assert order.ubigeo == "040110" and order.direccion_entrega["distrito"] == "Miraflores" and order.direccion_entrega["departamento"] == "Arequipa"


def test_el_ubigeo_manda_sobre_los_nombres_escritos(api, ubigeos, tarifas):
    _, (v,) = make_product(stock_units=1)
    r = comprar(api, v, tarifa_id=tarifas["miraflores"].pk, direccion=direccion("150122", distrito="San Isidro", provincia="Callao"))
    assert r.status_code == 201
    assert Order.objects.get().direccion_entrega["distrito"] == "Miraflores"


def test_envio_gratis_desde_un_monto_en_el_checkout(api, ubigeos, tarifas):
    tarifas["miraflores"].envio_gratis_desde = D("150")
    tarifas["miraflores"].save()
    _, (v,) = make_product(stock_units=2, precio=D("80"))
    r = comprar(api, v, qty=2, tarifa_id=tarifas["miraflores"].pk, direccion=direccion())
    assert r.status_code == 201 and Order.objects.get().envio_pen == D("0.00")


def test_recojo_sin_direccion_ni_ubigeo(api, ubigeos, tarifas):
    _, (v,) = make_product(stock_units=1)
    r = comprar(api, v, metodo_entrega="recojo", tarifa_id=tarifas["recojo"].pk)
    assert r.status_code == 201
    order = Order.objects.get()
    assert order.envio_pen == D("0") and order.ubigeo == "" and order.direccion_entrega == {}


def test_el_nombre_anterior_zona_id_sigue_funcionando(api, tarifas):
    # Sin tabla de ubigeos (instalación vieja) solo aplican las tarifas para todo el Perú.
    general = ShippingRate.objects.create(nombre="Envío", metodo="delivery_lima", costo=D("9"))
    _, (v,) = make_product(stock_units=1)
    r = comprar(api, v, zona_id=general.pk, direccion=direccion(""))
    assert r.status_code == 201 and Order.objects.get().envio_pen == D("9.00")


def test_pago_en_destino_no_cobra_el_envio_pero_no_lo_marca_gratis():
    shalom = rate(1, "courier_provincia", costo="15", courier="Shalom", costo_kg_adicional=D("5"), pago_en_destino=True)
    (opcion,) = q.quote([shalom], AREQUIPA, [q.Parcel(cantidad=1, peso_g=3000)], D("100")).opciones
    assert (opcion.costo, opcion.gratis, opcion.pago_en_destino) == (D("0.00"), False, True)


def test_checkout_con_pago_en_destino_cobra_solo_los_productos(api, ubigeos, tarifas):
    tarifas["provincias"].pago_en_destino = True
    tarifas["provincias"].save()
    _, (v,) = make_product(stock_units=1, precio=D("100"))
    r = comprar(api, v, tarifa_id=tarifas["provincias"].pk, metodo_entrega="courier_provincia",
                direccion=direccion("040110", departamento="Arequipa", provincia="Arequipa", distrito="Miraflores"))
    assert r.status_code == 201, r.json()
    order = Order.objects.get()
    assert order.envio_pen == D("0.00") and order.total_pen == D("100.00")
    assert r.json()["envio"]["pago_en_destino"] is True
    assert "Envío: lo pago al recoger en Shalom" in r.json()["whatsapp"]["text"]


def test_el_seed_carga_el_delivery_por_distrito_shalom_en_destino_y_sin_recojo(api, ubigeos):
    from pathlib import Path

    from django.conf import settings
    from django.core.management import call_command

    call_command("seed_inventory", dir=str(Path(settings.BASE_DIR).parent / "seed"), verbosity=0)
    rates = {r.alcance: r for r in ShippingRate.objects.filter(metodo="delivery_lima")}
    assert rates["150111"].costo == D("10")  # El Agustino, de donde sale el motorizado
    assert rates["1501"].costo == D("15") and rates["0701"].costo == D("20")
    shalom = ShippingRate.objects.get(metodo="courier_provincia")
    assert shalom.pago_en_destino and shalom.courier == "Shalom"
    assert not ShippingRate.objects.get(metodo="recojo").activa
    _, (v,) = make_product(stock_units=3, precio=D("100"))
    assert [o["costo"] for o in cotizar(api, MIRAFLORES, [v]).json()["opciones"]] == ["15.00"]  # sin recojo
    (provincia,) = cotizar(api, AREQUIPA, [v]).json()["opciones"]
    assert provincia["courier"] == "Shalom" and provincia["pago_en_destino"] is True and provincia["gratis"] is False
