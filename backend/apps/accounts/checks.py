"""Avisos de configuración de las cuentas de clientas al arrancar (`migrate`, `runserver` y `manage.py check`).

Son avisos, no errores: la tienda arranca igual y se puede comprar como invitada.
"""
from django.conf import settings
from django.core import checks

from .emails import correo_configurado


@checks.register()
def cuentas_config_check(app_configs=None, **kwargs):
    issues = []
    if settings.ACCOUNT_EMAIL_VERIFICATION and not correo_configurado():
        issues.append(checks.Warning(
            "ACCOUNT_EMAIL_VERIFICATION está activo y no hay correo configurado: la tienda no ofrece crear cuenta "
            "con correo y contraseña (nadie recibiría el enlace de confirmación).",
            hint="Configura EMAIL_HOST y las demás variables EMAIL_* (ver docs/despliegue.md). Mientras tanto se puede "
                 "comprar sin cuenta y, si está activo, entrar con Google (docs/acceso-con-google.md).",
            id="accounts.W001",
        ))
    client_id = settings.GOOGLE_OAUTH_CLIENT_ID
    if client_id and not client_id.endswith(".apps.googleusercontent.com"):
        issues.append(checks.Warning(
            "GOOGLE_OAUTH_CLIENT_ID no parece un ID de cliente de Google: ningún token calzaría y nadie podría entrar con Google.",
            hint="Copia el ID de cliente web (termina en .apps.googleusercontent.com) de Google Cloud → Credenciales. "
                 "Nunca el secreto del cliente.",
            id="accounts.W002",
        ))
    return issues
