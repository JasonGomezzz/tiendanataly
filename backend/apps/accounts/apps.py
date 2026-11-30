from django.apps import AppConfig


class AccountsConfig(AppConfig):
    name = "apps.accounts"
    label = "accounts"

    def ready(self):
        from . import checks, signals  # noqa: F401  (avisos de configuración y sesión corta del panel)
