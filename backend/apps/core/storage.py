"""Almacenamiento privado de comprobantes de pago (ver config/storage.py)."""
from django.core.files.storage import FileSystemStorage, storages
from django.core.signals import setting_changed
from django.dispatch import receiver
from django.utils.functional import LazyObject, empty


class PrivateFileSystemStorage(FileSystemStorage):
    """Disco local en una carpeta que ningún servidor publica. No existe URL pública para estos archivos."""

    def url(self, name):
        raise ValueError("Los comprobantes no tienen URL pública: se ven por la vista protegida del panel.")


class _ComprobantesStorage(LazyObject):
    """Resuelve STORAGES["comprobantes"] al usarse (y de nuevo si cambian los settings, como en los tests)."""

    def _setup(self):
        self._wrapped = storages["comprobantes"]


comprobantes = _ComprobantesStorage()


def comprobantes_storage():
    """Para `FileField(storage=...)`: las migraciones guardan la referencia a esta función, no el backend."""
    return comprobantes


@receiver(setting_changed)
def _reset_comprobantes(*, setting, **kwargs):
    if setting == "STORAGES":
        comprobantes._wrapped = empty
