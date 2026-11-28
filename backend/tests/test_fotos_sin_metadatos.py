"""Ninguna foto se guarda con metadatos: ni GPS, ni modelo del celular, ni XMP, IPTC, comentarios o perfiles."""
import io

import pytest
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import Client
from django.urls import reverse
from PIL import Image, ImageCms, PngImagePlugin

from apps.catalog.models import ProductImage, Review
from apps.core.imagenes import ImagenInvalida, limpiar_imagen, necesita_limpieza
from apps.core.storage import comprobantes
from apps.payments.models import Payment
from tests.factories import make_order, make_product
# Fixtures de almacenamiento compartidas: disco local con carpeta privada y Supabase Storage simulado con moto.
from tests.test_almacenamiento import disco, keys, supabase  # noqa: F401

A = "/api/v1/admin"
GPS_IFD = 0x8825
ICC = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
XMP = b'<x:xmpmeta xmlns:x="adobe:ns:meta/"><exif:GPSLatitude>12,7.5S</exif:GPSLatitude></x:xmpmeta>'
RASTROS = (b"iPhone 15 Pro", b"Casa de la t", b"GPSLatitude", b"Exif\x00\x00")


def exif_con_gps(orientacion=1):
    exif = Image.Exif()
    exif[0x010F] = "Apple"
    exif[0x0110] = "iPhone 15 Pro"
    exif[0x0112] = orientacion
    gps = exif.get_ifd(GPS_IFD)
    gps.update({1: "S", 2: (12.0, 7.0, 30.0), 3: "W", 4: (77.0, 2.0, 15.0)})
    return exif


def rojo_y_azul(size=(40, 20), mode="RGB"):
    """Mitad izquierda roja y derecha azul: sirve para comprobar hacia dónde quedó girada."""
    img = Image.new(mode, size, "red")
    img.paste("blue", (size[0] // 2, 0, size[0], size[1]))
    return img


def jpeg_con_gps(size=(40, 20), orientacion=1):
    buf = io.BytesIO()
    rojo_y_azul(size).save(buf, "JPEG", exif=exif_con_gps(orientacion), xmp=XMP, icc_profile=ICC, comment=b"Casa de la tia")
    return buf.getvalue()


def png_con_metadatos():
    textos = PngImagePlugin.PngInfo()
    textos.add_text("Author", "Casa de la tia")
    textos.add_itxt("XML:com.adobe.xmp", XMP.decode())
    buf = io.BytesIO()
    rojo_y_azul(mode="RGBA").save(buf, "PNG", pnginfo=textos, exif=exif_con_gps(), icc_profile=ICC)
    return buf.getvalue()


def webp_con_metadatos():
    buf = io.BytesIO()
    rojo_y_azul(mode="RGBA").save(buf, "WEBP", exif=exif_con_gps(), xmp=XMP, icc_profile=ICC)
    return buf.getvalue()


def subida(datos, name="foto.jpg"):
    return SimpleUploadedFile(name, datos, content_type="image/jpeg")


def tiene_gps(datos):
    with Image.open(io.BytesIO(datos)) as img:
        return bool(img.getexif().get_ifd(GPS_IFD))


def assert_sin_metadatos(datos, formato=None):
    with Image.open(io.BytesIO(datos)) as img:
        img.load()
        assert formato is None or img.format == formato
        assert len(img.getexif()) == 0 and not img.getexif().get_ifd(GPS_IFD)
        assert not {"exif", "xmp", "XML:com.adobe.xmp", "icc_profile", "comment", "photoshop", "Author"} & set(img.info)
        assert [m for m, _ in getattr(img, "applist", [])] in ([], ["APP0"])
    for rastro in RASTROS:
        assert rastro not in datos
    assert not necesita_limpieza(datos)


def leer(storage, name):
    with storage.open(name, "rb") as fh:
        return fh.read()


# --- La función pura -------------------------------------------------------------------------------

def test_un_jpeg_con_gps_queda_sin_exif_ni_gps():
    original = jpeg_con_gps()
    assert tiene_gps(original) and necesita_limpieza(original)
    limpia = limpiar_imagen(original)
    assert (limpia.formato, limpia.extension) == ("JPEG", ".jpg")
    assert_sin_metadatos(limpia.contenido, "JPEG")


def test_la_orientacion_se_aplica_antes_de_quitar_el_exif():
    # Orientación 6: el celular la guardó echada y pide girarla 90° a la derecha para mostrarla.
    limpia = limpiar_imagen(jpeg_con_gps(size=(40, 20), orientacion=6))
    img = Image.open(io.BytesIO(limpia.contenido)).convert("RGB")
    assert img.size == (20, 40)
    arriba, abajo = img.getpixel((10, 3)), img.getpixel((10, 36))
    assert arriba[0] > 200 and arriba[2] < 60  # el lado rojo quedó arriba
    assert abajo[2] > 200 and abajo[0] < 60  # y el azul abajo


def test_se_achica_al_lado_maximo_sin_agrandar_nunca():
    buf = io.BytesIO()
    Image.new("RGB", (3000, 1200), "white").save(buf, "JPEG")
    grande = limpiar_imagen(buf.getvalue(), lado_max=2560)
    assert (grande.ancho, grande.alto) == (2560, 1024)
    chica = limpiar_imagen(jpeg_con_gps(size=(300, 100)), lado_max=2560)
    assert (chica.ancho, chica.alto) == (300, 100)
    # Un JPEG que sobra varias veces se decodifica ya reducido (menos memoria) y queda igual de bien.
    reducida = limpiar_imagen(jpeg_con_gps(size=(500, 400), orientacion=6), lado_max=100)
    assert (reducida.ancho, reducida.alto) == (80, 100)


def test_una_imagen_con_demasiados_pixeles_no_se_procesa(monkeypatch):
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 1000)
    with pytest.warns(Image.DecompressionBombWarning), pytest.raises(ImagenInvalida, match="píxeles"):
        limpiar_imagen(jpeg_con_gps(size=(40, 30)))


def test_png_mantiene_formato_y_transparencia_sin_textos_ni_exif():
    original = png_con_metadatos()
    assert tiene_gps(original)
    limpia = limpiar_imagen(original)
    assert (limpia.formato, limpia.extension) == ("PNG", ".png")
    assert_sin_metadatos(limpia.contenido, "PNG")
    assert Image.open(io.BytesIO(limpia.contenido)).mode == "RGBA"


def test_webp_mantiene_formato_sin_exif_ni_xmp():
    original = webp_con_metadatos()
    assert tiene_gps(original)
    limpia = limpiar_imagen(original)
    assert (limpia.formato, limpia.extension) == ("WEBP", ".webp")
    assert_sin_metadatos(limpia.contenido, "WEBP")


def test_lo_pegado_despues_de_la_foto_tambien_se_quita():
    """Las «fotos en movimiento» pegan un video (que puede llevar GPS) después del final del JPEG."""
    buf = io.BytesIO()
    Image.new("RGB", (20, 20), "white").save(buf, "JPEG")
    con_video = buf.getvalue() + b"ftypmp42 video con GPS"
    assert necesita_limpieza(con_video)
    assert b"video" not in limpiar_imagen(con_video).contenido


def test_lo_que_no_es_imagen_no_se_limpia_ni_se_guarda():
    with pytest.raises(ImagenInvalida):
        limpiar_imagen(b"MZ\x90\x00 esto no es una imagen")
    with pytest.raises(ImagenInvalida):
        necesita_limpieza(b"GIF89a")
