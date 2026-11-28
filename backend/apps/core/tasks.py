from celery import shared_task

from . import retencion


@shared_task
def limpiar_datos_vencidos():
    """Tarea diaria (Celery beat): borra o anonimiza los datos vencidos. Reglas y plazos en apps/core/retencion.py."""
    return retencion.limpiar_datos_vencidos().como_dict()
