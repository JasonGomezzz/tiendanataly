from decimal import Decimal

from django.core.validators import MinValueValidator, RegexValidator
from django.db import models

ALCANCE_RE = r"^(\d{2}|\d{4}|\d{6})?$"
validate_alcance = RegexValidator(ALCANCE_RE, "El alcance es un ubigeo de 2, 4 o 6 dígitos (o vacío para todo el Perú).")
validate_ubigeo = RegexValidator(r"^\d{6}$", "El ubigeo tiene 6 dígitos.")
NO_NEGATIVO = [MinValueValidator(Decimal("0"))]


class Ubigeo(models.Model):
    """Distrito del Perú con su código INEI: 2 dígitos de departamento + 2 de provincia + 2 de distrito.

    Se carga con `python manage.py load_ubigeo` desde seed/ubigeo.csv (fuente en docs/direcciones-y-envio.md).
    """

    codigo = models.CharField(max_length=6, primary_key=True, validators=[validate_ubigeo])
    departamento = models.CharField(max_length=40)
    provincia = models.CharField(max_length=60)
    distrito = models.CharField(max_length=80)

    class Meta:
        ordering = ["codigo"]
        verbose_name = "ubigeo"
        verbose_name_plural = "ubigeos"

    def __str__(self):
        return f"{self.distrito}, {self.provincia}, {self.departamento} ({self.codigo})"


class ShippingRate(models.Model):
    """Tarifa de envío por destino (ubigeo), método y courier.

    El alcance es un prefijo de ubigeo: 2 dígitos = departamento, 4 = provincia, 6 = distrito, vacío = todo el Perú.
    Para un destino gana la tarifa más específica (ver apps/shipping/quote.py). El recojo no depende del destino.

    Antes se llamaba ShippingZone (una tarifa plana por método); los pedidos antiguos la siguen
    referenciando en `Order.zona_envio`.
    """

    class Metodo(models.TextChoices):
        DELIVERY_LIMA = "delivery_lima", "Delivery en Lima"
        RECOJO = "recojo", "Recojo en punto"
        COURIER_PROVINCIA = "courier_provincia", "Courier a provincias"

    nombre = models.CharField(max_length=100, help_text="Lo que ve la clienta. Ej: Delivery en Lima, Shalom (recojo en agencia).")
    metodo = models.CharField(max_length=20, choices=Metodo.choices)
    alcance = models.CharField(
        "alcance (ubigeo)", max_length=6, blank=True, default="", db_index=True, validators=[validate_alcance],
        help_text="Prefijo de ubigeo: 2 dígitos = departamento, 4 = provincia, 6 = distrito. Vacío = todo el Perú. Gana el más específico.",
    )
    courier = models.CharField(max_length=80, blank=True)
    costo = models.DecimalField("costo base (S/)", max_digits=8, decimal_places=2, default=Decimal("0"), validators=NO_NEGATIVO)
    peso_base_kg = models.DecimalField(
        "el costo base incluye hasta (kg)", max_digits=6, decimal_places=2, default=Decimal("1"), validators=NO_NEGATIVO,
    )
    costo_kg_adicional = models.DecimalField(
        "costo por kg adicional (S/)", max_digits=8, decimal_places=2, default=Decimal("0"), validators=NO_NEGATIVO,
        help_text="Se cobra por cada kg adicional o fracción sobre el peso incluido.",
    )
    plazo_dias = models.PositiveSmallIntegerField("plazo (días hábiles)", null=True, blank=True)
    envio_gratis_desde = models.DecimalField(
        "envío gratis desde (S/)", max_digits=9, decimal_places=2, null=True, blank=True, validators=NO_NEGATIVO,
        help_text="Opcional. Si la compra (ya con ofertas) llega a este monto, el envío es gratis.",
    )
    cobertura = models.TextField("notas de cobertura", blank=True, help_text="Solo informativo; lo que cuenta para cotizar es el alcance.")
    instrucciones = models.TextField(blank=True, help_text="Ej: dirección del punto de recojo.")
    pago_en_destino = models.BooleanField(
        "pago en destino", default=False,
        help_text="La clienta paga el envío al recoger en la agencia (por ejemplo, Shalom). La tienda no lo cobra.",
    )
    activa = models.BooleanField(default=True)
    orden = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["orden", "metodo", "alcance", "courier", "nombre"]
        verbose_name = "tarifa de envío"
        verbose_name_plural = "tarifas de envío"

    def __str__(self):
        return f"{self.nombre} · {self.alcance or 'todo el Perú'} (S/ {self.costo})"


# Compatibilidad: el modelo se llamaba ShippingZone hasta la fase de envíos por ubigeo.
ShippingZone = ShippingRate
