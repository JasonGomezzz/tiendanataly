"""Aviso a la dueña por correo cuando una clienta sube su comprobante: pedido, hora, monto, clienta,
productos, enlace al panel y la captura adjunta. Sin correo de avisos o sin servidor de correo no sale nada."""
from datetime import datetime, timezone as tz
from decimal import Decimal

import pytest
from django.core import mail

from apps.core.models import StoreSettings
from apps.orders.models import Order
from apps.payments.avisos import armar_aviso, avisar_comprobante, fecha_hora, lineas_entrega
from apps.payments.models import Payment
from apps.shipping.models import ShippingZone
from tests.test_pago_manual_flujo import comprar, subir

pytestmark = pytest.mark.django_db
DUENA = "ventas@tienda.test"


@pytest.fixture(autouse=True)
def lanzamiento(settings):
    settings.CULQI_ENABLED = False
    settings.SITE_URL = "https://tienda.test"


@pytest.fixture
def zona(db):
    return ShippingZone.objects.create(nombre="Delivery Lima", metodo="delivery_lima", costo=Decimal("10"))


def con_correo_de_avisos(correo=DUENA):
    cfg = StoreSettings.load()
    cfg.correo_avisos = correo
    cfg.save()


def test_al_subir_el_comprobante_la_duena_recibe_el_aviso_con_la_captura(zona, django_capture_on_commit_callbacks):
    con_correo_de_avisos()
    clienta, pedido, _ = comprar(zona)
    with django_capture_on_commit_callbacks(execute=True):
        assert subir(clienta, pedido["token"], "yape").status_code == 201

    assert len(mail.outbox) == 1
    aviso = mail.outbox[0]
    pago = Payment.objects.get()
    assert aviso.to == [DUENA]
    assert aviso.subject == f"Nuevo pago por revisar · Pedido #{pago.pedido_id} · S/ {pago.monto:.2f}"
    assert f"Monto pagado: S/ {pago.monto:.2f} (Yape)" in aviso.body
    assert "Clienta: Ana Pérez · 987654321" in aviso.body
    assert f"Fecha y hora: {fecha_hora(pago.creado_en)}" in aviso.body
    assert "• 1 × " in aviso.body
    assert "Entrega: Delivery en Lima\nDirección: Av. Larco 123, Miraflores, Lima\n" in aviso.body
    mapa = "https://www.google.com/maps/search/?api=1&query=Av.%20Larco%20123%2C%20Miraflores%2C%20Lima%2C%20Per%C3%BA"
    assert f"Mapa: {mapa}" in aviso.body
    assert "Referencia:" not in aviso.body and "Notas de la clienta:" not in aviso.body
    assert f"https://tienda.test/admin/pedidos/{pago.pedido_id}" in aviso.body
    ((nombre, contenido, tipo),) = aviso.attachments
    assert nombre.startswith(f"comprobante-pedido-{pago.pedido_id}.") and tipo.startswith("image/") and contenido


def test_la_transferencia_dice_el_banco(zona, django_capture_on_commit_callbacks):
    con_correo_de_avisos()
    clienta, pedido, _ = comprar(zona)
    with django_capture_on_commit_callbacks(execute=True):
        subir(clienta, pedido["token"], "transferencia", banco="BCP")
    assert "(Transferencia BCP)" in mail.outbox[0].body


def test_sin_correo_de_avisos_no_se_envia_nada(zona, django_capture_on_commit_callbacks):
    clienta, pedido, _ = comprar(zona)
    with django_capture_on_commit_callbacks(execute=True):
        assert subir(clienta, pedido["token"], "plin").status_code == 201
    assert mail.outbox == []


def test_un_envio_trampa_no_avisa(zona, django_capture_on_commit_callbacks):
    con_correo_de_avisos()
    clienta, pedido, _ = comprar(zona)
    with django_capture_on_commit_callbacks(execute=True):
        subir(clienta, pedido["token"], "yape", sitio_web="http://spam.test")
    assert mail.outbox == [] and not Payment.objects.exists()


def test_sin_servidor_de_correo_no_intenta_enviar(zona, settings, django_capture_on_commit_callbacks):
    con_correo_de_avisos()
    clienta, pedido, _ = comprar(zona)
    with django_capture_on_commit_callbacks(execute=True):
        subir(clienta, pedido["token"], "yape")
    mail.outbox.clear()
    settings.EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    settings.EMAIL_HOST = ""
    assert avisar_comprobante(Payment.objects.get().pk) is False


def test_si_la_captura_no_se_puede_leer_el_aviso_sale_igual(zona, django_capture_on_commit_callbacks):
    clienta, pedido, _ = comprar(zona)
    with django_capture_on_commit_callbacks(execute=True):
        subir(clienta, pedido["token"], "yape")
    pago = Payment.objects.get()
    pago.comprobante.storage.delete(pago.comprobante.name)
    con_correo_de_avisos()
    assert avisar_comprobante(pago.pk) is True
    assert mail.outbox[0].attachments == [] and "mírala en el panel" in mail.outbox[0].body


@pytest.mark.parametrize("utc, texto", [
    (datetime(2026, 12, 9, 20, 42, tzinfo=tz.utc), "9 dic 2026, 3:42 p. m."),
    (datetime(2026, 1, 1, 5, 5, tzinfo=tz.utc), "1 ene 2026, 12:05 a. m."),
    (datetime(2026, 9, 15, 17, 0, tzinfo=tz.utc), "15 set 2026, 12:00 p. m."),
])
def test_fecha_y_hora_de_lima(utc, texto):
    assert fecha_hora(utc) == texto


def test_el_correo_de_avisos_se_cambia_en_ajustes_y_se_valida(api, admin_role):
    api.force_authenticate(admin_role)
    r = api.patch("/api/v1/admin/store-settings/", {"correo_avisos": "no-es-correo"}, format="json")
    assert r.status_code == 400 and "correo_avisos" in r.json()
    r = api.patch("/api/v1/admin/store-settings/", {"correo_avisos": DUENA}, format="json")
    assert r.status_code == 200 and StoreSettings.load().correo_avisos == DUENA


def test_el_aviso_trae_la_referencia_y_las_notas_para_el_motorizado(zona):
    _, pedido, _ = comprar(zona)
    orden = Order.objects.get(public_token=pedido["token"])
    pago = Payment.objects.create(pedido=orden, metodo="yape", monto=Decimal("160"))
    orden.direccion_entrega = {**orden.direccion_entrega, "referencia": " Frente al parque, puerta negra "}
    orden.notas = "Llamar antes de llegar"
    orden.save()

    cuerpo = armar_aviso(pago, DUENA).body
    assert "Referencia: Frente al parque, puerta negra\n" in cuerpo
    assert "Notas de la clienta: Llamar antes de llegar\n" in cuerpo


def test_en_recojo_el_aviso_no_lleva_direccion():
    orden = Order(metodo_entrega="recojo", direccion_entrega={})
    assert lineas_entrega(orden) == []


def test_fuera_de_lima_la_direccion_incluye_el_departamento():
    def direccion(**d):
        return lineas_entrega(Order(direccion_entrega=d))[0]

    assert direccion(direccion="Jr. Puno 456", distrito="Wanchaq", provincia="Cusco", departamento="Cusco") == (
        "Dirección: Jr. Puno 456, Wanchaq, Cusco"
    )
    assert direccion(direccion="Calle 2", distrito="Huanchaco", provincia="Trujillo", departamento="La Libertad") == (
        "Dirección: Calle 2, Huanchaco, Trujillo, La Libertad"
    )
