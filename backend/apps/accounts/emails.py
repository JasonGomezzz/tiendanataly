"""Correos de la cuenta: restablecer la contraseña y confirmar el correo al registrarse.

Solo van al correo de la propia clienta. Cada enlace dice cuánto dura, tomado de la configuración.
Si el servidor de correo falla se registra el tipo de error (sin el correo ni el enlace) y la vista
decide qué responder: nunca un 500 que delate que la cuenta existe.
"""
import logging
from urllib.parse import urlencode

from django.conf import settings
from django.core.mail import send_mail

from .verification import crear_token

logger = logging.getLogger(__name__)

SMTP_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
# No entrega nada a nadie: con este backend ningún enlace llegaría.
DUMMY_BACKEND = "django.core.mail.backends.dummy.EmailBackend"


def correo_configurado() -> bool:
    """¿Hay cómo hacer llegar un correo? SMTP necesita EMAIL_HOST; la consola (desarrollo) y la memoria (tests) cuentan."""
    backend = settings.EMAIL_BACKEND
    if backend == SMTP_BACKEND:
        return bool(str(settings.EMAIL_HOST or "").strip())
    return backend != DUMMY_BACKEND


def registro_con_correo_disponible() -> bool:
    """¿Se puede crear una cuenta con correo y contraseña?

    Con ACCOUNT_EMAIL_VERIFICATION la cuenta solo sirve después de abrir el enlace del correo: sin correo
    configurado nadie podría terminar el registro, así que no se ofrece (la compra como invitada sigue igual).
    """
    return not settings.ACCOUNT_EMAIL_VERIFICATION or correo_configurado()


def duracion(segundos) -> str:
    """Texto para el correo: 3600 → «1 hora», 172800 → «48 horas», 5400 → «1 hora y 30 minutos»."""
    horas, resto = divmod(int(segundos), 3600)
    minutos = resto // 60
    partes = []
    if horas:
        partes.append(f"{horas} hora{'s' if horas != 1 else ''}")
    if minutos:
        partes.append(f"{minutos} minuto{'s' if minutos != 1 else ''}")
    return " y ".join(partes) or "menos de 1 minuto"


def _enviar(asunto, cuerpo, user, que) -> bool:
    try:
        send_mail(asunto, cuerpo, None, [user.email])
    except OSError as exc:  # smtplib.SMTPException también es OSError
        logger.error("No se pudo enviar el correo de %s (%s).", que, type(exc).__name__)
        return False
    return True


def enviar_restablecer_contrasena(user, uid, token) -> bool:
    cuerpo = (
        "Hola,\n\n"
        "Usa este enlace para elegir una nueva contraseña:\n"
        f"{settings.SITE_URL}/restablecer?uid={uid}&token={token}\n\n"
        f"Vence en {duracion(settings.PASSWORD_RESET_TIMEOUT)} y sirve una sola vez. "
        "Al cambiar tu contraseña cerramos tu sesión en los demás dispositivos.\n\n"
        "Si no lo pediste tú, ignora este mensaje: tu contraseña no cambia."
    )
    return _enviar(f"Restablece tu contraseña de {settings.STORE_NAME}", cuerpo, user, "restablecer contraseña")


def enviar_verificacion(user) -> bool:
    enlace = f"{settings.SITE_URL}/verificar-correo?{urlencode({'token': crear_token(user)})}"
    cuerpo = (
        "Hola,\n\n"
        f"Gracias por crear tu cuenta en {settings.STORE_NAME}. Confirma tu correo con este enlace:\n"
        f"{enlace}\n\n"
        f"Vence en {duracion(settings.EMAIL_VERIFICATION_TIMEOUT)}. Después de confirmarlo, ingresa con tu correo y tu contraseña.\n\n"
        "Si no creaste una cuenta, ignora este mensaje."
    )
    return _enviar(f"Confirma tu correo en {settings.STORE_NAME}", cuerpo, user, "verificación")
