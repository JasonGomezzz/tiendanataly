"""Une la cotización pura (quote.py) con la base: tarifas activas, medidas de las variantes y el checkout."""
from dataclasses import dataclass

from apps.core.models import StoreSettings

from . import quote as q
from . import ubigeo as ubigeos
from .models import ShippingRate


class ShippingError(Exception):
    def __init__(self, message, code="envio"):
        super().__init__(message)
        self.code = code


def active_rates():
    return [
        q.Rate(
            id=r.pk, nombre=r.nombre, metodo=r.metodo, alcance=r.alcance, courier=r.courier, costo=r.costo,
            peso_base_kg=r.peso_base_kg, costo_kg_adicional=r.costo_kg_adicional, plazo_dias=r.plazo_dias,
            envio_gratis_desde=r.envio_gratis_desde, instrucciones=r.instrucciones, orden=r.orden, pago_en_destino=r.pago_en_destino,
        )
        for r in ShippingRate.objects.filter(activa=True)
    ]


def parcels(lines):
    """`lines` = [(variante, cantidad), …] → paquetes para calcular el peso facturable."""
    return [q.Parcel(cantidad=qty, peso_g=v.peso_g, largo_cm=v.largo_cm, ancho_cm=v.ancho_cm, alto_cm=v.alto_cm) for v, qty in lines]


def quote_for(ubigeo, lines, merchandise_total, *, include_delivery=True):
    cfg = StoreSettings.load()
    return q.quote(
        active_rates(), ubigeo, parcels(lines), merchandise_total,
        divisor=cfg.divisor_volumetrico, default_g=cfg.peso_default_g, include_delivery=include_delivery,
    )


def option_payload(option):
    return {
        "tarifa_id": option.tarifa_id, "metodo": option.metodo, "nombre": option.nombre, "courier": option.courier,
        "costo": str(option.costo), "gratis": option.gratis,
        "gratis_desde": str(option.gratis_desde) if option.gratis_desde is not None else None,
        "plazo_dias": option.plazo_dias, "instrucciones": option.instrucciones, "pago_en_destino": option.pago_en_destino,
    }


@dataclass
class CheckoutShipping:
    rate: ShippingRate
    costo: object
    ubigeo: str
    direccion: dict
    detalle: dict


def checkout_shipping(metodo, tarifa_id, direccion, lines, merchandise_total):
    """Valida la entrega elegida y calcula el costo en el servidor (nunca se usa un costo enviado por el navegador).

    - Recojo: la tarifa de recojo activa elegida.
    - Envío: el ubigeo del distrito (enviado o deducido de los nombres) y una opción que la cotización ofrezca
      para ese destino. Con la tabla de ubigeos vacía solo valen las tarifas para todo el Perú.
    """
    direccion = dict(direccion or {})
    code = ""
    if metodo == ShippingRate.Metodo.RECOJO:
        direccion = {}
    else:
        code = (direccion.get("ubigeo") or "").strip()
        if ubigeos.loaded():
            code = code or ubigeos.resolve(direccion.get("departamento", ""), direccion.get("provincia", ""), direccion.get("distrito", "")) or ""
            place = ubigeos.get(code)
            if place is None:
                raise ShippingError("Elige tu departamento, provincia y distrito de la lista.", code="ubigeo")
            direccion.update(departamento=place["departamento"], provincia=place["provincia"], distrito=place["distrito"])
        direccion["ubigeo"] = code

    result = quote_for(code, lines, merchandise_total, include_delivery=metodo != ShippingRate.Metodo.RECOJO)
    option = next((o for o in result.opciones if o.tarifa_id == tarifa_id and o.metodo == metodo), None)
    if option is None:
        if metodo == ShippingRate.Metodo.RECOJO:
            raise ShippingError("La opción de recojo elegida ya no está disponible.", code="envio_no_disponible")
        raise ShippingError("La opción de envío elegida no está disponible para tu distrito. Vuelve a elegirla.", code="envio_no_disponible")
    rate = ShippingRate.objects.get(pk=option.tarifa_id)
    detalle = {
        "tarifa": option.nombre, "metodo": option.metodo, "courier": option.courier, "alcance": option.alcance,
        "plazo_dias": option.plazo_dias, "peso_kg": str(result.peso_kg), "peso_estimado": result.peso_estimado,
        "gratis": option.gratis, "pago_en_destino": option.pago_en_destino,
    }
    return CheckoutShipping(rate=rate, costo=option.costo, ubigeo=code, direccion=direccion, detalle=detalle)
