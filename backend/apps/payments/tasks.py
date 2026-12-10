import logging

from celery import shared_task

from .avisos import avisar_comprobante

logger = logging.getLogger(__name__)


@shared_task(autoretry_for=(OSError,), retry_backoff=60, retry_backoff_max=900, max_retries=4)
def avisar_comprobante_subido(payment_id):
    """Correo a la dueña con la captura. Si el servidor de correo falla, reintenta (1, 2, 4 y 8 min, más o menos)."""
    return avisar_comprobante(payment_id)
