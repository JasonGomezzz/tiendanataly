"""«Continuar con Google» para las clientas (opcional: solo con GOOGLE_OAUTH_CLIENT_ID).

Cómo funciona:

1. La tienda pide un nonce (`GET /api/v1/auth/google/nonce/`): un valor al azar que queda en la sesión de ese
   navegador, del lado del servidor.
2. Google Identity Services muestra su botón oficial; la clienta elige su cuenta en la ventana de Google y el
   navegador recibe un ID token (un JWT firmado por Google) que lleva ese nonce. La tienda no lo guarda en el
   navegador: lo manda una vez a `POST /api/v1/auth/google/`.
3. Aquí se verifica TODO antes de creer un solo dato: la firma con los certificados públicos de Google, que
   `aud` sea nuestro client id, `iss` de Google, que no esté vencido, que el correo esté verificado por Google y
   que el nonce sea el de esta sesión (un token robado no sirve en otro navegador ni dos veces).

Firma, `aud`, `iat` y `exp` los verifica la librería oficial `google-auth` (`google.auth.jwt.decode`, lo mismo que
usa `id_token.verify_oauth2_token`); los certificados se piden a Google con tiempo límite y se guardan en la caché
el tiempo que Google indica, para no pedirlos en cada ingreso. Si llega un token firmado con una llave que no
conocemos (Google las rota), se piden de nuevo como máximo una vez por minuto.

A Google no le mandamos nada: solo descargamos sus certificados públicos. De Google recibimos nombre, correo y
el identificador de la cuenta (`sub`).
"""
import base64
import binascii
import hmac
import json
import logging
import re
import secrets
import urllib.error
import urllib.request

from django.conf import settings
from django.core.cache import cache
from google.auth import exceptions as google_exceptions
from google.auth import jwt as google_jwt

logger = logging.getLogger(__name__)

CERTS_URL = "https://www.googleapis.com/oauth2/v1/certs"
ISSUERS = {"accounts.google.com", "https://accounts.google.com"}
# Dominios donde Google es el dueño del correo: ahí «correo verificado» significa que la cuenta es de quien entra.
DOMINIOS_DE_GOOGLE = {"gmail.com", "googlemail.com"}
SESSION_NONCE = "google_nonce"
CACHE_CERTS = "google-oauth:certs"
CACHE_REFRESCO = "google-oauth:certs-refrescados"
TIMEOUT_SEGUNDOS = 5
DESFASE_RELOJ_SEGUNDOS = 10
CERTS_DURACION_POR_DEFECTO = 60 * 60
CERTS_DURACION_MAXIMA = 6 * 60 * 60
MAX_TOKEN_LENGTH = 4096


class TokenInvalido(Exception):
    """Firma, aud, iss, vencimiento, nonce o formato que no calzan. El mensaje es solo el motivo, sin datos."""


class CorreoNoVerificado(TokenInvalido):
    """El token es bueno, pero Google no verificó el correo de esa cuenta."""


class GoogleNoDisponible(Exception):
    """No se pudieron descargar los certificados de Google (caída, tiempo agotado o respuesta rara)."""


def activo() -> bool:
    return bool(settings.GOOGLE_OAUTH_CLIENT_ID)


def nonce_de_la_sesion(session) -> str:
    """El nonce de este navegador; se crea la primera vez y se reutiliza hasta que se usa para entrar."""
    nonce = session.get(SESSION_NONCE)
    if not nonce:
        nonce = secrets.token_urlsafe(32)
        session[SESSION_NONCE] = nonce
    return nonce


def _max_age(cache_control) -> int:
    match = re.search(r"max-age=(\d+)", cache_control or "")
    segundos = int(match.group(1)) if match else CERTS_DURACION_POR_DEFECTO
    return max(60, min(segundos, CERTS_DURACION_MAXIMA))


def _descargar_certificados() -> dict:
    req = urllib.request.Request(CERTS_URL, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_SEGUNDOS) as res:
            certs = json.loads(res.read().decode() or "{}")
            duracion = _max_age(res.headers.get("Cache-Control"))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        logger.warning("No se pudieron descargar los certificados de Google (%s).", type(exc).__name__)
        raise GoogleNoDisponible from exc
    if not isinstance(certs, dict) or not certs or not all(isinstance(v, str) for v in certs.values()):
        logger.warning("Google devolvió certificados con un formato inesperado.")
        raise GoogleNoDisponible
    cache.set(CACHE_CERTS, certs, timeout=duracion)
    return certs


def certificados(refrescar=False) -> dict:
    """Certificados públicos de Google por id de llave (`kid`), desde la caché si siguen vigentes."""
    certs = cache.get(CACHE_CERTS)
    if certs and not refrescar:
        return certs
    if refrescar and certs and not cache.add(CACHE_REFRESCO, 1, timeout=60):
        return certs  # ya se pidieron hace menos de un minuto: un token con un kid inventado no nos hace llamar a Google
    return _descargar_certificados()


def _kid(token) -> str:
    try:
        cabecera = token.split(".")[0]
        datos = json.loads(base64.urlsafe_b64decode(cabecera + "=" * (-len(cabecera) % 4)))
    except (ValueError, binascii.Error, UnicodeDecodeError) as exc:
        raise TokenInvalido("formato") from exc
    if not isinstance(datos, dict):
        raise TokenInvalido("formato")
    return str(datos.get("kid") or "")


def verificar_id_token(token, nonce_esperado) -> dict:
    """Devuelve los datos del ID token solo si todo calza; si no, lanza TokenInvalido o GoogleNoDisponible."""
    token = str(token or "").strip()
    if not token or len(token) > MAX_TOKEN_LENGTH or token.count(".") != 2:
        raise TokenInvalido("formato")
    if not nonce_esperado:
        raise TokenInvalido("sin nonce en la sesión")
    kid = _kid(token)
    certs = certificados()
    if kid and kid not in certs:
        certs = certificados(refrescar=True)  # Google rotó sus llaves
    try:
        claims = google_jwt.decode(
            token, certs=certs, audience=settings.GOOGLE_OAUTH_CLIENT_ID, clock_skew_in_seconds=DESFASE_RELOJ_SEGUNDOS,
        )
    except (google_exceptions.GoogleAuthError, ValueError, TypeError) as exc:
        # Firma, aud, iat/exp o algoritmo que no calzan. Solo el tipo de error: nunca el token.
        raise TokenInvalido(type(exc).__name__) from exc
    if claims.get("iss") not in ISSUERS:
        raise TokenInvalido("iss")
    if not hmac.compare_digest(str(claims.get("nonce") or ""), str(nonce_esperado)):
        raise TokenInvalido("nonce")
    if not claims.get("sub") or not claims.get("email"):
        raise TokenInvalido("sin sub o correo")
    if claims.get("email_verified") not in (True, "true"):
        raise CorreoNoVerificado("correo sin verificar")
    return claims


def google_es_dueno_del_correo(claims) -> bool:
    """¿Google responde por ese correo? Gmail o Google Workspace (claim `hd`).

    Una cuenta de Google creada con otro correo (Hotmail, del trabajo) quedó «verificada» cuando se creó, pero ese
    correo pudo cambiar de dueño después. Por eso solo se une a una cuenta de la tienda que ya existe si Google es el
    dueño del correo, o si esa cuenta ya estaba unida a esta misma cuenta de Google (`sub`).
    """
    dominio = str(claims.get("email", "")).rsplit("@", 1)[-1].lower()
    return dominio in DOMINIOS_DE_GOOGLE or bool(claims.get("hd"))


def nombre(claims) -> str:
    texto = str(claims.get("name") or "").strip() or " ".join(
        p for p in (str(claims.get("given_name") or "").strip(), str(claims.get("family_name") or "").strip()) if p
    )
    return (texto or str(claims["email"]).split("@")[0])[:120]
