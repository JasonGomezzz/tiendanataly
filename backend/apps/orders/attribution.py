"""Origen del pedido (UTM y página de llegada) e id opaco para la analítica.

Funciones puras: no tocan la base. El navegador manda el origen al crear el pedido; aquí se limpia
y se recorta para que un enlace raro nunca impida comprar ni guarde datos que no corresponden.
"""
import re
import unicodedata

from django.utils.crypto import salted_hmac

UTM_FIELDS = ("utm_source", "utm_medium", "utm_campaign")
ORIGIN_FIELDS = (*UTM_FIELDS, "pagina_llegada")
UTM_MAX = 100
PATH_MAX = 200

# Rutas que llevan un secreto en la propia ruta: se guardan sin él.
_SECRET_PATHS = [(re.compile(r"^/pedido/[^/]+"), "/pedido/[token]")]
_PATH_OK = re.compile(r"^/[A-Za-z0-9/_\-.~%\[\]]*$")
_SPACES = re.compile(r"\s+")


def _clean_text(value, limit):
    if not isinstance(value, str):
        return ""
    # Sin caracteres de control, espacios compactados y en minúsculas para agrupar «Instagram» con «instagram».
    text = "".join(ch for ch in value if unicodedata.category(ch)[0] != "C")
    return _SPACES.sub(" ", text).strip().lower()[:limit].strip()


def clean_path(value):
    """Solo la ruta (sin ?consulta ni #fragmento), sin tokens y con caracteres seguros. Si no cumple, vacío."""
    if not isinstance(value, str):
        return ""
    path = value.split("#", 1)[0].split("?", 1)[0].strip()
    if not path.startswith("/") or path.startswith("//"):
        return ""
    for pattern, replacement in _SECRET_PATHS:
        path = pattern.sub(replacement, path)
    if not _PATH_OK.match(path):
        return ""
    return path[:PATH_MAX]


def clean_origin(raw):
    """Devuelve siempre los 4 campos del origen, limpios. Cualquier otra clave se descarta."""
    data = raw if isinstance(raw, dict) else {}
    origin = {f: _clean_text(data.get(f), UTM_MAX) for f in UTM_FIELDS}
    origin["pagina_llegada"] = clean_path(data.get("pagina_llegada"))
    return origin


def analytics_id(order):
    """Id del pedido para Google Analytics (transaction_id).

    No es el token público (con el token se ve el pedido) ni el número correlativo: es un HMAC del token
    con la SECRET_KEY, así que no se puede revertir ni calcular desde fuera, y es estable para deduplicar.
    """
    return salted_hmac("orders.analytics_id", str(order.public_token)).hexdigest()[:20]
