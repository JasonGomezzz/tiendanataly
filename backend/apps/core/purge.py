"""Limpieza de los datos de prueba antes de abrir la tienda al público (`manage.py purge_test_data`).

Borra todo lo que generan las compras y formularios de prueba:
pedidos (con ítems e historial), pagos y sus comprobantes (también los archivos), eventos de pago,
clientas con sus direcciones y consentimientos, cuentas de clientas (usuarios sin staff ni superusuario),
carritos, avisos de stock, hojas del Libro de Reclamaciones y eventos salientes (outbox de n8n).

No toca: productos, variantes, fotos, stock físico, libro de movimientos, usuarios staff y superusuarios,
ajustes de la tienda, cuentas bancarias, zonas de envío, tipo de cambio ni el registro de auditoría.

Stock: las reservas activas de los pedidos se liberan con el servicio de inventario (cada una deja su
movimiento de liberación), así `audit_stock` sigue cuadrando. Lo que un pedido de prueba ya vendió
(bajó stock físico al aprobarse) NO se devuelve solo: se informa por SKU para ajustarlo a mano con motivo,
porque solo la dueña sabe si esa unidad se entregó o sigue en el almacén.

Todo ocurre en una sola transacción: si algo falla, o si al final el stock no cuadra con el libro de
movimientos, no se borra nada. Los archivos se borran solo después de confirmar la transacción.
"""
import logging
from dataclasses import dataclass, field

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Sum

from apps.accounts.models import Address, Consent, Customer
from apps.cart.models import Cart
from apps.catalog.models import StockAlert
from apps.integrations.models import WebhookOutbox
from apps.inventory import services as stock
from apps.inventory.models import InventoryMovement, StockReservation
from apps.legal.models import Complaint
from apps.orders.models import Order, OrderItem, OrderStatusHistory
from apps.payments.models import Payment, PaymentEvent

logger = logging.getLogger(__name__)
RELEASE_REASON = "Limpieza de datos de prueba antes del lanzamiento"


class PurgeError(Exception):
    pass


@dataclass
class PurgeReport:
    counts: dict[str, int]
    reservas_activas: int
    unidades_reservadas: int
    vendidas_por_sku: dict[str, int] = field(default_factory=dict)
    archivos: list[str] = field(default_factory=list)
    archivos_no_borrados: list[str] = field(default_factory=list)


def _customer_users():
    return get_user_model().objects.filter(is_staff=False, is_superuser=False)


def _report():
    active = StockReservation.objects.filter(estado=StockReservation.Estado.ACTIVA, pedido__isnull=False)
    sold = (
        InventoryMovement.objects.filter(tipo=InventoryMovement.Tipo.VENTA, pedido__isnull=False)
        .values("variante__sku").annotate(unidades=Sum("delta_disponible")).order_by("variante__sku")
    )
    payments_with_file = Payment.objects.exclude(comprobante="")
    return PurgeReport(
        counts={
            "pedidos": Order.objects.count(),
            "ítems de pedido": OrderItem.objects.count(),
            "cambios de estado": OrderStatusHistory.objects.count(),
            "pagos": Payment.objects.count(),
            "comprobantes (archivos)": payments_with_file.count(),
            "eventos de pago": PaymentEvent.objects.count(),
            "clientas": Customer.objects.count(),
            "direcciones": Address.objects.count(),
            "consentimientos": Consent.objects.count(),
            "cuentas de clientas": _customer_users().count(),
            "carritos": Cart.objects.count(),
            "avisos de stock": StockAlert.objects.count(),
            "reclamaciones": Complaint.objects.count(),
            "eventos salientes (outbox)": WebhookOutbox.objects.count(),
        },
        reservas_activas=active.count(),
        unidades_reservadas=active.aggregate(t=Sum("cantidad"))["t"] or 0,
        vendidas_por_sku={row["variante__sku"]: -row["unidades"] for row in sold if row["unidades"]},
        archivos=list(payments_with_file.values_list("comprobante", flat=True)),
    )


def _audited_skus():
    """SKUs cuyo stock no cuadra con el libro de movimientos (cada problema empieza con «SKU:»)."""
    return {problem.split(":", 1)[0] for problem in stock.audit_stock()}


def purge_test_data(*, dry_run=True):
    """Cuenta (dry_run) o borra los datos de prueba. Devuelve un PurgeReport con lo que había."""
    if dry_run:
        return _report()

    storage = Payment._meta.get_field("comprobante").storage
    with transaction.atomic():
        if _audited_skus():
            raise PurgeError("El stock ya no cuadra con el libro de movimientos. Corre `audit_stock`, corrígelo y vuelve a intentar.")
        report = _report()

        # 1. Devolver lo reservado por pedidos de prueba con el servicio de inventario (deja movimiento).
        for reservation in StockReservation.objects.filter(estado=StockReservation.Estado.ACTIVA, pedido__isnull=False).order_by("variante_id", "pk"):
            stock.release(reservation, RELEASE_REASON)

        # 2. Borrar en orden de dependencias (pagos y pedidos protegen a lo que referencian).
        PaymentEvent.objects.all().delete()
        Payment.objects.all().delete()
        Order.objects.all().delete()  # ítems, historial y reservas en cascada; los movimientos quedan sin pedido
        Customer.objects.all().delete()  # direcciones y consentimientos en cascada
        _customer_users().delete()  # sus carritos en cascada
        Cart.objects.all().delete()  # carritos de invitadas y del staff
        StockAlert.objects.all().delete()
        Complaint.objects.all().delete()
        WebhookOutbox.objects.all().delete()

        # 3. Si el stock no cuadra al final, se deshace todo.
        if _audited_skus():
            raise PurgeError("Después de limpiar, el stock no cuadraría con el libro de movimientos: no se borró nada.")

        # 4. Los archivos se borran solo si la transacción se confirmó.
        transaction.on_commit(lambda: _delete_files(storage, report))
    return report


def _delete_files(storage, report):
    for name in report.archivos:
        try:
            storage.delete(name)
        except Exception as exc:  # un archivo que falta o no se puede borrar no debe esconder el resto
            logger.warning("No se pudo borrar el comprobante %s: %s", name, exc.__class__.__name__)
            report.archivos_no_borrados.append(name)
