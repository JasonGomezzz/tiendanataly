"""Migra las zonas de envío existentes a tarifas por ubigeo sin perder datos.

- Delivery en Lima → alcance «1501» (provincia de Lima = Lima Metropolitana, como decía su cobertura).
  El Callao (07) no se agrega solo: si se reparte allí, se crea su tarifa en el panel.
- Courier a provincias y recojo → alcance vacío (todo el Perú), igual que antes.
- Costos, courier, instrucciones, orden y estado se conservan; el peso adicional queda en S/ 0, así que el
  costo cobrado no cambia hasta que la administradora cargue el tarifario real.
- Los permisos *_shippingzone pasan a llamarse *_shippingrate (los grupos los conservan).
"""
from django.db import migrations

LIMA_METROPOLITANA = "1501"
ACCIONES = ("add", "change", "delete", "view")


def zonas_a_tarifas(apps, schema_editor):
    ShippingRate = apps.get_model("shipping", "ShippingRate")
    ShippingRate.objects.filter(metodo="delivery_lima", alcance="").update(alcance=LIMA_METROPOLITANA)
    ShippingRate.objects.exclude(metodo="delivery_lima").exclude(alcance="").update(alcance="")
    _renombrar_permisos(apps, "shippingzone", "shippingrate", "tarifa de envío")


def tarifas_a_zonas(apps, schema_editor):
    _renombrar_permisos(apps, "shippingrate", "shippingzone", "zona de envío")


def _renombrar_permisos(apps, viejo, nuevo, nombre):
    Permission = apps.get_model("auth", "Permission")
    etiquetas = {"add": "Can add", "change": "Can change", "delete": "Can delete", "view": "Can view"}
    for accion in ACCIONES:
        old = Permission.objects.filter(content_type__app_label="shipping", codename=f"{accion}_{viejo}").first()
        if old is None:
            continue
        if Permission.objects.filter(content_type__app_label="shipping", codename=f"{accion}_{nuevo}").exists():
            old.delete()
            continue
        old.codename = f"{accion}_{nuevo}"
        old.name = f"{etiquetas[accion]} {nombre}"
        old.save(update_fields=["codename", "name"])


class Migration(migrations.Migration):

    dependencies = [
        ("auth", "0012_alter_user_first_name_max_length"),
        ("contenttypes", "0002_remove_content_type_name"),
        ("shipping", "0002_tarifas_por_ubigeo"),
    ]

    operations = [migrations.RunPython(zonas_a_tarifas, tarifas_a_zonas)]
