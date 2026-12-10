"""Fotos sin metadatos: toda imagen que entra a la tienda se regraba antes de guardarse.

Una foto tomada con el celular trae EXIF (el GPS del lugar donde se tomó, el modelo del teléfono, la fecha),
y puede traer XMP, IPTC, comentarios, miniaturas y perfiles de color. Las fotos de producto y de reseñas son
públicas y los comprobantes los manda cualquier clienta: nada de eso se guarda. Ver docs/guia-fotos.md.

Funciones puras (sin Django ni almacenamiento): reciben bytes o un archivo abierto y devuelven bytes nuevos.
El enganche con los modelos está en apps/core/fields.py y la limpieza de lo ya guardado en el comando
`limpiar_metadatos_fotos`.
"""
import io
from dataclasses import dataclass

from PIL import ExifTags, Image, ImageCms, ImageOps, JpegImagePlugin, UnidentifiedImageError

EXTENSIONES = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}
# Un JPEG con imágenes extra pegadas (profundidad, HDR) se abre como MPO: se guarda como JPEG con la principal.
FORMATOS_DE_ENTRADA = ("JPEG", "PNG", "WEBP")
CALIDAD = 85
LADO_MAX = 2560
# Una JPG que llega a esta calidad o menos y no hay que tocar (achicar, girar ni pasar a sRGB) se regraba con sus
# mismas tablas de cuantización: queda del mismo peso y sin perder otra generación. Si viene más fina, va a CALIDAD.
CALIDAD_MAX_CONSERVADA = 90
# Tabla de luminancia estándar del JPEG (anexo K); libjpeg la escala según la calidad.
_LUMA_ESTANDAR = (
    16, 11, 10, 16, 24, 40, 51, 61, 12, 12, 14, 19, 26, 58, 60, 55, 14, 13, 16, 24, 40, 57, 69, 56,
    14, 17, 22, 29, 51, 87, 80, 62, 18, 22, 37, 56, 68, 109, 103, 77, 24, 35, 55, 64, 81, 104, 113, 92,
    49, 64, 78, 87, 103, 121, 120, 101, 72, 92, 95, 98, 112, 100, 103, 99,
)

# Claves que Pillow deja en `info` y que solo dicen cómo dibujar la imagen: no identifican a nadie.
CLAVES_INOFENSIVAS = frozenset({
    "jfif", "jfif_version", "jfif_unit", "jfif_density", "dpi", "aspect", "progressive", "progression",
    "adobe", "adobe_transform", "transparency", "gamma", "srgb", "chromaticity", "interlace",
    "loop", "background", "duration", "timestamp", "disposal", "blend", "default_image",
})
_SRGB = ImageCms.createProfile("sRGB")
_ERRORES_DE_LECTURA = (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError)


class ImagenInvalida(ValueError):
    """El archivo no es una imagen JPEG, PNG o WEBP que se pueda leer completa."""


@dataclass(frozen=True)
class ImagenLimpia:
    contenido: bytes
    formato: str
    extension: str
    ancho: int
    alto: int


def limpiar_imagen(origen, *, lado_max=LADO_MAX, calidad=CALIDAD) -> ImagenLimpia:
    """Regraba la imagen sin ningún metadato, derecha (aplica la orientación EXIF), en su mismo formato y con el
    lado mayor limitado a `lado_max` (nunca la agranda). Los perfiles de color se convierten a sRGB y se descartan.
    Una JPG que no hay que tocar y no es más fina que CALIDAD_MAX_CONSERVADA conserva su calidad; si no, va a `calidad`.
    `origen`: bytes o archivo abierto. Lanza ImagenInvalida si no se puede leer."""
    if lado_max < 1:
        raise ValueError("lado_max debe ser mayor que cero.")
    try:
        with Image.open(io.BytesIO(_leer(origen)), formats=FORMATOS_DE_ENTRADA) as original:
            formato = "JPEG" if original.format == "MPO" else original.format
            if Image.MAX_IMAGE_PIXELS and original.width * original.height > Image.MAX_IMAGE_PIXELS:
                raise ImagenInvalida("La imagen tiene demasiados píxeles.")
            tamano, modo = original.size, original.mode
            girada = original.getexif().get(ExifTags.Base.Orientation, 1) not in (0, 1)
            tablas = _tablas_a_conservar(original) if formato == "JPEG" else None
            if formato == "JPEG":
                original.draft(None, (lado_max, lado_max))  # decodifica a 1/2, 1/4 u 1/8 si sobra: menos memoria
            perfil = original.info.get("icc_profile")
            imagen = _modo_para_procesar(original)
            imagen.thumbnail((lado_max, lado_max), Image.Resampling.LANCZOS)
            imagen = ImageOps.exif_transpose(imagen)  # siempre devuelve una copia
            imagen = _modo_de_salida(_a_srgb(imagen, perfil), formato)
            # Sin esto Pillow vuelve a escribir el comentario JPEG y el perfil de color PNG de la original.
            imagen.info.clear()
            mismos_pixeles = imagen.size == tamano and imagen.mode == modo and not girada and (not perfil or _es_srgb(perfil))
            salida = io.BytesIO()
            imagen.save(salida, formato, **_opciones(formato, calidad, tablas if mismos_pixeles else None))
    except ImagenInvalida:
        raise
    except _ERRORES_DE_LECTURA as exc:
        raise ImagenInvalida("El archivo no es una imagen válida.") from exc
    return ImagenLimpia(salida.getvalue(), formato, EXTENSIONES[formato], *imagen.size)


def necesita_limpieza(origen, *, lado_max=LADO_MAX) -> bool:
    """True si la imagen guardada tiene algo que `limpiar_imagen` quitaría: metadatos, miniaturas, imágenes o datos
    pegados al final, orientación pendiente o un lado mayor que `lado_max`. Una imagen ya limpia da False, así que
    limpiar lo guardado se puede repetir sin regrabar (ni perder calidad) dos veces."""
    datos = _leer(origen)
    try:
        with Image.open(io.BytesIO(datos), formats=FORMATOS_DE_ENTRADA) as img:
            img.load()  # en PNG los textos pueden venir después de la imagen
            if img.format == "MPO" or max(img.size) > lado_max:
                return True
            if set(img.info) - CLAVES_INOFENSIVAS:
                return True
            if img.format == "JPEG" and not all(_segmento_inofensivo(*segmento) for segmento in img.applist):
                return True
            return _datos_al_final(datos, img.format)
    except _ERRORES_DE_LECTURA as exc:
        raise ImagenInvalida("El archivo no es una imagen válida.") from exc


def _leer(origen) -> bytes:
    if isinstance(origen, (bytes, bytearray)):
        return bytes(origen)
    if hasattr(origen, "seek"):
        origen.seek(0)
    return origen.read()


def _modo_para_procesar(img):
    """Paleta, 1 bit, 16 bits o transparencia por color pasan a RGB/RGBA para achicar sin perder calidad."""
    if img.mode in ("RGB", "RGBA", "L", "LA", "CMYK") and "transparency" not in img.info:
        return img
    return img.convert("RGBA" if img.has_transparency_data else "RGB")


def _a_srgb(img, perfil):
    """Lleva los colores del perfil de la foto (p. ej. Display P3 del iPhone) a sRGB, lo que asume el navegador
    cuando la imagen no trae perfil. Si el perfil está roto, se descarta tal cual."""
    if not perfil or img.mode not in ("RGB", "RGBA", "CMYK") or _es_srgb(perfil):
        return img
    try:
        origen = ImageCms.ImageCmsProfile(io.BytesIO(perfil))
        if img.mode == "RGBA":
            convertida = ImageCms.profileToProfile(img.convert("RGB"), origen, _SRGB, outputMode="RGB")
            convertida.putalpha(img.getchannel("A"))
            return convertida
        return ImageCms.profileToProfile(img, origen, _SRGB, outputMode="RGB")
    except (ImageCms.PyCMSError, OSError, ValueError, TypeError):
        return img


def _es_srgb(perfil):
    """El perfil ya es sRGB (lo que exportan Lightroom, Photoshop o Canva): no hay nada que convertir."""
    try:
        return "srgb" in ImageCms.getProfileDescription(ImageCms.ImageCmsProfile(io.BytesIO(perfil))).lower()
    except (ImageCms.PyCMSError, OSError, ValueError, TypeError):
        return False


def _modo_de_salida(img, formato):
    permitidos = {"JPEG": ("RGB", "L"), "PNG": ("RGB", "RGBA", "L", "LA"), "WEBP": ("RGB", "RGBA")}[formato]
    if img.mode in permitidos:
        return img
    return img.convert("RGBA" if formato != "JPEG" and img.has_transparency_data else "RGB")


def _tablas_a_conservar(img):
    """Tablas y submuestreo de una JPG RGB o en grises que no es más fina que CALIDAD_MAX_CONSERVADA; si no, None.
    Una tabla con valores más chicos guarda más detalle: se compara la suma de la de luminancia."""
    tablas = getattr(img, "quantization", None)
    if img.mode not in ("RGB", "L") or not tablas or 0 not in tablas:
        return None
    if sum(tablas[0]) < sum(_tabla_luma(CALIDAD_MAX_CONSERVADA)):
        return None
    return {"qtables": tablas, "subsampling": JpegImagePlugin.get_sampling(img)}


def _tabla_luma(calidad):
    """La tabla de luminancia que usa libjpeg para una calidad de 1 a 100."""
    escala = 5000 // calidad if calidad < 50 else 200 - 2 * calidad
    return [min(255, max(1, (valor * escala + 50) // 100)) for valor in _LUMA_ESTANDAR]


def _opciones(formato, calidad, tablas=None):
    if formato == "JPEG":
        if tablas:
            opciones = {"qtables": tablas["qtables"], "optimize": True, "progressive": True}
            if tablas["subsampling"] != -1:
                opciones["subsampling"] = tablas["subsampling"]
            return opciones
        return {"quality": calidad, "optimize": True, "progressive": True}
    if formato == "WEBP":
        return {"quality": calidad}
    return {}


def _segmento_inofensivo(marcador, datos):
    """En JPEG solo se aceptan APP0 JFIF y APP14 Adobe; EXIF, XMP, IPTC, ICC, MPF, miniaturas JFXX y COM no."""
    return (marcador == "APP0" and datos.startswith(b"JFIF\x00")) or (marcador == "APP14" and datos.startswith(b"Adobe"))


def _datos_al_final(datos, formato):
    """Bytes después del final de la imagen (p. ej. el video de una «foto en movimiento», que puede llevar GPS)."""
    if formato == "JPEG":
        return not datos.rstrip(b"\x00").endswith(b"\xff\xd9")
    if formato == "PNG":
        return not datos.endswith(b"IEND\xaeB`\x82")
    return len(datos) > int.from_bytes(datos[4:8], "little") + 9  # WEBP: el tamaño RIFF más un byte de relleno
