"""Aviso a la dueña cuando una clienta sube su comprobante: un correo con el pedido y la captura adjunta.

Va a `StoreSettings.correo_avisos` (se cambia en el panel, en Ajustes). Sin ese correo o sin servidor de correo
configurado no se envía nada. El correo lleva datos de la clienta, así que solo sale hacia ese buzón.
"""
import logging
import mimetypes
from pathlib import PurePosixPath

from django.conf import settings
from django.core.mail import EmailMessage
from django.utils import timezone

from apps.accounts.emails import correo_configurado
from apps.core.models import StoreSettings

from .models import Payment

logger = logging.getLogger(__name__)

MESES = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "set", "oct", "nov", "dic")


def fecha_hora(momento) -> str:
    """9 dic 2026, 3:42 p. m. (hora de Lima)."""
    t = timezone.localtime(momento)
    hora = t.hour % 12 or 12
    return f"{t.day} {MESES[t.month - 1]} {t.year}, {hora}:{t.minute:02d} {'a. m.' if t.hour < 12 else 'p. m.'}"


def armar_aviso(payment: Payment, destino: str) -> EmailMessage:
    order = payment.pedido
    cliente = order.cliente
    metodo = payment.get_metodo_display()
    if payment.nota.startswith("Transferencia "):
        metodo = payment.nota
    contacto = " · ".join(x for x in (cliente.nombre, cliente.telefono, cliente.email) if x)
    lineas = [
        "Hola,",
        "",
        "Una clienta subió su comprobante de pago. Revisa la captura adjunta y apruébalo o recházalo en el panel.",
        "",
        f"Pedido: #{order.pk}",
        f"Fecha y hora: {fecha_hora(payment.creado_en)}",
        f"Monto pagado: S/ {payment.monto:.2f} ({metodo})",
        f"Total del pedido: S/ {order.total_pen:.2f}",
        f"Clienta: {contacto}",
        f"Entrega: {order.get_metodo_entrega_display()}",
        "",
        "Productos:",
        *(f"• {i.cantidad} × {i.nombre_snapshot} — S/ {i.subtotal:.2f}" for i in order.items.all()),
        "",
        f"Ver el pedido: {settings.SITE_URL}/admin/pedidos/{order.pk}",
    ]
    mensaje = EmailMessage(
        subject=f"Nuevo pago por revisar · Pedido #{order.pk} · S/ {payment.monto:.2f}",
        body="\n".join(lineas),
        to=[destino],
        reply_to=[cliente.email] if cliente.email else None,
    )
    if payment.comprobante:
        extension = PurePosixPath(payment.comprobante.name).suffix.lower() or ".jpg"
        try:
            with payment.comprobante.open("rb") as f:
                contenido = f.read()
        except OSError as exc:  # el aviso sale igual; la captura se ve en el panel
            logger.warning("No se pudo adjuntar el comprobante del pedido %s (%s).", order.pk, type(exc).__name__)
            mensaje.body += "\n\nNo pudimos adjuntar la captura: mírala en el panel."
        else:
            tipo = mimetypes.guess_type(f"x{extension}")[0] or "image/jpeg"
            mensaje.attach(f"comprobante-pedido-{order.pk}{extension}", contenido, tipo)
    return mensaje


def avisar_comprobante(payment_id: int) -> bool:
    """Envía el aviso. Devuelve False si no hay a quién o cómo enviarlo; un error de envío sube para reintentar."""
    destino = StoreSettings.load().correo_avisos.strip()
    if not destino or not correo_configurado():
        return False
    payment = Payment.objects.select_related("pedido__cliente").filter(pk=payment_id).first()
    if payment is None:
        return False
    armar_aviso(payment, destino).send()
    logger.info("Aviso de comprobante enviado (pedido %s).", payment.pedido_id)
    return True
