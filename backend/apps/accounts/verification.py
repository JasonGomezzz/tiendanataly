"""Verificación del correo de las clientas que se registran en la tienda.

- El enlace lleva un token firmado con SECRET_KEY y una sal propia (django.core.signing) que contiene el id
  y el correo de la cuenta, y vence a las EMAIL_VERIFICATION_TIMEOUT (48 h). Si alguien lo altera, la firma
  no calza; si la cuenta cambió de correo o se eliminó, tampoco sirve.
- Abrir el enlace confirma el correo pero NO inicia sesión: un enlace reenviado o filtrado no abre la cuenta
  de nadie, ni sirve para meter a otra persona en una cuenta ajena (login CSRF). Después se ingresa con la
  contraseña de siempre.
- El staff no pasa por aquí: sigue con su 2FA.
"""
import hashlib

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import signing
from django.core.cache import cache

SALT = "apps.accounts.verificar-correo"
MAX_TOKEN_LENGTH = 1024
# Correos de confirmación por dirección y por hora (exista o no la cuenta), además del límite por IP.
REENVIOS_POR_HORA = 3


class EnlaceInvalido(Exception):
    """Enlace alterado, incompleto o de una cuenta que ya no existe."""


class EnlaceVencido(EnlaceInvalido):
    """La firma es buena, pero pasaron más de EMAIL_VERIFICATION_TIMEOUT segundos."""


def crear_token(user) -> str:
    return signing.dumps({"u": user.pk, "e": user.email.lower()}, salt=SALT)


def leer_token(token):
    """Devuelve la clienta dueña del enlace o lanza EnlaceVencido / EnlaceInvalido."""
    token = str(token or "").strip()
    if not token or len(token) > MAX_TOKEN_LENGTH:
        raise EnlaceInvalido
    try:
        data = signing.loads(token, salt=SALT, max_age=settings.EMAIL_VERIFICATION_TIMEOUT)
    except signing.SignatureExpired as exc:
        raise EnlaceVencido from exc
    except signing.BadSignature as exc:
        raise EnlaceInvalido from exc
    if not isinstance(data, dict) or not isinstance(data.get("u"), int):
        raise EnlaceInvalido
    user = get_user_model().objects.filter(pk=data["u"], is_active=True, is_staff=False).first()
    if user is None or user.email.lower() != str(data.get("e", "")).lower():
        raise EnlaceInvalido
    return user


def reenvio_permitido(email) -> bool:
    """¿Se puede mandar otro correo a esta dirección? Se cuenta aunque la cuenta no exista (no revela nada).

    La clave de la caché es un hash: la dirección no queda escrita en Redis.
    """
    clave = "verificar-correo:" + hashlib.sha256(str(email).strip().lower().encode()).hexdigest()
    if cache.add(clave, 1, timeout=60 * 60):
        return True
    try:
        return cache.incr(clave) <= REENVIOS_POR_HORA
    except ValueError:  # venció justo entre add e incr
        cache.set(clave, 1, timeout=60 * 60)
        return True
