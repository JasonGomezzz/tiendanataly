"""Consultas de ubigeo con caché: listas para el selector en cascada, nombres por prefijo y búsqueda por nombre.

La tabla cambia muy poco (solo con `load_ubigeo`), así que lo calculado se guarda en la caché compartida y en la
memoria de cada proceso, bajo una versión que `load_ubigeo` renueva al cambiar algo.
"""
import re
import unicodedata
import uuid

from django.core.cache import cache

from .models import Ubigeo

VERSION_KEY = "ubigeo:version"
TTL = 60 * 60 * 24

# Nombres con que la gente (o Google) llama a algunos distritos, en forma normalizada.
ALIAS_DISTRITO = {
    "CERCADO DE LIMA": "LIMA",
    "LIMA CERCADO": "LIMA",
    "SURCO": "SANTIAGO DE SURCO",
    "MAGDALENA": "MAGDALENA DEL MAR",
}
PREFIJOS = ("PROVINCIA CONSTITUCIONAL DEL ", "PROVINCIA DE ", "DEPARTAMENTO DE ", "DISTRITO DE ", "REGION ", "GOBIERNO REGIONAL DE ")
SUFIJOS = (" PROVINCE", " REGION", " DEPARTMENT", " PROVINCIA", " DISTRICT")


def normalize(name):
    """«Provincia de Lima» → «LIMA», «Jesús María» → «JESUS MARIA». Sin tildes, mayúsculas, espacios simples."""
    text = unicodedata.normalize("NFKD", name or "")
    text = "".join(c for c in text if not unicodedata.combining(c)).upper()
    text = " ".join(re.sub(r"[^A-Z0-9 ]", " ", text).split())
    for prefix in PREFIJOS:
        if text.startswith(prefix):
            text = text[len(prefix):]
    for suffix in SUFIJOS:
        if text.endswith(suffix):
            text = text[: -len(suffix)]
    return text.strip()


def _version():
    version = cache.get(VERSION_KEY)
    if version is None:
        version = uuid.uuid4().hex
        cache.set(VERSION_KEY, version, None)
    return version


def bump_version():
    cache.set(VERSION_KEY, uuid.uuid4().hex, None)


_local = {}


def _cached(key, build):
    full = f"ubigeo:{_version()}:{key}"
    if full in _local:
        return _local[full]
    value = cache.get(full)
    if value is None:
        value = build()
        cache.set(full, value, TTL)
    if len(_local) > 64:
        _local.clear()
    _local[full] = value
    return value


def all_rows():
    """[(codigo, departamento, provincia, distrito), …] ordenado por código."""
    return _cached("todos", lambda: list(Ubigeo.objects.order_by("codigo").values_list("codigo", "departamento", "provincia", "distrito")))


def loaded():
    return bool(all_rows())


def _sorted(pairs):
    return [{"codigo": c, "nombre": n} for c, n in sorted(pairs, key=lambda x: normalize(x[1]))]


def departamentos():
    def build():
        seen = {}
        for code, dep, _, _ in all_rows():
            seen.setdefault(code[:2], dep)
        return _sorted(seen.items())
    return _cached("departamentos", build)


def provincias(dep):
    """Provincias de un departamento (código de 2 dígitos). Lista vacía si no existe."""
    if not re.fullmatch(r"\d{2}", dep or ""):
        return []

    def build():
        seen = {}
        for code, _, prov, _ in all_rows():
            if code.startswith(dep):
                seen.setdefault(code[:4], prov)
        return _sorted(seen.items())
    return _cached(f"provincias:{dep}", build)


def distritos(prov):
    """Distritos de una provincia (código de 4 dígitos). Lista vacía si no existe."""
    if not re.fullmatch(r"\d{4}", prov or ""):
        return []
    return _cached(f"distritos:{prov}", lambda: _sorted((code, dist) for code, _, _, dist in all_rows() if code.startswith(prov)))


def _by_code():
    return _cached("por_codigo", lambda: {row[0]: row for row in all_rows()})


def get(code):
    """Datos de un distrito o None."""
    row = _by_code().get(code or "")
    return {"codigo": row[0], "departamento": row[1], "provincia": row[2], "distrito": row[3]} if row else None


def prefix_names():
    """{prefijo: nombre legible} de todos los departamentos (2), provincias (4) y distritos (6)."""
    def build():
        names = {}
        for code, dep, prov, dist in all_rows():
            names.setdefault(code[:2], dep)
            names.setdefault(code[:4], f"{dep} › {prov}")
            names[code] = f"{dep} › {prov} › {dist}"
        return names
    return _cached("prefijos", build)


def prefix_name(prefix, names=None):
    """«Todo el Perú», «Lima», «Lima › Huaral», «Lima › Lima › Miraflores». None si el código no existe."""
    if not prefix:
        return "Todo el Perú"
    return (names if names is not None else prefix_names()).get(prefix)


def prefix_exists(prefix):
    return not prefix or prefix in prefix_names()


def resolve(departamento="", provincia="", distrito=""):
    """Ubigeo de un distrito a partir de sus nombres (como los devuelve Google o los escribe la clienta).

    Solo devuelve un código si la coincidencia es única; si hay dudas, None (la clienta elige de la lista).
    """
    dist = normalize(distrito)
    dist = ALIAS_DISTRITO.get(dist, dist)
    if not dist:
        return None
    dep, prov = normalize(departamento), normalize(provincia)
    index = _cached("normalizados", lambda: [(code, normalize(d), normalize(p), normalize(x)) for code, d, p, x in all_rows()])
    candidates = [(code, d, p) for code, d, p, x in index if x == dist]
    for test in (
        lambda d, p: d == dep and p == prov,
        lambda d, p: p == prov and bool(prov),
        lambda d, p: d == dep and bool(dep),
        lambda d, p: True,
    ):
        found = [code for code, d, p in candidates if test(d, p)]
        if len(found) == 1:
            return found[0]
        if len(found) > 1:
            return None
    return None
