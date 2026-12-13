from urllib.parse import quote

from apps.core.models import StoreSettings
from apps.payments.avisos import fecha_hora, lineas_entrega
from apps.payments.models import Payment


def linea_pago(order) -> str:
    """El último pago con captura: monto, método y hora, para que la dueña lo busque en su app de Yape o del banco."""
    pago = (
        order.pagos.filter(estado__in=[Payment.Estado.EN_REVISION, Payment.Estado.APROBADO])
        .order_by("-creado_en")
        .first()
    )
    if pago is None:
        return "Pago: todavía no lo hago."
    metodo = pago.nota if pago.nota.startswith("Transferencia ") else pago.get_metodo_display()
    return f"Pago: S/ {pago.monto:.2f} por {metodo}, el {fecha_hora(pago.creado_en)}. Te adjunto mi captura."


def order_message(order):
    """Mensaje prearmado que la clienta envía a la tienda por WhatsApp: qué compró, cuánto pagó y a dónde va."""
    lines = [f"Hola, soy {order.cliente.nombre}. Te escribo por mi pedido #{order.pk} en {StoreSettings.load().nombre_tienda}:"]
    for item in order.items.all():
        lines.append(f"• {item.cantidad} × {item.nombre_snapshot} — S/ {item.subtotal:.2f}")
    if order.descuento_pen:
        lines.append(f"Oferta aplicada: −S/ {order.descuento_pen:.2f}")
    envio = order.envio_detalle or {}
    if envio.get("pago_en_destino"):
        lines.append(f"Envío: lo pago al recoger en {envio.get('courier') or 'la agencia'}")
    elif order.envio_pen:
        tarifa = f" ({envio['tarifa']})" if envio.get("tarifa") else ""
        lines.append(f"Envío: S/ {order.envio_pen:.2f}{tarifa}")
    lines.append(f"Total: S/ {order.total_pen:.2f}")
    if order.tipo_venta == "por_encargo":
        lines.append(f"Adelanto: S/ {order.adelanto_pen:.2f} · Saldo: S/ {order.saldo_pen:.2f}")
    lines.append(linea_pago(order))
    lines.append(f"Entrega: {order.get_metodo_entrega_display()}")
    lines.extend(lineas_entrega(order))
    if order.notas.strip():
        lines.append(f"Notas: {order.notas.strip()}")
    return "\n".join(lines)


def whatsapp_url(text, number=None):
    number = (number or StoreSettings.load().whatsapp or "").strip().lstrip("+")
    if not number:
        return None
    return f"https://wa.me/{number}?text={quote(text)}"


def order_whatsapp(order):
    text = order_message(order)
    return {"text": text, "url": whatsapp_url(text)}
