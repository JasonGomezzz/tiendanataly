from django.apps import AppConfig


class PaymentsConfig(AppConfig):
    name = "apps.payments"
    label = "payments"

    def ready(self):
        from . import checks  # noqa: F401  (registra los avisos de configuración de Culqi)
