"""Flujo completo del pago manual tal como sale al lanzamiento (Culqi en pausa): la clienta crea su pedido,
paga por Yape, Plin o transferencia y sube su comprobante; la administradora lo aprueba o rechaza desde el
panel; al aprobarlo el pedido pasa a PAGADO y queda el evento para avisarle por WhatsApp (n8n)."""
import io
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image
from rest_framework.test import APIClient

from apps.integrations.models import WebhookOutbox
from apps.inventory import services as stock
from apps.orders.models import Order
from apps.payments.models import Payment
from apps.shipping.models import ShippingZone
from tests.factories import make_product
from tests.test_cart_checkout import CHECKOUT

pytestmark = pytest.mark.django_db
A = "/api/v1/admin"


@pytest.fixture(autouse=True)
def lanzamiento(settings):
    settings.CULQI_ENABLED = False


@pytest.fixture
def zona(db):
    return ShippingZone.objects.create(nombre="Delivery Lima", metodo="delivery_lima", costo=Decimal("10"))


def png():
    buf = io.BytesIO()
    Image.new("RGB", (6, 6), "pink").save(buf, "PNG")
    return SimpleUploadedFile("captura.png", buf.getvalue(), content_type="image/png")


def comprar(zona, precio=Decimal("150")):
    """Una clienta invitada arma su bolsa y crea el pedido por la API pública, como en la tienda."""
    _, (v,) = make_product(stock_units=1, precio=precio)
    clienta = APIClient()
    assert clienta.post("/api/v1/cart/items/", {"variante_id": v.pk, "cantidad": 1}, format="json").status_code == 201
    r = clienta.post("/api/v1/checkout/", {**CHECKOUT, "zona_id": zona.pk}, format="json")
    assert r.status_code == 201, r.json()
    return clienta, r.json(), v


def subir(clienta, token, metodo, **extra):
    return clienta.post(f"/api/v1/orders/{token}/payments/manual/", {"comprobante": png(), "metodo": metodo, **extra}, format="multipart")


@pytest.mark.parametrize("metodo, banco", [("yape", ""), ("plin", ""), ("transferencia", "BCP"), ("transferencia", "Interbank")])
def test_comprobante_aprobado_en_el_panel_paga_el_pedido_y_deja_el_aviso_por_whatsapp(api, admin_role, zona, metodo, banco):
    clienta, pedido, v = comprar(zona)
    token = pedido["token"]
    assert clienta.get("/api/v1/store-settings/public/").json()["payments_provider"] == "manual_yape_plin"

    # La clienta sube su captura; el monto lo pone el servidor aunque ella mande otro.
    r = subir(clienta, token, metodo, banco=banco, monto="1")
    assert r.status_code == 201 and r.json() == {"estado": "en_revision", "monto": pedido["total_pen"]}
    order = Order.objects.get(public_token=token)
    payment = order.pagos.get()
    assert payment.metodo == metodo and payment.proveedor == "manual_yape_plin" and payment.comprobante
    assert payment.nota == (f"Transferencia {banco}" if banco else "")
    assert WebhookOutbox.objects.filter(evento="payment.proof_uploaded", payload__pago=payment.pk).exists()
    seguimiento = clienta.get(f"/api/v1/orders/track/{token}/").json()
    assert seguimiento["estado"] == "PENDIENTE_PAGO" and seguimiento["pagos"][0]["estado"] == "en_revision"

    # La administradora ve el comprobante en el panel y lo aprueba.
    api.force_authenticate(admin_role)
    assert api.get(f"{A}/orders/{order.pk}/").json()["pagos"][0]["comprobante"]
    r = api.post(f"{A}/payments/{payment.pk}/approve/")
    assert r.status_code == 200 and r.json()["estado"] == "PAGADO"

    payment.refresh_from_db()
    v.refresh_from_db()
    assert payment.estado == Payment.Estado.APROBADO and payment.revisado_por == admin_role
    assert (v.stock_disponible, v.stock_reservado) == (0, 0) and stock.audit_stock() == []
    aviso = WebhookOutbox.objects.get(evento="order.status_changed")
    assert aviso.payload["nuevo"] == "PAGADO" and aviso.payload["token"] == token
    assert aviso.payload["cliente"] == CHECKOUT["nombre"] and aviso.payload["telefono"] == CHECKOUT["telefono"]
    assert clienta.get(f"/api/v1/orders/track/{token}/").json()["estado"] == "PAGADO"


def test_comprobante_rechazado_deja_el_pedido_pendiente_y_la_clienta_puede_subir_otro(api, admin_role, zona):
    clienta, pedido, v = comprar(zona)
    token = pedido["token"]
    subir(clienta, token, "yape")
    malo = Payment.objects.get()

    api.force_authenticate(admin_role)
    r = api.post(f"{A}/payments/{malo.pk}/reject/", {"nota": "El monto no coincide"}, format="json")
    assert r.status_code == 200 and r.json()["estado"] == "PENDIENTE_PAGO"
    malo.refresh_from_db()
    v.refresh_from_db()
    assert malo.estado == Payment.Estado.RECHAZADO and malo.nota == "El monto no coincide" and malo.revisado_por == admin_role
    assert v.stock_reservado == 1  # la reserva sigue activa
    assert not WebhookOutbox.objects.filter(evento="order.status_changed").exists()
    assert api.post(f"{A}/payments/{malo.pk}/approve/").status_code == 409  # un comprobante rechazado no se aprueba después
    assert clienta.get(f"/api/v1/orders/track/{token}/").json()["pagos"][0]["estado"] == "rechazado"

    # Sube otra captura (ahora por transferencia) y esa sí se aprueba.
    assert subir(clienta, token, "transferencia", banco="BCP").status_code == 201
    bueno = Payment.objects.get(estado=Payment.Estado.EN_REVISION)
    assert api.post(f"{A}/payments/{bueno.pk}/approve/").json()["estado"] == "PAGADO"


def test_no_se_acepta_otro_comprobante_cuando_el_pedido_ya_esta_pagado(api, admin_role, zona):
    clienta, pedido, _ = comprar(zona)
    subir(clienta, pedido["token"], "plin")
    api.force_authenticate(admin_role)
    api.post(f"{A}/payments/{Payment.objects.get().pk}/approve/")
    r = subir(clienta, pedido["token"], "yape")
    assert r.status_code == 409 and Payment.objects.count() == 1


@pytest.mark.parametrize("accion", ["approve", "reject"])
def test_el_staff_no_puede_aprobar_ni_rechazar_comprobantes(api, staff_role, zona, accion):
    clienta, pedido, _ = comprar(zona)
    subir(clienta, pedido["token"], "yape")
    payment = Payment.objects.get()
    api.force_authenticate(staff_role)
    assert api.post(f"{A}/payments/{payment.pk}/{accion}/", {"nota": "x"}, format="json").status_code == 403
    assert "pagos" not in api.get(f"{A}/orders/{payment.pedido_id}/").json()  # tampoco ve los comprobantes
    payment.refresh_from_db()
    assert payment.estado == Payment.Estado.EN_REVISION and payment.pedido.estado == Order.Estado.PENDIENTE_PAGO


def test_el_mensaje_de_whatsapp_del_pedido_lleva_el_pago_y_la_direccion_para_la_duena(api, zona):
    """Opción gratis de avisos: la clienta le manda a la tienda, desde la página de su pedido, un WhatsApp con
    todo lo que la dueña necesita para revisar el Yape y pedir el motorizado (13 dic 2026)."""
    from apps.core.models import StoreSettings

    cfg = StoreSettings.load()
    cfg.whatsapp = "51999111222"
    cfg.save()
    clienta, pedido, _ = comprar(zona)
    token = pedido["token"]

    antes = clienta.get(f"/api/v1/orders/track/{token}/").json()["whatsapp"]
    assert antes["url"].startswith("https://wa.me/51999111222?text=")
    assert "Pago: todavía no lo hago." in antes["text"]

    assert subir(clienta, token, "yape").status_code == 201
    texto = clienta.get(f"/api/v1/orders/track/{token}/").json()["whatsapp"]["text"]
    assert texto.startswith(f"Hola, soy Ana Pérez. Te escribo por mi pedido #{pedido['numero']}")
    assert "Total: S/ 160.00" in texto
    assert "Pago: S/ 160.00 por Yape, el " in texto and "Te adjunto mi captura." in texto
    assert "Dirección: Av. Larco 123, Miraflores, Lima" in texto
    assert "Mapa: https://www.google.com/maps/search/?api=1&query=" in texto
    # El mismo texto sale por el enlace antiguo del botón.
    assert clienta.get(f"/api/v1/orders/{token}/whatsapp-message/").json()["text"] == texto
