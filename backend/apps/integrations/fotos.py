"""Deja listas en la caché de Next las versiones de cada foto que pide la tienda.

Next convierte cada foto a AVIF o WebP del ancho que pide el navegador la primera vez que alguien la ve. En el
servidor de 2 vCPU eso tarda de 0,5 a 2 s por versión (medido en el ensayo el 10 dic 2026); ya guardada, sale en
milisegundos. Por eso el worker pide cada foto nueva en todos los anchos y formatos antes que la clienta.

La caché vive en un volumen (next_images) y sobrevive a los despliegues: volver a pedir una versión que ya está
lista es casi gratis, así que se puede correr cuantas veces haga falta.
"""
import logging
import time
import urllib.request
from urllib.parse import quote

from django.conf import settings

logger = logging.getLogger(__name__)

# AVIF primero: lo piden los navegadores de hoy. WebP queda para los iPhone con iOS anterior al 16.
FORMATOS = ("image/avif", "image/webp")


def variantes(ruta: str) -> list[tuple[str, str]]:
    """(URL de /_next/image, formato) de cada versión de la foto, en el orden en que se piden."""
    base = settings.FRONTEND_URL.rstrip("/")
    return [
        (f"{base}/_next/image?url={quote(ruta, safe='')}&w={ancho}&q={settings.FOTOS_CALIDAD}", formato)
        for ancho in settings.FOTOS_ANCHOS
        for formato in FORMATOS
    ]


def calentar(rutas, timeout: int = 60) -> dict:
    """Pide a Next cada versión de cada foto, una por una (sin ahogar al servidor). Nunca lanza error: una versión
    que falla solo se registra, y la foto se convertirá igual la primera vez que alguien la vea."""
    rutas = list(rutas)
    listas = fallas = 0
    inicio = time.monotonic()
    for ruta in rutas:
        for url, formato in variantes(ruta):
            pedido = urllib.request.Request(url, headers={"Accept": f"{formato},image/*;q=0.8"})
            try:
                # La URL sale de FRONTEND_URL (configuración) y de la ruta guardada de la foto, no de la clienta.
                with urllib.request.urlopen(pedido, timeout=timeout) as respuesta:  # noqa: S310
                    respuesta.read()
                listas += 1
            except OSError as exc:  # URLError, HTTPError y los timeouts son OSError
                fallas += 1
                logger.warning("No se pudo preparar %s de la foto %s (%s %s).", formato, ruta, type(exc).__name__, getattr(exc, "code", ""))
    return {"fotos": len(rutas), "versiones": listas, "fallas": fallas, "segundos": round(time.monotonic() - inicio, 1)}
