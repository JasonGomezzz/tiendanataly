"""Campo de imagen que nunca guarda metadatos: el único punto de enganche de apps/core/imagenes.py.

`FieldFile.save` es el paso por el que pasa toda imagen nueva antes de llegar al almacenamiento: subidas del panel
Next y del admin de Django (al guardar el modelo), comprobantes de la clienta y `campo.save(...)` directo (seed).
Por eso la limpieza va ahí y no en cada vista, y funciona igual con disco local, la carpeta privada de comprobantes
o S3 (Supabase Storage): al almacenamiento ya le llegan los bytes limpios.
"""
from pathlib import PurePosixPath

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db.models.fields.files import ImageField, ImageFieldFile

from .imagenes import ImagenInvalida, limpiar_imagen


class ImagenSinMetadatosFieldFile(ImageFieldFile):
    def save(self, name, content, save=True):
        try:
            limpia = limpiar_imagen(content, lado_max=settings.MAX_IMAGE_SIDE_PX)
        except ImagenInvalida as exc:
            # Los validadores del campo ya rechazan lo que no es imagen; esto solo cubre un guardado sin validar.
            raise ValidationError(str(exc)) from exc
        # La extensión sigue al formato real (el nombre final lo pone upload_to: un UUID).
        nombre = f"{PurePosixPath(name or '').stem or 'imagen'}{limpia.extension}"
        super().save(nombre, ContentFile(limpia.contenido), save)


class ImagenSinMetadatosField(ImageField):
    """ImageField que regraba cada imagen nueva sin EXIF (GPS), XMP, IPTC, comentarios ni perfiles, derecha y con
    el lado mayor limitado a MAX_IMAGE_SIDE_PX. Lo ya guardado se limpia con `limpiar_metadatos_fotos`."""

    attr_class = ImagenSinMetadatosFieldFile
    description = "Imagen sin metadatos"
