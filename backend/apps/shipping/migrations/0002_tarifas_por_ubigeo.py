"""ShippingZone pasa a ser ShippingRate (tarifa por ubigeo) sin perder filas: se renombra la tabla, así que los
pedidos antiguos siguen apuntando a la misma fila por `Order.zona_envio`. También crea la tabla de ubigeos."""
from decimal import Decimal

import django.core.validators
from django.db import migrations, models

import apps.shipping.models


class Migration(migrations.Migration):

    dependencies = [
        ("shipping", "0001_initial"),
        ("orders", "0002_order_descuento_pen"),
    ]

    operations = [
        migrations.RenameModel(old_name="ShippingZone", new_name="ShippingRate"),
        migrations.AlterModelOptions(
            name="shippingrate",
            options={"ordering": ["orden", "metodo", "alcance", "courier", "nombre"], "verbose_name": "tarifa de envío", "verbose_name_plural": "tarifas de envío"},
        ),
        migrations.AddField(
            model_name="shippingrate",
            name="alcance",
            field=models.CharField(
                blank=True, db_index=True, default="", max_length=6, validators=[apps.shipping.models.validate_alcance], verbose_name="alcance (ubigeo)",
                help_text="Prefijo de ubigeo: 2 dígitos = departamento, 4 = provincia, 6 = distrito. Vacío = todo el Perú. Gana el más específico.",
            ),
        ),
        migrations.AddField(
            model_name="shippingrate",
            name="peso_base_kg",
            field=models.DecimalField(decimal_places=2, default=Decimal("1"), max_digits=6, validators=[django.core.validators.MinValueValidator(Decimal("0"))], verbose_name="el costo base incluye hasta (kg)"),
        ),
        migrations.AddField(
            model_name="shippingrate",
            name="costo_kg_adicional",
            field=models.DecimalField(
                decimal_places=2, default=Decimal("0"), max_digits=8, validators=[django.core.validators.MinValueValidator(Decimal("0"))],
                verbose_name="costo por kg adicional (S/)", help_text="Se cobra por cada kg adicional o fracción sobre el peso incluido.",
            ),
        ),
        migrations.AddField(
            model_name="shippingrate",
            name="plazo_dias",
            field=models.PositiveSmallIntegerField(blank=True, null=True, verbose_name="plazo (días hábiles)"),
        ),
        migrations.AddField(
            model_name="shippingrate",
            name="envio_gratis_desde",
            field=models.DecimalField(
                blank=True, decimal_places=2, max_digits=9, null=True, validators=[django.core.validators.MinValueValidator(Decimal("0"))],
                verbose_name="envío gratis desde (S/)", help_text="Opcional. Si la compra (ya con ofertas) llega a este monto, el envío es gratis.",
            ),
        ),
        migrations.AlterField(
            model_name="shippingrate",
            name="nombre",
            field=models.CharField(max_length=100, help_text="Lo que ve la clienta. Ej: Delivery en Lima, Shalom (recojo en agencia)."),
        ),
        migrations.AlterField(
            model_name="shippingrate",
            name="costo",
            field=models.DecimalField(decimal_places=2, default=Decimal("0"), max_digits=8, validators=[django.core.validators.MinValueValidator(Decimal("0"))], verbose_name="costo base (S/)"),
        ),
        migrations.AlterField(
            model_name="shippingrate",
            name="cobertura",
            field=models.TextField(blank=True, help_text="Solo informativo; lo que cuenta para cotizar es el alcance.", verbose_name="notas de cobertura"),
        ),
        migrations.CreateModel(
            name="Ubigeo",
            fields=[
                ("codigo", models.CharField(max_length=6, primary_key=True, serialize=False, validators=[apps.shipping.models.validate_ubigeo])),
                ("departamento", models.CharField(max_length=40)),
                ("provincia", models.CharField(max_length=60)),
                ("distrito", models.CharField(max_length=80)),
            ],
            options={"verbose_name": "ubigeo", "verbose_name_plural": "ubigeos", "ordering": ["codigo"]},
        ),
    ]
