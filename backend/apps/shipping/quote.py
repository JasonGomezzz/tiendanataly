"""Cotización de envíos por ubigeo. Funciones puras con Decimal: no tocan la base ni la red.

Reglas (las mismas que se explican a la administradora en docs/direcciones-y-envio.md):

1. Una tarifa aplica a un destino si su alcance es prefijo del ubigeo del distrito: «15» (departamento de Lima),
   «1501» (provincia de Lima), «150122» (Miraflores). Alcance vacío = todo el Perú.
2. Por cada método y courier gana la tarifa más específica (distrito > provincia > departamento > todo el Perú).
   Empate (dos activas con el mismo alcance) → la de menor `orden` y luego la más antigua.
3. Entre métodos distintos también gana el más específico: si hay delivery para la provincia de Lima y courier
   para todo el Perú, a Miraflores solo se le ofrece el delivery. Para ofrecer ambos, se crean con el mismo alcance.
4. El recojo no depende del destino: se ofrece siempre (si hay una tarifa de recojo activa).
5. Peso facturable por unidad = máx(peso real, largo × ancho × alto / divisor). Sin peso se usa el peso por defecto
   y la cotización lo indica (`peso_estimado`). Se suma por unidad: es una cota alta si van varias en una caja.
6. Costo = costo base (incluye hasta `peso_base_kg`) + cada kg adicional o fracción × costo por kg adicional.
   Si la compra (con ofertas ya descontadas) llega a «envío gratis desde», el envío cuesta S/ 0.
7. Con «pago en destino» la tienda no cobra el envío: la clienta lo paga al recoger en la agencia (no es gratis).
"""
from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")
GRAM = Decimal("0.001")
RECOJO = "recojo"


@dataclass(frozen=True)
class Rate:
    id: int
    nombre: str
    metodo: str
    alcance: str = ""
    courier: str = ""
    costo: Decimal = Decimal("0")
    peso_base_kg: Decimal = Decimal("1")
    costo_kg_adicional: Decimal = Decimal("0")
    plazo_dias: int | None = None
    envio_gratis_desde: Decimal | None = None
    instrucciones: str = ""
    orden: int = 0
    pago_en_destino: bool = False


@dataclass(frozen=True)
class Parcel:
    """Una línea del carrito: medidas de la variante y cantidad."""

    cantidad: int
    peso_g: int | None = None
    largo_cm: Decimal | None = None
    ancho_cm: Decimal | None = None
    alto_cm: Decimal | None = None


@dataclass(frozen=True)
class Option:
    tarifa_id: int
    metodo: str
    nombre: str
    courier: str
    alcance: str
    costo: Decimal
    gratis: bool
    gratis_desde: Decimal | None
    plazo_dias: int | None
    instrucciones: str
    pago_en_destino: bool = False


@dataclass(frozen=True)
class Quote:
    opciones: tuple[Option, ...]
    peso_kg: Decimal
    peso_estimado: bool

    @property
    def envios(self):
        return tuple(o for o in self.opciones if o.metodo != RECOJO)

    @property
    def recojos(self):
        return tuple(o for o in self.opciones if o.metodo == RECOJO)


def billable_weight_kg(parcels, *, divisor, default_g):
    """Peso facturable total en kg (3 decimales) y si se usó el peso por defecto en alguna línea."""
    if divisor <= 0:
        raise ValueError("El divisor volumétrico debe ser mayor que cero.")
    total, estimated = Decimal("0"), False
    for p in parcels:
        if p.cantidad <= 0:
            continue
        grams = p.peso_g or 0
        if grams <= 0:
            grams, estimated = default_g, True
        real = Decimal(grams) / Decimal(1000)
        dims = (p.largo_cm, p.ancho_cm, p.alto_cm)
        volumetric = (Decimal(dims[0]) * Decimal(dims[1]) * Decimal(dims[2]) / Decimal(divisor)) if all(d and d > 0 for d in dims) else Decimal("0")
        total += max(real, volumetric) * p.cantidad
    return total.quantize(GRAM, rounding=ROUND_HALF_UP), estimated


def rate_cost(rate, peso_kg, merchandise_total):
    """Costo del envío con esta tarifa. Devuelve (costo, gratis_por_monto)."""
    if rate.pago_en_destino:
        return Decimal("0.00"), False
    if rate.envio_gratis_desde is not None and merchandise_total >= rate.envio_gratis_desde:
        return Decimal("0.00"), True
    extra = max(peso_kg - rate.peso_base_kg, Decimal("0"))
    extra_kg = extra.to_integral_value(rounding=ROUND_CEILING)
    return (rate.costo + extra_kg * rate.costo_kg_adicional).quantize(CENT, rounding=ROUND_HALF_UP), False


def _applies(rate, ubigeo):
    return ubigeo.startswith(rate.alcance)


def select_rates(rates, ubigeo):
    """Tarifas de envío (sin recojo) que aplican a un ubigeo según las reglas 1 a 3.

    `ubigeo` vacío = destino desconocido: solo aplican las tarifas para todo el Perú.
    """
    best = {}
    for rate in rates:
        if rate.metodo == RECOJO or not _applies(rate, ubigeo):
            continue
        key = (rate.metodo, rate.courier.strip().lower())
        current = best.get(key)
        if current is None or (len(rate.alcance), -rate.orden, -rate.id) > (len(current.alcance), -current.orden, -current.id):
            best[key] = rate
    top = {}
    for rate in best.values():
        top[rate.metodo] = max(top.get(rate.metodo, 0), len(rate.alcance))
    return [
        r for r in best.values()
        if all(len(r.alcance) >= level for metodo, level in top.items() if metodo != r.metodo)
    ]


def _option(rate, peso_kg, merchandise_total):
    costo, _ = rate_cost(rate, peso_kg, merchandise_total)
    return Option(
        tarifa_id=rate.id, metodo=rate.metodo, nombre=rate.nombre, courier=rate.courier, alcance=rate.alcance,
        costo=costo, gratis=costo == 0 and not rate.pago_en_destino, gratis_desde=rate.envio_gratis_desde, plazo_dias=rate.plazo_dias,
        instrucciones=rate.instrucciones, pago_en_destino=rate.pago_en_destino,
    )


def quote(rates, ubigeo, parcels, merchandise_total, *, divisor=5000, default_g=500, include_delivery=True):
    """Opciones de entrega para un destino: envíos (más baratos primero) y luego los recojos.

    Con `include_delivery=False` solo se devuelven los recojos (aún no se sabe el distrito).
    """
    rates = list(rates)
    peso_kg, estimated = billable_weight_kg(parcels, divisor=divisor, default_g=default_g)
    delivery = [_option(r, peso_kg, merchandise_total) for r in select_rates(rates, ubigeo or "")] if include_delivery else []
    delivery.sort(key=lambda o: (o.costo, o.plazo_dias if o.plazo_dias is not None else 999, o.nombre.lower(), o.tarifa_id))
    pickup = [_option(r, peso_kg, merchandise_total) for r in sorted((r for r in rates if r.metodo == RECOJO), key=lambda r: (r.orden, r.id))]
    return Quote(opciones=tuple(delivery + pickup), peso_kg=peso_kg, peso_estimado=estimated)
