import hmac
import ipaddress

from django.conf import settings
from django.core import checks

# El servidor de Next (SSR) llama a Django directo por la red interna, sin pasar por Caddy: sin X-Forwarded-For,
# REMOTE_ADDR es la IP de su contenedor y todas las visitantes parecerían una sola. Por eso Next manda la IP real
# de la visitante en X-Visitor-Ip junto con el secreto compartido INTERNAL_API_SECRET (frontend/src/lib/api.ts).
# Caddy borra las dos cabeceras si llegan de afuera (infra/Caddyfile); aun así, sin el secreto se ignoran.
CABECERA_SECRETO = "HTTP_X_INTERNAL_API_SECRET"
CABECERA_IP_VISITANTE = "HTTP_X_VISITOR_IP"
LARGO_MINIMO_SECRETO = 32


@checks.register()
def secreto_interno_check(app_configs=None, **kwargs):
    """Un secreto corto (o el de ejemplo sin cambiar) se adivina: avisa en `migrate` y `manage.py check`."""
    secreto = settings.INTERNAL_API_SECRET
    if secreto and len(secreto) < LARGO_MINIMO_SECRETO:
        return [
            checks.Warning(
                f"INTERNAL_API_SECRET tiene menos de {LARGO_MINIMO_SECRETO} caracteres.",
                hint='Genera uno con: python -c "import secrets; print(secrets.token_urlsafe(48))" (ver docs/despliegue.md).',
                id="core.W001",
            )
        ]
    return []


def es_servidor_next(request) -> bool:
    """¿La petición la hace el servidor de Next con el secreto correcto? Comparación en tiempo constante.

    Sin INTERNAL_API_SECRET configurado siempre es False: todo funciona como antes.
    """
    esperado = settings.INTERNAL_API_SECRET
    recibido = request.META.get(CABECERA_SECRETO, "")
    if not esperado or not recibido:
        return False
    return hmac.compare_digest(recibido.encode(), esperado.encode())


def _ip_valida(valor: str) -> str | None:
    try:
        ip = ipaddress.ip_address(valor.strip())
    except ValueError:
        return None
    if ip.version == 6 and ip.ipv4_mapped:  # "::ffff:203.0.113.9" (Node) es la misma visitante que "203.0.113.9"
        ip = ip.ipv4_mapped
    return str(ip)


def ip_visitante_ssr(request) -> str | None:
    """IP de la visitante que manda el servidor de Next, solo si el secreto coincide y es una IP válida."""
    if not es_servidor_next(request):
        return None
    return _ip_valida(request.META.get(CABECERA_IP_VISITANTE, ""))


def es_servidor_next_sin_visitante(request) -> bool:
    """Petición de Next que no es de una visitante (compilación, ISR, revalidación, caché de datos).

    Cuenta por la IP de su contenedor con un cupo propio (THROTTLE_SSR, apps/core/throttling.py): no se salta
    los límites ni comparte el cupo de las visitantes.
    """
    return es_servidor_next(request) and ip_visitante_ssr(request) is None


def client_ip(request, credentials=None):
    """IP real de quien hace la petición.

    1. Petición del servidor de Next con el secreto correcto: la IP de la visitante que manda en X-Visitor-Ip.
    2. Detrás del proxy (Caddy) se usa la ÚLTIMA dirección de X-Forwarded-For: es la que el proxy vio y
       no puede falsificar el cliente (lo que el cliente mande queda a la izquierda).
    3. Sin proxy (desarrollo) o petición interna sin visitante: REMOTE_ADDR.

    La usan el bloqueo por intentos fallidos (axes), los límites de peticiones y la auditoría.
    """
    visitante = ip_visitante_ssr(request)
    if visitante:
        return visitante
    if settings.BEHIND_PROXY:
        forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
        if forwarded:
            return forwarded.split(",")[-1].strip() or None
    return request.META.get("REMOTE_ADDR") or None
