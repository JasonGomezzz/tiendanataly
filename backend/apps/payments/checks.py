"""Avisos de configuración de pagos (`manage.py check`; también salen en el log al correr `migrate` al arrancar).

Son advertencias, no errores: la tienda arranca igual y cobra con Yape, Plin y transferencia.
"""
from django.conf import settings
from django.core import checks


@checks.register()
def culqi_config_check(app_configs=None, **kwargs):
    issues = []
    if settings.PAYMENTS_PROVIDER == "culqi" and not settings.CULQI_ENABLED:
        issues.append(checks.Warning(
            "PAYMENTS_PROVIDER=culqi pero Culqi está en pausa (CULQI_ENABLED apagado): la tienda no ofrece tarjeta.",
            hint="Deja PAYMENTS_PROVIDER=manual_yape_plin, o reactiva Culqi siguiendo docs/pagos-culqi.md.",
            id="payments.W001",
        ))
    if settings.CULQI_ENABLED and not (settings.CULQI_PUBLIC_KEY and settings.CULQI_SECRET_KEY):
        issues.append(checks.Warning(
            "CULQI_ENABLED está encendido sin CULQI_PUBLIC_KEY y CULQI_SECRET_KEY: la tienda no ofrece tarjeta.",
            hint="Configura ambas llaves (y CULQI_WEBHOOK_SECRET) o apaga CULQI_ENABLED.",
            id="payments.W002",
        ))
    return issues
