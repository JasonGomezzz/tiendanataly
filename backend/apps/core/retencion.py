"""Conservación de datos (Ley 29733): borra o anonimiza a tiempo lo que ya no hace falta.

Corre todos los días con Celery beat (tarea `limpiar_datos_vencidos`, ver config/celery.py) y a mano con
`python manage.py limpiar_datos_vencidos [--dry-run]`. Plazos en días, configurables por entorno (RETENCION_*):

| Dato                                          | Qué se hace                                   | Por defecto              |
|-----------------------------------------------|-----------------------------------------------|--------------------------|
| Carritos                                      | se borran (con sus ítems)                     | 30 sin actividad         |
| Sesiones vencidas                             | se borran (lo mismo que `clearsessions`)      | al vencer                |
| Eventos salientes (outbox de n8n) ENVIADOS    | se borran                                     | 90 desde el envío        |
| Eventos de pago PROCESADOS (webhooks)         | se borran                                     | 180 desde que llegaron   |
| Comprobantes de pagos RECHAZADOS              | se borra el ARCHIVO; el registro del pago queda | 90 desde la revisión   |
| Pedidos EXPIRADOS o CANCELADOS sin pago       | se anonimizan                                 | 180 sin movimiento       |

NO se tocan los pedidos pagados (tampoco los cancelados después de pagar), los comprobantes aprobados ni los
pagos en revisión: son respaldo contable y su plazo lo define un contador (pendiente). Un pedido con un pago
aprobado o en revisión nunca se anonimiza, aunque esté cancelado o expirado.

Anonimizar un pedido quita la dirección exacta, la referencia, las notas y el documento; quedan departamento,
provincia, distrito y ubigeo (la página Ventas agrupa por ellos), montos, productos y UTM. Si la clienta compró
como invitada y TODOS sus pedidos están en ese caso, se anonimiza también con `Customer.anonymize` (nombre,
teléfono, correo y documento) y se borra la IP de sus consentimientos. Las clientas con cuenta conservan su
perfil mientras la cuenta exista: lo borran ellas desde «Eliminar mi cuenta».

Cada regla trabaja en bloques de RETENCION_LOTE filas, cada bloque en su propia transacción, y es idempotente:
si se corre dos veces seguidas, la segunda no encuentra nada. Un archivo de comprobante se borra antes de vaciar
el campo; si el almacenamiento falla, el registro queda como estaba y se reintenta al día siguiente.
"""
import logging
from dataclasses import dataclass, field
from datetime import timedelta
from importlib import import_module

from django.conf import settings
from django.core import checks
from django.core.exceptions import ImproperlyConfigured
from django.db import transaction
from django.db.models import Exists, OuterRef
from django.db.models.functions import Coalesce
from django.utils import timezone

from apps.accounts.models import Consent, Customer
from apps.cart.models import Cart
from apps.integrations.models import WebhookOutbox
from apps.orders.models import Order
from apps.payments.models import Payment, PaymentEvent

logger = logging.getLogger(__name__)

# Lo que queda de la dirección de un pedido anonimizado: la página Ventas agrupa por departamento y distrito.
DIRECCION_QUE_QUEDA = ("departamento", "provincia", "distrito", "ubigeo")
SESIONES_EN_BASE = {"django.contrib.sessions.backends.db", "django.contrib.sessions.backends.cached_db"}
PAGOS_QUE_BLOQUEAN = (Payment.Estado.APROBADO, Payment.Estado.EN_REVISION)
NOMBRES_PLAZOS = (
    "RETENCION_CARRITOS_DIAS", "RETENCION_OUTBOX_ENVIADOS_DIAS", "RETENCION_EVENTOS_PAGO_DIAS",
    "RETENCION_COMPROBANTES_RECHAZADOS_DIAS", "RETENCION_PEDIDOS_SIN_PAGO_DIAS",
)

# Orden y nombre de cada regla en el informe (comando, log y resultado de la tarea).
REGLAS = {
    "carritos": "carritos sin actividad",
    "sesiones": "sesiones vencidas",
    "outbox": "eventos salientes enviados",
    "eventos_pago": "eventos de pago procesados",
    "comprobantes": "archivos de comprobantes rechazados",
    "pedidos": "pedidos sin pago anonimizados",
    "clientas": "clientas invitadas anonimizadas",
}


@dataclass
class Resultado:
    dry_run: bool
    conteos: dict[str, int] = field(default_factory=dict)
    comprobantes_con_error: list[int] = field(default_factory=list)

    def como_dict(self):
        return {"dry_run": self.dry_run, **self.conteos, "comprobantes_con_error": len(self.comprobantes_con_error)}


def _entero_positivo(nombre):
    valor = getattr(settings, nombre)
    if isinstance(valor, bool) or not isinstance(valor, int) or valor < 1:
        raise ImproperlyConfigured(f"{nombre} debe ser un número entero mayor que 0 (vale {valor!r}).")
    return valor


def _limite(nombre, now):
    return now - timedelta(days=_entero_positivo(nombre))


@checks.register()
def retencion_config_check(app_configs=None, **kwargs):
    """Un plazo en 0, negativo o vacío borraría de más: `migrate` (al arrancar) y `manage.py check` lo frenan."""
    issues = []
    for nombre in (*NOMBRES_PLAZOS, "RETENCION_LOTE"):
        try:
            _entero_positivo(nombre)
        except ImproperlyConfigured as exc:
            issues.append(checks.Error(str(exc), hint="Revisa las variables RETENCION_* del .env.", id="core.E001"))
    return issues


def plazos():
    """Plazos vigentes en días (también los muestra la página de privacidad)."""
    return {
        "carritos_dias": _entero_positivo("RETENCION_CARRITOS_DIAS"),
        "outbox_dias": _entero_positivo("RETENCION_OUTBOX_ENVIADOS_DIAS"),
        "eventos_pago_dias": _entero_positivo("RETENCION_EVENTOS_PAGO_DIAS"),
        "comprobantes_rechazados_dias": _entero_positivo("RETENCION_COMPROBANTES_RECHAZADOS_DIAS"),
        "pedidos_sin_pago_dias": _entero_positivo("RETENCION_PEDIDOS_SIN_PAGO_DIAS"),
    }


# --- Qué vence (querysets; el --dry-run solo los cuenta) ----------------------------------------------

def carritos_vencidos(now):
    """Sin actividad: `Cart.touch` mueve `actualizado_en` al agregar, cambiar o quitar productos."""
    return Cart.objects.filter(actualizado_en__lt=_limite("RETENCION_CARRITOS_DIAS", now))


def _sesiones_en_base():
    return settings.SESSION_ENGINE in SESIONES_EN_BASE


def sesiones_vencidas(now):
    """Solo si las sesiones viven en la base (motor por defecto); en caché o cookie vencen solas."""
    if not _sesiones_en_base():
        return None
    return import_module(settings.SESSION_ENGINE).SessionStore.get_model_class().objects.filter(expire_date__lt=now)


def outbox_enviado_vencido(now):
    return WebhookOutbox.objects.filter(
        estado=WebhookOutbox.Estado.ENVIADO, enviado_en__lt=_limite("RETENCION_OUTBOX_ENVIADOS_DIAS", now),
    )


def eventos_pago_vencidos(now):
    """Los webhooks se procesan al llegar (no hay fecha de proceso aparte): se cuenta desde `recibido_en`.
    Los no procesados se quedan para revisarlos."""
    return PaymentEvent.objects.filter(procesado=True, recibido_en__lt=_limite("RETENCION_EVENTOS_PAGO_DIAS", now))


def comprobantes_rechazados_vencidos(now):
    """Pagos rechazados que aún tienen archivo. Fecha: la revisión (o la última actualización si no la hay)."""
    return (
        Payment.objects.filter(estado=Payment.Estado.RECHAZADO)
        .exclude(comprobante="")
        .alias(fecha_rechazo=Coalesce("revisado_en", "actualizado_en"))
        .filter(fecha_rechazo__lt=_limite("RETENCION_COMPROBANTES_RECHAZADOS_DIAS", now))
    )


def _pedidos_sin_pago(now):
    """Expirados o cancelados, sin movimiento en el plazo y sin ningún pago aprobado ni en revisión."""
    bloquean = Payment.objects.filter(pedido=OuterRef("pk"), estado__in=PAGOS_QUE_BLOQUEAN)
    return (
        Order.objects.filter(
            estado__in=(Order.Estado.EXPIRADO, Order.Estado.CANCELADO),
            actualizado_en__lt=_limite("RETENCION_PEDIDOS_SIN_PAGO_DIAS", now),
        )
        .exclude(Exists(bloquean))
    )


def pedidos_por_anonimizar(now):
    return _pedidos_sin_pago(now).filter(anonimizado=False)


def clientas_por_anonimizar(now):
    """Invitadas (sin cuenta) con al menos un pedido y TODOS sus pedidos sin pago y vencidos."""
    tiene_pedidos = Order.objects.filter(cliente=OuterRef("pk"))
    otro_pedido = Order.objects.filter(cliente=OuterRef("pk")).exclude(pk__in=_pedidos_sin_pago(now).values("pk"))
    return Customer.objects.filter(user__isnull=True, anonimizado=False).filter(Exists(tiene_pedidos)).exclude(Exists(otro_pedido))


# --- Cómo se limpia (en bloques, cada uno en su transacción) --------------------------------------------

def _borrar_en_bloques(qs, lote):
    total = 0
    while True:
        with transaction.atomic():
            pks = list(qs.order_by("pk").values_list("pk", flat=True)[:lote])
            if not pks:
                return total
            # Se vuelve a filtrar con la misma condición: lo que tuvo actividad recién no se borra.
            _, por_modelo = qs.filter(pk__in=pks).delete()
        borrados = por_modelo.get(qs.model._meta.label, 0)
        if not borrados:
            return total
        total += borrados


def _borrar_sesiones(now, lote):
    qs = sesiones_vencidas(now)
    if qs is not None:
        return _borrar_en_bloques(qs, lote)
    try:
        import_module(settings.SESSION_ENGINE).SessionStore.clear_expired()
    except NotImplementedError:  # p. ej. sesiones en caché: vencen solas
        pass
    return 0


def _borrar_comprobantes(qs, lote, con_error):
    total = 0
    while True:
        with transaction.atomic():
            pagos = list(qs.exclude(pk__in=con_error).select_for_update().order_by("pk")[:lote])
            if not pagos:
                return total
            borrados = []
            for pago in pagos:
                try:
                    pago.comprobante.storage.delete(pago.comprobante.name)
                except Exception as exc:  # noqa: BLE001 - un archivo que no se puede borrar no frena el resto
                    logger.warning("No se pudo borrar el comprobante del pago %s: %s", pago.pk, exc.__class__.__name__)
                    con_error.append(pago.pk)
                    continue
                borrados.append(pago.pk)
            # update() no toca actualizado_en ni la nota: el pago sigue igual, solo sin la imagen.
            Payment.objects.filter(pk__in=borrados).update(comprobante="")
        total += len(borrados)


def _anonimizar_pedidos(qs, lote):
    total = 0
    while True:
        with transaction.atomic():
            pedidos = list(qs.select_for_update().order_by("pk")[:lote])
            if not pedidos:
                return total
            for pedido in pedidos:
                direccion = pedido.direccion_entrega if isinstance(pedido.direccion_entrega, dict) else {}
                pedido.direccion_entrega = {k: direccion[k] for k in DIRECCION_QUE_QUEDA if k in direccion}
                pedido.notas = ""
                pedido.doc_tipo = pedido.doc_numero = ""
                pedido.anonimizado = True
            Order.objects.bulk_update(pedidos, ["direccion_entrega", "notas", "doc_tipo", "doc_numero", "anonimizado"])
        total += len(pedidos)


def _anonimizar_clientas(qs, lote):
    total = 0
    while True:
        with transaction.atomic():
            clientas = list(qs.select_for_update().order_by("pk")[:lote])
            if not clientas:
                return total
            for clienta in clientas:
                clienta.anonymize()
            Consent.objects.filter(customer__in=clientas).update(ip=None)
        total += len(clientas)


def limpiar_datos_vencidos(*, dry_run=False, now=None):
    """Aplica (o con dry_run solo cuenta) todas las reglas. Devuelve un Resultado con lo hecho por regla."""
    now = now or timezone.now()
    lote = _entero_positivo("RETENCION_LOTE")
    plazos()  # valida todos los plazos antes de tocar nada
    resultado = Resultado(dry_run=dry_run)

    if dry_run:
        sesiones = sesiones_vencidas(now)
        resultado.conteos = {
            "carritos": carritos_vencidos(now).count(),
            "sesiones": sesiones.count() if sesiones is not None else 0,
            "outbox": outbox_enviado_vencido(now).count(),
            "eventos_pago": eventos_pago_vencidos(now).count(),
            "comprobantes": comprobantes_rechazados_vencidos(now).count(),
            "pedidos": pedidos_por_anonimizar(now).count(),
            "clientas": clientas_por_anonimizar(now).count(),
        }
    else:
        resultado.conteos = {
            "carritos": _borrar_en_bloques(carritos_vencidos(now), lote),
            "sesiones": _borrar_sesiones(now, lote),
            "outbox": _borrar_en_bloques(outbox_enviado_vencido(now), lote),
            "eventos_pago": _borrar_en_bloques(eventos_pago_vencidos(now), lote),
            "comprobantes": _borrar_comprobantes(comprobantes_rechazados_vencidos(now), lote, resultado.comprobantes_con_error),
            "pedidos": _anonimizar_pedidos(pedidos_por_anonimizar(now), lote),
            # La condición de la clienta mira el estado y la fecha de sus pedidos, no si ya se anonimizaron.
            "clientas": _anonimizar_clientas(clientas_por_anonimizar(now), lote),
        }

    logger.info(
        "Limpieza de datos vencidos%s: %s%s",
        " (simulación, no se cambió nada)" if dry_run else "",
        ", ".join(f"{REGLAS[k]}={v}" for k, v in resultado.conteos.items()),
        f", comprobantes con error={len(resultado.comprobantes_con_error)}" if resultado.comprobantes_con_error else "",
    )
    return resultado
