"""El aviso legal ya no nombra a una sola marca y la migración respeta el texto editado."""
import importlib

import pytest
from django.apps import apps as django_apps

from apps.core.models import StoreSettings

pytestmark = pytest.mark.django_db

aviso = importlib.import_module("apps.core.migrations.0004_aviso_legal_sin_afiliacion_a_marcas")


def test_el_aviso_por_defecto_no_nombra_a_ninguna_marca():
    default = StoreSettings._meta.get_field("aviso_legal").default
    assert "Victoria" not in default and "No estamos afiliados a las marcas que vendemos" in default


def test_la_migracion_del_aviso_cambia_el_texto_anterior_exacto():
    s = StoreSettings.load()
    StoreSettings.objects.filter(pk=s.pk).update(aviso_legal=aviso.AVISO_ANTERIOR)
    aviso.actualizar_aviso(django_apps, None)
    assert StoreSettings.objects.get(pk=s.pk).aviso_legal == aviso.AVISO_NUEVO


def test_la_migracion_del_aviso_no_pisa_un_texto_editado():
    s = StoreSettings.load()
    editado = "Tienda independiente de importación, no afiliada a Victoria's Secret. Envíos a todo el Perú."
    StoreSettings.objects.filter(pk=s.pk).update(aviso_legal=editado)
    aviso.actualizar_aviso(django_apps, None)
    assert StoreSettings.objects.get(pk=s.pk).aviso_legal == editado
