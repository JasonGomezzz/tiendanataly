import uuid
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils.deconstruct import deconstructible
from PIL import Image, UnidentifiedImageError

FORMAT_EXT = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}


def validate_image_file(file):
    """Valida el tipo REAL de la imagen (no la extensión), su tamaño y que se pueda leer entera.

    Leerla entera aquí hace que un archivo cortado o con demasiados píxeles se rechace con un error de
    validación (400) en vez de fallar después, al quitarle los metadatos al guardarla (500).
    """
    if file.size > settings.MAX_IMAGE_UPLOAD_BYTES:
        raise ValidationError(f"La imagen supera {settings.MAX_IMAGE_UPLOAD_BYTES // (1024 * 1024)} MB.")
    try:
        file.seek(0)
        with Image.open(file) as img:
            fmt = img.format
            img.verify()
        file.seek(0)
        with Image.open(file) as img:  # verify() deja la imagen inutilizable: se reabre para decodificarla
            if Image.MAX_IMAGE_PIXELS and img.width * img.height > Image.MAX_IMAGE_PIXELS:
                raise ValidationError("La imagen tiene demasiados píxeles.")
            if img.format in ("JPEG", "MPO"):
                img.draft("RGB", (settings.MAX_IMAGE_SIDE_PX, settings.MAX_IMAGE_SIDE_PX))  # lee reducida: menos memoria
            img.load()
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        raise ValidationError("El archivo no es una imagen válida.")
    finally:
        file.seek(0)
    # Algunas cámaras de celular guardan el JPEG con imágenes extra (profundidad, HDR): Pillow lo abre como MPO.
    # Se acepta y se guarda como JPEG con la imagen principal (ver apps/core/imagenes.py).
    if fmt == "MPO":
        fmt = "JPEG"
    if fmt not in settings.ALLOWED_IMAGE_FORMATS:
        raise ValidationError("Formato no permitido. Usa JPG, PNG o WEBP.")


@deconstructible
class uuid_upload_path:
    """upload_to que renombra el archivo con un UUID conservando una extensión segura."""

    def __init__(self, folder):
        self.folder = folder

    def __call__(self, instance, filename):
        ext = Path(filename).suffix.lower()
        if ext not in {".jpg", ".jpeg", ".png", ".webp"}:
            ext = ".jpg"
        return f"{self.folder}/{uuid.uuid4().hex}{ext}"
