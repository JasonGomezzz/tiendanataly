import os

from celery import Celery
from celery.schedules import crontab

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

app = Celery("tiendanataly")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()

app.conf.beat_schedule = {
    "liberar-reservas-vencidas": {
        "task": "apps.orders.tasks.expire_pending_orders",
        "schedule": 60.0,
    },
    "enviar-eventos-pendientes": {
        "task": "apps.integrations.tasks.flush_outbox",
        "schedule": 30.0,
    },
    # Ley 29733: borra o anonimiza los datos vencidos (plazos RETENCION_*), a las 4:00 hora de Lima.
    "limpiar-datos-vencidos": {
        "task": "apps.core.tasks.limpiar_datos_vencidos",
        "schedule": crontab(hour=4, minute=0),
    },
}
