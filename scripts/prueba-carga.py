#!/usr/bin/env python3
"""Prueba de carga de la tienda: varias clientas virtuales navegan a la vez y se mide cuánto tarda cada pedido.

Solo pide páginas públicas con GET (inicio, tienda, fichas, la foto principal y la API del catálogo): no crea
pedidos, cuentas ni carritos. Úsalo contra el ensayo, o contra producción en un horario tranquilo; nunca contra
una tienda ajena. Solo usa la biblioteca estándar de Python 3.

Uso (desde la carpeta del repo):
  python3 scripts/prueba-carga.py https://tu-dominio.com --clientas 10 --segundos 60
  PRUEBA_AUTH=usuario:clave python3 scripts/prueba-carga.py https://ensayo...   # sitio con contraseña (ensayo)

Cada clienta repite: inicio → tienda → una ficha al azar → su foto principal (como la pide un celular) → la API de
esa ficha, con la conexión abierta como un navegador. Al final muestra pedidos por segundo y tiempos p50/p95/p99
por tipo de página. Los 429 son el límite anti-abuso de la tienda: desde una sola IP aparecen antes que con
clientas reales, cada una con su IP.
"""
import argparse
import base64
import http.client
import json
import os
import random
import statistics
import sys
import threading
import time
from collections import Counter, defaultdict
from urllib.parse import quote, urlsplit

ANCHO_FOTO = 828  # lo que pide un celular de 2x para la galería (images.deviceSizes en frontend/next.config.ts)


class Clienta:
    """Una conexión abierta (keep-alive), como la de un navegador."""

    def __init__(self, base, cabeceras):
        self.partes = urlsplit(base)
        self.cabeceras = cabeceras
        self.conexion = None

    def _abrir(self):
        clase = http.client.HTTPSConnection if self.partes.scheme == "https" else http.client.HTTPConnection
        self.conexion = clase(self.partes.netloc, timeout=30)

    def get(self, ruta, extra=None):
        """Devuelve (código HTTP o 0 si no hubo respuesta, segundos, cuerpo)."""
        inicio = time.perf_counter()
        for intento in range(2):  # si el servidor cerró la conexión ociosa, se reabre una vez
            if self.conexion is None:
                self._abrir()
            try:
                self.conexion.request("GET", ruta, headers={**self.cabeceras, **(extra or {})})
                respuesta = self.conexion.getresponse()
                cuerpo = respuesta.read()
                return respuesta.status, time.perf_counter() - inicio, cuerpo
            except (OSError, http.client.HTTPException):
                self.conexion.close()
                self.conexion = None
                if intento == 1:
                    return 0, time.perf_counter() - inicio, b""
        return 0, time.perf_counter() - inicio, b""


def productos(base, cabeceras):
    """Slug y foto principal de los productos de la tienda (hasta 5 páginas de la API)."""
    clienta = Clienta(base, cabeceras)
    ruta, lista = "/api/v1/products/", []
    for _ in range(5):
        codigo, _, cuerpo = clienta.get(ruta, {"Accept": "application/json"})
        if codigo != 200:
            sys.exit(f"La API del catálogo respondió {codigo} en {ruta}. ¿Falta PRUEBA_AUTH o la URL está mal?")
        datos = json.loads(cuerpo)
        lista += [(p["slug"], p.get("imagen_principal")) for p in datos.get("results", datos)]
        siguiente = datos.get("next") if isinstance(datos, dict) else None
        if not siguiente:
            break
        partes = urlsplit(siguiente)
        ruta = f"{partes.path}?{partes.query}"
    if not lista:
        sys.exit("La tienda no tiene productos publicados: no hay qué probar.")
    return lista


def percentil(valores, p):
    if len(valores) == 1:
        return valores[0]
    return statistics.quantiles(valores, n=100, method="inclusive")[p - 1]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("url", help="Dirección de la tienda, p. ej. https://tu-dominio.com")
    parser.add_argument("--clientas", type=int, default=10, help="Clientas navegando a la vez (por defecto 10)")
    parser.add_argument("--segundos", type=int, default=60, help="Duración de la prueba (por defecto 60)")
    args = parser.parse_args()
    if not 1 <= args.clientas <= 200 or not 5 <= args.segundos <= 1800:
        sys.exit("Usa entre 1 y 200 clientas y entre 5 y 1800 segundos.")

    base = args.url.rstrip("/")
    cabeceras = {"User-Agent": "prueba-carga-tienda/1.0"}
    if os.environ.get("PRUEBA_AUTH"):
        cabeceras["Authorization"] = "Basic " + base64.b64encode(os.environ["PRUEBA_AUTH"].encode()).decode()

    catalogo = productos(base, cabeceras)
    tiempos, codigos = defaultdict(list), defaultdict(Counter)
    candado = threading.Lock()
    fin = time.monotonic() + args.segundos

    def navegar():
        clienta = Clienta(base, cabeceras)
        while time.monotonic() < fin:
            slug, foto = random.choice(catalogo)
            pasos = [("inicio", "/", None), ("tienda", "/tienda", None), ("ficha", f"/producto/{slug}", None)]
            if foto:
                pasos.append(("foto", f"/_next/image?url={quote(foto, safe='')}&w={ANCHO_FOTO}&q=75", {"Accept": "image/avif,image/webp,*/*"}))
            pasos.append(("api", f"/api/v1/products/{slug}/", {"Accept": "application/json"}))
            for tipo, ruta, extra in pasos:
                if time.monotonic() >= fin:
                    return
                codigo, segundos, _ = clienta.get(ruta, extra)
                with candado:
                    tiempos[tipo].append(segundos)
                    codigos[tipo][codigo] += 1

    print(f"{args.clientas} clientas durante {args.segundos} s contra {base} ({len(catalogo)} productos)…")
    hilos = [threading.Thread(target=navegar, daemon=True) for _ in range(args.clientas)]
    inicio = time.monotonic()
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    duracion = time.monotonic() - inicio

    total = sum(len(v) for v in tiempos.values())
    print(f"\n{total} pedidos en {duracion:.0f} s = {total / duracion:.1f} por segundo\n")
    print(f"{'tipo':<8}{'pedidos':>9}{'p50':>9}{'p95':>9}{'p99':>9}{'máx':>9}   códigos")
    for tipo in ("inicio", "tienda", "ficha", "foto", "api"):
        v = sorted(tiempos.get(tipo, []))
        if not v:
            continue
        cods = ", ".join(f"{c or 'sin respuesta'}: {n}" for c, n in sorted(codigos[tipo].items()))
        print(f"{tipo:<8}{len(v):>9}{percentil(v, 50):>8.2f}s{percentil(v, 95):>8.2f}s{percentil(v, 99):>8.2f}s{v[-1]:>8.2f}s   {cods}")
    malos = sum(n for c in codigos.values() for k, n in c.items() if k == 0 or k >= 500)
    if malos:
        print(f"\nOjo: {malos} pedidos sin respuesta o con error del servidor (5xx).")
        sys.exit(1)


if __name__ == "__main__":
    main()
