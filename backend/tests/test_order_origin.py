"""Origen del pedido (UTM y página de llegada) y el id opaco para Google Analytics."""
import re
from decimal import Decimal

import pytest

from apps.orders.attribution import analytics_id, clean_origin, clean_path
from apps.orders.models import Order
from apps.shipping.models import ShippingZone
from tests.factories import make_product

pytestmark = pytest.mark.django_db

CHECKOUT = {
    "nombre": "Ana Pérez", "telefono": "987654321", "metodo_entrega": "delivery_lima",
    "direccion": {"departamento": "Lima", "provincia": "Lima", "distrito": "Miraflores", "direccion": "Av. Larco 123"},
    "acepta_privacidad": True, "acepta_terminos": True,
}


@pytest.fixture
def checkout(api, db):
    zona = ShippingZone.objects.create(nombre="Delivery Lima", metodo="delivery_lima", costo=Decimal("10"))

    def run(**extra):
        _, (v,) = make_product(stock_units=1)
        api.post("/api/v1/cart/items/", {"variante_id": v.pk, "cantidad": 1}, format="json")
        return api.post("/api/v1/checkout/", {**CHECKOUT, "zona_id": zona.pk, **extra}, format="json")

    return run


def test_checkout_guarda_utm_y_pagina_de_llegada_limpios(checkout):
    r = checkout(origen={
        "utm_source": "  Instagram ", "utm_medium": "Social", "utm_campaign": "Black   Friday​\n",
        "pagina_llegada": "/producto/bolso-rojo?utm_source=instagram&telefono=999#fotos",
    })
    assert r.status_code == 201, r.json()
    order = Order.objects.get(public_token=r.json()["token"])
    assert (order.utm_source, order.utm_medium, order.utm_campaign) == ("instagram", "social", "black friday")
    assert order.pagina_llegada == "/producto/bolso-rojo"


def test_valores_largos_se_recortan_sin_rechazar_la_compra(checkout):
    r = checkout(origen={"utm_source": "x" * 500, "utm_campaign": "c" * 101, "pagina_llegada": "/" + "p" * 400})
    assert r.status_code == 201
    order = Order.objects.get(public_token=r.json()["token"])
    assert (len(order.utm_source), len(order.utm_campaign), len(order.pagina_llegada)) == (100, 100, 200)


@pytest.mark.parametrize("origen", [None, "texto", ["a"], {"utm_source": {"x": 1}, "utm_medium": 5, "pagina_llegada": "https://otro.com/x"}])
def test_un_origen_invalido_no_impide_comprar(checkout, origen):
    r = checkout(origen=origen)
    assert r.status_code == 201, r.json()
    order = Order.objects.get(public_token=r.json()["token"])
    assert (order.utm_source, order.utm_medium, order.utm_campaign, order.pagina_llegada) == ("", "", "", "")


def test_sin_origen_queda_vacio(checkout):
    r = checkout()
    order = Order.objects.get(public_token=r.json()["token"])
    assert (order.utm_source, order.pagina_llegada) == ("", "")


def test_las_claves_desconocidas_se_ignoran():
    assert clean_origin({"utm_source": "tiktok", "estado": "PAGADO", "total_pen": "1"}) == {
        "utm_source": "tiktok", "utm_medium": "", "utm_campaign": "", "pagina_llegada": "",
    }


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("/", "/"),
        ("/tienda?categoria=bolsos", "/tienda"),
        ("/pedido/3f1c2a9e-1111-2222-3333-444455556666", "/pedido/[token]"),
        ("/pedido/3f1c2a9e-1111-2222-3333-444455556666?x=1", "/pedido/[token]"),
        ("//evil.com/x", ""),
        ("javascript:alert(1)", ""),
        ("/ruta con espacios", ""),
        ("/<script>", ""),
        ("", ""),
    ],
)
def test_pagina_de_llegada_sin_consultas_ni_tokens(raw, expected):
    assert clean_path(raw) == expected


def test_id_para_analytics_es_opaco_y_estable(checkout, api):
    data = checkout().json()
    ref, token = data["ref_analitica"], data["token"]
    assert re.fullmatch(r"[0-9a-f]{20}", ref)
    assert ref not in token.replace("-", "") and str(data["numero"]) != ref
    order = Order.objects.get(public_token=token)
    assert analytics_id(order) == ref == api.get(f"/api/v1/orders/track/{token}/").json()["ref_analitica"]


def test_el_seguimiento_incluye_el_producto_de_cada_item(checkout, api):
    token = checkout().json()["token"]
    item = api.get(f"/api/v1/orders/track/{token}/").json()["items"][0]
    assert item["producto_slug"].startswith("producto-") and item["producto_nombre"]
