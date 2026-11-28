from django.conf import settings

from .base import PaymentProvider
from .culqi import CulqiProvider
from .manual import ManualYapePlinProvider

_REGISTRY = {ManualYapePlinProvider.name: ManualYapePlinProvider, CulqiProvider.name: CulqiProvider}


def get_provider(name=None) -> PaymentProvider:
    """Devuelve el adaptador activo según el feature flag PAYMENTS_PROVIDER."""
    name = name or settings.PAYMENTS_PROVIDER
    try:
        return _REGISTRY[name]()
    except KeyError:
        raise NotImplementedError(f"Pasarela «{name}» no disponible todavía")


def card_payments_enabled() -> bool:
    """La tienda ofrece tarjeta (Culqi) solo con el interruptor CULQI_ENABLED encendido, PAYMENTS_PROVIDER=culqi
    y ambas llaves. Culqi está en pausa desde el 27 nov 2026 (ver docs/pagos-culqi.md)."""
    return bool(
        settings.CULQI_ENABLED and settings.PAYMENTS_PROVIDER == "culqi" and settings.CULQI_PUBLIC_KEY and settings.CULQI_SECRET_KEY
    )
