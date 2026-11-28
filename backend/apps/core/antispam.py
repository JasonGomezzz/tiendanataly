"""Antispam de los formularios públicos: honeypot y Cloudflare Turnstile (opcional).

Se usa en checkout, registro, recuperar contraseña, comprobante de pago y Libro de Reclamaciones,
además de los límites por IP que ya tiene cada vista.

- Honeypot: campo oculto `sitio_web`. Una persona no lo ve ni lo llena; un bot que completa todo, sí.
  Si llega lleno, la vista responde como si todo hubiera salido bien, pero no crea nada: así el bot
  no aprende a esquivarlo.
- Turnstile: solo si existe TURNSTILE_SECRET_KEY (sin llave no se pide nada). El token del navegador se
  valida aquí con siteverify, con tiempo límite y sin datos personales: ni la IP ni nada del formulario.
  Decisión: si Cloudflare no responde (caída, tiempo agotado o error suyo) o nuestra llave está mal
  configurada, se FALLA ABIERTO: el formulario pasa y queda un aviso en el log. Una caída ajena no debe
  frenar las ventas, y el honeypot y los límites por IP siguen activos. Un token ausente, falso, vencido
  o ya usado siempre se rechaza.
"""
import json
import logging
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings
from rest_framework import status
from rest_framework.response import Response

logger = logging.getLogger(__name__)

HONEYPOT_FIELD = "sitio_web"
TOKEN_FIELD = "turnstile_token"
SITEVERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
MAX_TOKEN_LENGTH = 2048  # límite documentado por Cloudflare
# Errores que son culpa nuestra o de Cloudflare, no de quien llena el formulario.
_SERVER_SIDE_ERRORS = {"missing-input-secret", "invalid-input-secret", "internal-error", "bad-request"}

CAPTCHA_MESSAGE = "No pudimos comprobar que eres una persona. Espera a que cargue la verificación e inténtalo de nuevo."


def honeypot_filled(data) -> bool:
    """¿Llegó lleno el campo trampa?"""
    getter = getattr(data, "get", None)
    value = getter(HONEYPOT_FIELD, "") if getter else ""
    return bool(str(value or "").strip())


def log_honeypot(request):
    # Solo la ruta: nada del formulario ni de quien lo envió.
    logger.info("Honeypot lleno en %s: se descarta sin crear nada.", request.path)


def turnstile_enabled() -> bool:
    return bool(settings.TURNSTILE_SECRET_KEY)


def verify_turnstile(token) -> bool:
    """True si el token es válido, si Turnstile está apagado o si Cloudflare no pudo responder (falla abierto)."""
    if not turnstile_enabled():
        return True
    token = str(token or "").strip()
    if not token or len(token) > MAX_TOKEN_LENGTH:
        return False
    body = urllib.parse.urlencode({"secret": settings.TURNSTILE_SECRET_KEY, "response": token}).encode()
    req = urllib.request.Request(
        SITEVERIFY_URL, data=body, method="POST", headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    try:
        with urllib.request.urlopen(req, timeout=settings.TURNSTILE_TIMEOUT) as res:
            result = json.loads(res.read().decode() or "{}")
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        logger.warning("Turnstile no respondió (%s): se deja pasar el formulario.", exc.__class__.__name__)
        return True
    if result.get("success") is True:
        return True
    codes = set(result.get("error-codes") or [])
    if codes & _SERVER_SIDE_ERRORS:
        logger.error("Turnstile rechazó la verificación por un problema del servidor %s: revisa TURNSTILE_SECRET_KEY.", sorted(codes))
        return True
    logger.info("Turnstile rechazó un token %s.", sorted(codes))
    return False


def captcha_failed():
    return Response({"detail": CAPTCHA_MESSAGE, "code": "captcha"}, status=status.HTTP_400_BAD_REQUEST)


def check_turnstile(request):
    """Devuelve la respuesta de error si el token no pasa, o None si se puede seguir."""
    return None if verify_turnstile(request.data.get(TOKEN_FIELD, "")) else captcha_failed()
