"""`purge_test_data`: borra los datos de prueba sin tocar catálogo, stock físico, staff ni ajustes."""
import io
from decimal import Decimal
from io import StringIO

import pytest
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import CommandError, call_command
from PIL import Image

from apps.accounts.models import Address, Consent, Customer
from apps.cart.models import Cart, CartItem
from apps.catalog.models import Product, ProductVariant, StockAlert
from apps.core import purge
from apps.core.models import StoreSettings
from apps.integrations.services import enqueue
from apps.inventory import services as stock
from apps.inventory.models import InventoryMovement, StockReservation
from apps.legal.models import Complaint
from apps.orders.models import Order
from apps.payments.models import BankAccount, Payment, PaymentEvent
from tests.factories import make_customer, make_order, make_product, make_user

pytestmark = pytest.mark.django_db
User = get_user_model()


def png():
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), "pink").save(buf, "PNG")
    return SimpleUploadedFile("captura.png", buf.getvalue(), content_type="image/png")


def run(*args):
    out, err = StringIO(), StringIO()
    call_command("purge_test_data", *args, stdout=out, stderr=err)
    return out.getvalue(), err.getvalue()


@pytest.fixture
def store_data(admin_role, superuser):
    """Una tienda con catálogo, ajustes y staff reales, más datos de prueba de todo tipo."""
    settings_ = StoreSettings.load()
    settings_.whatsapp = "51999888777"
    settings_.save()
    bank = BankAccount.objects.create(banco="bcp", numero="19100000000001")
    _, (reservada, vendida) = make_product(variants=[("Rojo", 5), ("Negro", 3)])

    clienta = make_user("clienta-prueba")
    customer = make_customer(clienta)
    Address.objects.create(customer=customer, destinatario="Ana", telefono="999", distrito="Miraflores", direccion="Av. 1")
    Consent.objects.create(customer=customer, tipo=Consent.Tipo.PRIVACIDAD)
    cart = Cart.objects.create(user=clienta)
    CartItem.objects.create(cart=cart, variante=reservada, cantidad=1)
    Cart.objects.create()  # carrito de invitada

    pendiente = make_order(reservada, 2, customer=customer)  # reserva activa de 2
    pagado = make_order(vendida, 1)
    stock.consume(pagado.reservas.get())  # venta: bajó el stock físico
    pago = Payment.objects.create(
        pedido=pendiente, proveedor="manual_yape_plin", metodo="yape", monto=Decimal("200"),
        estado=Payment.Estado.EN_REVISION, idempotency_key="prueba-1", comprobante=png(),
    )
    PaymentEvent.objects.create(proveedor="culqi", event_id="evt_1", payload={})
    StockAlert.objects.create(variante=vendida, email="avisame@example.com")
    Complaint.objects.create(
        nombre="Ana", doc_tipo="DNI", doc_numero="12345678", domicilio="Calle 1", telefono="999", email="a@b.com",
        descripcion_bien="Bolso", tipo="reclamo", detalle="Prueba", pedido_consumidor="Nada",
    )
    enqueue("order.created", {"pedido": pendiente.pk})
    return {"reservada": reservada, "vendida": vendida, "pago": pago, "bank": bank, "clienta": clienta}


def test_sin_modo_o_con_los_dos_modos_no_corre():
    with pytest.raises(CommandError):
        run()
    with pytest.raises(CommandError):
        run("--dry-run", "--confirm")


def test_dry_run_solo_cuenta(store_data):
    out, _ = run("--dry-run")
    assert "no se borró nada" in out
    assert "pedidos" in out and "comprobantes (archivos)" in out
    assert "Se liberarían 1 reservas activas (2 unidades)" in out
    assert f"{store_data['vendida'].sku}: 1" in out  # lo vendido se informa, no se devuelve
    assert Order.objects.count() == 2 and Customer.objects.count() == 2 and Complaint.objects.count() == 1
    assert StockReservation.objects.filter(estado="activa").count() == 1


def test_confirm_borra_lo_de_prueba_y_conserva_catalogo_stock_staff_y_ajustes(store_data, admin_role, superuser, django_capture_on_commit_callbacks):
    reservada, vendida, pago = store_data["reservada"], store_data["vendida"], store_data["pago"]
    storage, archivo = pago.comprobante.storage, pago.comprobante.name
    assert storage.exists(archivo)

    with django_capture_on_commit_callbacks(execute=True):
        out, _ = run("--confirm")

    assert "Se liberaron 1 reservas activas" in out and "stock consistente" in out
    for model in (Order, Payment, PaymentEvent, Customer, Address, Consent, Cart, StockAlert, Complaint):
        assert model.objects.count() == 0, model.__name__
    from apps.integrations.models import WebhookOutbox

    assert WebhookOutbox.objects.count() == 0
    assert not User.objects.filter(pk=store_data["clienta"].pk).exists()
    assert not storage.exists(archivo)  # el archivo del comprobante también

    # Se conserva: catálogo, stock físico, staff, superusuario, ajustes y cuentas bancarias.
    assert Product.objects.count() == 1 and ProductVariant.objects.count() == 2
    reservada.refresh_from_db()
    vendida.refresh_from_db()
    assert (reservada.stock_disponible, reservada.stock_reservado) == (5, 0)  # la reserva volvió
    assert (vendida.stock_disponible, vendida.stock_reservado) == (2, 0)  # lo vendido no se toca
    assert User.objects.filter(pk__in=[admin_role.pk, superuser.pk]).count() == 2
    assert StoreSettings.load().whatsapp == "51999888777"
    assert BankAccount.objects.filter(pk=store_data["bank"].pk).exists()

    # El libro de movimientos queda completo y cuadra: hay una liberación por la reserva devuelta.
    assert InventoryMovement.objects.filter(variante=reservada, tipo="liberacion", delta_reservado=-2).exists()
    assert stock.audit_stock() == []


def test_si_al_final_el_stock_no_cuadra_no_se_borra_nada(store_data, monkeypatch, django_capture_on_commit_callbacks):
    calls = iter([set(), {"SKU-ROTO"}])  # cuadra al empezar, no cuadra al terminar
    monkeypatch.setattr(purge, "_audited_skus", lambda: next(calls))
    archivo = store_data["pago"].comprobante.name
    with django_capture_on_commit_callbacks(execute=True), pytest.raises(CommandError, match="no se borró nada"):
        run("--confirm")
    assert Order.objects.count() == 2 and Payment.objects.count() == 1 and Complaint.objects.count() == 1
    assert StockReservation.objects.filter(estado="activa").count() == 1
    store_data["reservada"].refresh_from_db()
    assert store_data["reservada"].stock_reservado == 2
    assert store_data["pago"].comprobante.storage.exists(archivo)  # transacción deshecha: el archivo sigue


def test_no_limpia_si_el_stock_ya_estaba_descuadrado(store_data):
    ProductVariant.objects.filter(pk=store_data["vendida"].pk).update(stock_disponible=99)  # cambio sin movimiento
    with pytest.raises(CommandError, match="audit_stock"):
        run("--confirm")
    assert Order.objects.count() == 2
    _, err = run("--dry-run")  # el dry-run avisa sin fallar
    assert "no cuadra" in err
