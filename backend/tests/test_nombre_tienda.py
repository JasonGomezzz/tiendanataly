"""La tienda se llama Nataly Import y la migración respeta un nombre editado en Ajustes."""
import importlib

import pytest
from django.apps import apps as django_apps

from apps.core.models import StoreSettings

pytestmark = pytest.mark.django_db

migracion = importlib.import_module("apps.core.migrations.0007_nombre_tienda_nataly_import")


def test_el_nombre_por_defecto_es_nataly_import():
    assert StoreSettings._meta.get_field("nombre_tienda").default == "Nataly Import"


def test_la_migracion_cambia_el_nombre_anterior_exacto():
    s = StoreSettings.load()
    StoreSettings.objects.filter(pk=s.pk).update(nombre_tienda="Marle Fashion")
    migracion.renombrar(django_apps, None)
    assert StoreSettings.objects.get(pk=s.pk).nombre_tienda == "Nataly Import"


def test_la_migracion_no_pisa_un_nombre_editado():
    s = StoreSettings.load()
    StoreSettings.objects.filter(pk=s.pk).update(nombre_tienda="Nataly Import Perú")
    migracion.renombrar(django_apps, None)
    assert StoreSettings.objects.get(pk=s.pk).nombre_tienda == "Nataly Import Perú"
