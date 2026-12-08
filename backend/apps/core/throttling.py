"""Límites de peticiones de DRF contados por la IP real (apps/core/ip.py), la misma que usan axes y la auditoría.

DRF por sí solo mira REMOTE_ADDR y X-Forwarded-For: las peticiones del servidor de Next (SSR), que no pasan por
Caddy, contarían todas como una sola visitante (la IP del contenedor) y compartirían un único cupo «anon».
"""

from rest_framework.throttling import AnonRateThrottle, ScopedRateThrottle, UserRateThrottle

from .ip import client_ip, es_servidor_next_sin_visitante


class IpRealMixin:
    def get_ident(self, request):
        return client_ip(request)


class AnonThrottle(IpRealMixin, AnonRateThrottle):
    """Visitantes sin sesión, por IP real.

    El servidor de Next cuando pide sin visitante (compilación, ISR, caché de datos compartida) usa el cupo «ssr»
    (THROTTLE_SSR), aparte y generoso: no se salta los límites ni le quita cupo a las visitantes.
    """

    def allow_request(self, request, view):
        if es_servidor_next_sin_visitante(request):
            self.scope = "ssr"
            self.rate = self.get_rate()
            self.num_requests, self.duration = self.parse_rate(self.rate)
        return super().allow_request(request, view)


class UserThrottle(IpRealMixin, UserRateThrottle):
    """Con sesión, por cuenta; sin sesión, por IP real (como DRF)."""

    def get_cache_key(self, request, view):
        if es_servidor_next_sin_visitante(request) and not request.user.is_authenticated:
            return None  # ya lo cuenta AnonThrottle con el cupo «ssr»; contarlo aquí lo dejaría en THROTTLE_USER
        return super().get_cache_key(request, view)


class ScopedThrottle(IpRealMixin, ScopedRateThrottle):
    """Límites por tipo de acción (login, registro, checkout…), por IP real."""
