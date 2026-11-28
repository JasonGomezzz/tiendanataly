"""Reporte de la página «Ventas» del panel: de dónde compran, qué se vende y por qué canal.

Reglas (ver docs/analitica.md):
- El rango de fechas filtra por el día en que se CREÓ el pedido, en hora de Lima, con ambos extremos incluidos.
- «Venta» = pedido en PAGADO o un estado posterior (comprado, en camino, en Lima, entregado). Un pedido
  cancelado después de pagar no cuenta como venta.
- «Ingresos» = total del pedido (productos − ofertas + envío). En un encargo cuenta el total, no solo el adelanto.
- Ingresos por producto = precio de lista × unidades; las ofertas «N por S/ X» se descuentan a nivel de pedido.
- Departamento y distrito salen de la dirección de entrega guardada en el pedido (texto); se agrupan sin
  distinguir mayúsculas, espacios ni tildes. Los pedidos de recojo no tienen dirección.

Todo se agrega en la base con GROUP BY (un número fijo de consultas, sin importar cuántos pedidos haya)
y los montos son Decimal.
"""
import unicodedata
from datetime import datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Count, DecimalField, F, Q, Sum
from django.db.models.fields.json import KeyTextTransform
from django.db.models.functions import Lower, Trim
from django.utils import timezone

from .models import Order, OrderItem

E = Order.Estado
SOLD_STATES = (E.PAGADO, E.COMPRADO, E.EN_CAMINO, E.EN_LIMA, E.ENTREGADO)
CENT = Decimal("0.01")
ZERO = Decimal("0")
TOP_DISTRICTS = 15
TOP_PRODUCTS = 10
TOP_CAMPAIGNS = 15

_MINOR_WORDS = {"de", "del", "la", "las", "los", "el", "y", "e"}


def day_bounds(desde, hasta):
    """[inicio del día «desde», inicio del día siguiente a «hasta») en la zona horaria de la tienda."""
    tz = timezone.get_current_timezone()
    start = timezone.make_aware(datetime.combine(desde, time.min), tz)
    end = timezone.make_aware(datetime.combine(hasta + timedelta(days=1), time.min), tz)
    return start, end


def _fold(text):
    """Clave para agrupar: sin tildes (Áncash = Ancash). El texto ya viene en minúsculas y sin espacios extra."""
    return "".join(ch for ch in unicodedata.normalize("NFKD", text or "") if not unicodedata.combining(ch))


def _title(text):
    """«san juan de lurigancho» → «San Juan de Lurigancho»."""
    words = (text or "").split()
    return " ".join(w if i and w in _MINOR_WORDS else w[:1].upper() + w[1:] for i, w in enumerate(words))


def _best_spelling(current, candidate):
    """Entre «ancash» y «áncash» se muestra la que lleva tildes."""
    if current is None:
        return candidate
    accents = lambda s: sum(1 for ch in s if not ch.isascii())  # noqa: E731
    return candidate if accents(candidate) > accents(current) else current


def _pct(part, whole):
    if not whole:
        return None
    return (Decimal(part) * 100 / Decimal(whole)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


def _money(value):
    return (value or ZERO).quantize(CENT, rounding=ROUND_HALF_UP)


def _address_part(key):
    return Lower(Trim(KeyTextTransform(key, "direccion_entrega")))


def _geography(sold):
    rows = (
        sold.order_by()
        .annotate(dep=_address_part("departamento"), prov=_address_part("provincia"), dist=_address_part("distrito"))
        .values("dep", "prov", "dist")
        .annotate(pedidos=Count("id"), ingresos=Sum("total_pen"))
    )
    departments, districts = {}, {}
    for r in rows:
        dep, prov, dist = (r["dep"] or "").strip(), (r["prov"] or "").strip(), (r["dist"] or "").strip()
        d = departments.setdefault(_fold(dep), {"nombre": None, "pedidos": 0, "ingresos": ZERO})
        d["nombre"] = _best_spelling(d["nombre"], dep)
        d["pedidos"] += r["pedidos"]
        d["ingresos"] += r["ingresos"] or ZERO
        if not dist:
            continue
        key = (_fold(dep), _fold(prov), _fold(dist))
        x = districts.setdefault(key, {"distrito": None, "provincia": None, "departamento": None, "pedidos": 0, "ingresos": ZERO})
        x["distrito"] = _best_spelling(x["distrito"], dist)
        x["provincia"] = _best_spelling(x["provincia"], prov)
        x["departamento"] = _best_spelling(x["departamento"], dep)
        x["pedidos"] += r["pedidos"]
        x["ingresos"] += r["ingresos"] or ZERO

    by_value = lambda row: (-row["ingresos"], -row["pedidos"])  # noqa: E731
    dep_list = sorted(
        ({"nombre": _title(v["nombre"]), "sin_direccion": not v["nombre"], "pedidos": v["pedidos"], "ingresos": _money(v["ingresos"])} for v in departments.values()),
        key=lambda row: (row["sin_direccion"], *by_value(row)),
    )
    dist_list = sorted(
        ({"distrito": _title(v["distrito"]), "provincia": _title(v["provincia"]), "departamento": _title(v["departamento"]),
          "pedidos": v["pedidos"], "ingresos": _money(v["ingresos"])} for v in districts.values()),
        key=by_value,
    )
    return dep_list, dist_list[:TOP_DISTRICTS]


def _products(start, end):
    line_total = DecimalField(max_digits=12, decimal_places=2)
    rows = (
        OrderItem.objects.filter(pedido__creado_en__gte=start, pedido__creado_en__lt=end, pedido__estado__in=SOLD_STATES)
        .values("variante__producto_id", "variante__producto__nombre", "variante__producto__slug")
        .annotate(unidades=Sum("cantidad"), ingresos=Sum(F("precio_unitario") * F("cantidad"), output_field=line_total), pedidos=Count("pedido", distinct=True))
        .order_by("-unidades", "-ingresos", "variante__producto__nombre")
    )
    products = [
        {"id": r["variante__producto_id"], "nombre": r["variante__producto__nombre"], "slug": r["variante__producto__slug"],
         "unidades": r["unidades"], "pedidos": r["pedidos"], "ingresos": _money(r["ingresos"])}
        for r in rows
    ]
    return products


def _channels(orders):
    paid = Q(estado__in=SOLD_STATES)
    metrics = {"creados": Count("id"), "pagados": Count("id", filter=paid), "ingresos": Sum("total_pen", filter=paid)}

    def shape(row, **labels):
        return {**labels, "creados": row["creados"], "pagados": row["pagados"], "conversion_pct": _pct(row["pagados"], row["creados"]), "ingresos": _money(row["ingresos"])}

    channels = [
        shape(r, fuente=r["utm_source"], medio=r["utm_medium"])
        for r in orders.order_by().values("utm_source", "utm_medium").annotate(**metrics).order_by("-pagados", "-ingresos", "-creados", "utm_source")
    ]
    campaigns = [
        shape(r, campana=r["utm_campaign"])
        for r in orders.exclude(utm_campaign="").order_by().values("utm_campaign").annotate(**metrics).order_by("-pagados", "-ingresos", "-creados", "utm_campaign")[:TOP_CAMPAIGNS]
    ]
    return channels, campaigns


def sales_report(desde, hasta):
    """Arma el reporte entre dos fechas (date) incluidas. Devuelve Decimal en los montos."""
    start, end = day_bounds(desde, hasta)
    orders = Order.objects.filter(creado_en__gte=start, creado_en__lt=end)
    sold = orders.filter(estado__in=SOLD_STATES)

    por_estado = dict(orders.order_by().values_list("estado").annotate(n=Count("id")))
    totals = sold.order_by().aggregate(pedidos=Count("id"), ingresos=Sum("total_pen"))
    creados, pagados, ingresos = sum(por_estado.values()), totals["pedidos"], _money(totals["ingresos"])
    departamentos, distritos = _geography(sold)
    productos = _products(start, end)
    canales, campanas = _channels(orders)

    return {
        "desde": desde,
        "hasta": hasta,
        "resumen": {
            "pedidos_creados": creados,
            "pedidos_pagados": pagados,
            "conversion_pct": _pct(pagados, creados),
            "ingresos": ingresos,
            "ticket_promedio": (ingresos / pagados).quantize(CENT, rounding=ROUND_HALF_UP) if pagados else ZERO.quantize(CENT),
            "unidades": sum(p["unidades"] for p in productos),
            "por_estado": {estado: por_estado.get(estado, 0) for estado in E.values},
        },
        "departamentos": departamentos,
        "distritos": distritos,
        "productos": productos[:TOP_PRODUCTS],
        "canales": canales,
        "campanas": campanas,
    }
