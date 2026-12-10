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


def foto_con_detalle(calidad, size=(400, 500), **opciones):
    """JPG con ruido (como la textura de una tela): el peso depende de verdad de la calidad."""
    img = Image.merge("RGB", [Image.effect_noise(size, 40 + 10 * canal) for canal in range(3)])
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=calidad, **opciones)
    return buf.getvalue()


def tablas(contenido):
    return Image.open(io.BytesIO(contenido)).quantization


def test_una_jpg_que_no_hay_que_tocar_conserva_su_calidad_y_no_engorda():
    # Lo que sale de prepare_photos.py (calidad 86) o de un editor (85 a 90), con GPS y perfil sRGB.
    original = foto_con_detalle(86, exif=exif_con_gps(), icc_profile=ICC, comment=b"Casa de la tia")
    limpia = limpiar_imagen(original)
    assert_sin_metadatos(limpia.contenido, "JPEG")
    assert tablas(limpia.contenido) == tablas(original)
    assert len(limpia.contenido) <= len(foto_con_detalle(86, optimize=True)) * 1.05


def test_una_jpg_mas_fina_que_90_se_regraba_al_85():
    limpia = limpiar_imagen(foto_con_detalle(98))
    assert tablas(limpia.contenido) == tablas(foto_con_detalle(85))


def test_una_jpg_que_se_achica_o_se_gira_se_regraba_al_85():
    al_85 = tablas(foto_con_detalle(85))
    achicada = limpiar_imagen(foto_con_detalle(80, size=(800, 1000)), lado_max=500)
    assert (achicada.ancho, achicada.alto) == (400, 500)
    assert tablas(achicada.contenido) == al_85
    girada = limpiar_imagen(foto_con_detalle(80, exif=exif_con_gps(orientacion=6)))
    assert (girada.ancho, girada.alto) == (500, 400)
    assert tablas(girada.contenido) == al_85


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


# --- Al guardar, en cualquier almacenamiento -----------------------------------------------------------

@pytest.mark.django_db
def test_foto_subida_desde_el_panel_se_guarda_sin_gps(api, admin_role, disco):
    product, _ = make_product(slug="foto-panel")
    api.force_authenticate(admin_role)
    r = api.post(f"{A}/products/{product.pk}/images/", {"imagen": subida(jpeg_con_gps(orientacion=6))}, format="multipart")
    assert r.status_code == 201, r.content
    image = ProductImage.objects.get(producto=product)
    assert image.imagen.name.startswith("productos/") and image.imagen.name.endswith(".jpg")
    guardada = leer(default_storage, image.imagen.name)
    assert_sin_metadatos(guardada, "JPEG")
    assert Image.open(io.BytesIO(guardada)).size == (20, 40)


def _datos_del_formulario(response):
    """Lo que el navegador mandaría al guardar el formulario del admin tal como se abrió."""
    forms = [response.context["adminform"].form]
    for inline in response.context["inline_admin_formsets"]:
        forms += [inline.formset.management_form, *inline.formset.forms]
    data = {}
    for form in forms:
        for campo in form:
            valor = campo.value()
            if valor is None or valor is False:
                continue
            data[campo.html_name] = "on" if valor is True else valor
    return data


@pytest.mark.django_db
def test_foto_subida_desde_el_admin_de_django_se_guarda_sin_gps(superuser, disco):
    product, _ = make_product(slug="foto-admin")
    client = Client()
    client.force_login(superuser)
    url = reverse("admin:catalog_product_change", args=[product.pk])
    response = client.get(url)
    imagenes = next(i.formset for i in response.context["inline_admin_formsets"] if i.formset.model is ProductImage)
    data = _datos_del_formulario(response)
    data[imagenes.forms[-1].add_prefix("imagen")] = subida(jpeg_con_gps(), "IMG_0001.JPG")
    r = client.post(url, data)
    assert r.status_code == 302, r.context["errors"] if r.context else r
    image = ProductImage.objects.get(producto=product)
    assert_sin_metadatos(leer(default_storage, image.imagen.name), "JPEG")


@pytest.mark.django_db
def test_foto_de_resena_se_guarda_sin_gps(disco):
    product, _ = make_product(slug="foto-resena")
    review = Review(producto=product, autor="Ana", puntaje=5, comentario="Me encantó")
    review.foto.save("resena.png", ContentFile(png_con_metadatos()))
    review.refresh_from_db()
    assert review.foto.name.startswith("resenas/") and review.foto.name.endswith(".png")
    assert_sin_metadatos(leer(default_storage, review.foto.name), "PNG")


@pytest.mark.django_db
def test_la_extension_sigue_al_formato_real(api, admin_role, disco):
    product, _ = make_product(slug="foto-extension")
    api.force_authenticate(admin_role)
    r = api.post(f"{A}/products/{product.pk}/images/", {"imagen": subida(webp_con_metadatos(), "foto.jpg")}, format="multipart")
    assert r.status_code == 201, r.content
    name = ProductImage.objects.get(producto=product).imagen.name
    assert name.endswith(".webp")
    assert_sin_metadatos(leer(default_storage, name), "WEBP")


@pytest.mark.django_db
def test_comprobante_en_el_almacenamiento_privado_queda_limpio(api, disco):
    _, (v,) = make_product(stock_units=1)
    order = make_order(v)
    r = api.post(
        f"/api/v1/orders/{order.public_token}/payments/manual/",
        {"comprobante": subida(jpeg_con_gps(), "yape.jpg"), "metodo": "yape"}, format="multipart",
    )
    assert r.status_code == 201, r.content
    name = Payment.objects.get(pedido=order).comprobante.name
    assert (disco / "privado" / name).is_file() and not (disco / "media" / name).exists()
    assert_sin_metadatos((disco / "privado" / name).read_bytes(), "JPEG")


@pytest.mark.django_db
def test_con_supabase_fotos_y_comprobantes_llegan_limpios_a_sus_buckets(api, admin_role, supabase):
    product, (v,) = make_product(slug="foto-s3", stock_units=1)
    order = make_order(v)
    r = api.post(
        f"/api/v1/orders/{order.public_token}/payments/manual/",
        {"comprobante": subida(png_con_metadatos(), "captura.png"), "metodo": "plin"}, format="multipart",
    )
    assert r.status_code == 201, r.content
    api.force_authenticate(admin_role)
    assert api.post(f"{A}/products/{product.pk}/images/", {"imagen": subida(jpeg_con_gps())}, format="multipart").status_code == 201

    (comprobante,) = keys(supabase, "comprobantes")
    (foto,) = keys(supabase, "fotos")
    assert_sin_metadatos(supabase.get_object(Bucket="comprobantes", Key=comprobante)["Body"].read(), "PNG")
    assert_sin_metadatos(supabase.get_object(Bucket="fotos", Key=foto)["Body"].read(), "JPEG")
    assert supabase.head_object(Bucket="fotos", Key=foto)["ContentType"] == "image/jpeg"


# --- La validación de antes sigue igual ------------------------------------------------------------

@pytest.mark.django_db
def test_la_validacion_de_tipo_real_y_tamano_sigue_igual(api, admin_role, disco, settings):
    product, _ = make_product(slug="foto-validacion")
    api.force_authenticate(admin_role)
    url = f"{A}/products/{product.pk}/images/"
    falso = api.post(url, {"imagen": subida(b"MZ\x90\x00 esto no es una imagen", "virus.jpg")}, format="multipart")
    assert falso.status_code == 400 and "imagen válida" in falso.json()["detail"]
    gif = io.BytesIO()
    Image.new("RGB", (4, 4)).save(gif, "GIF")
    assert "Formato" in api.post(url, {"imagen": subida(gif.getvalue(), "anim.gif")}, format="multipart").json()["detail"]
    settings.MAX_IMAGE_UPLOAD_BYTES = 10
    assert "supera" in api.post(url, {"imagen": subida(jpeg_con_gps())}, format="multipart").json()["detail"]
    assert not ProductImage.objects.filter(producto=product).exists()
    assert not list((disco / "media").rglob("*.*"))


@pytest.mark.django_db
def test_guardar_sin_validar_algo_que_no_es_imagen_no_escribe_nada(disco):
    product, _ = make_product(slug="foto-sin-validar")
    with pytest.raises(ValidationError):
        ProductImage.objects.create(producto=product, imagen=subida(b"no soy una imagen", "x.jpg"))
    assert not list((disco / "media").rglob("*.*"))


# --- Comando para lo que ya estaba guardado ------------------------------------------------------------

def _guardar_tal_cual(storage, name, datos):
    """Como quedaron las fotos subidas antes de este cambio: los bytes del celular, sin limpiar."""
    assert storage.save(name, ContentFile(datos)) == name
    return name


def _limpiar(*args):
    out, err = io.StringIO(), io.StringIO()
    call_command("limpiar_metadatos_fotos", *args, stdout=out, stderr=err)
    return out.getvalue(), err.getvalue()


@pytest.mark.django_db
def test_el_comando_limpia_fotos_y_comprobantes_guardados_y_se_puede_repetir(disco):
    product, (v,) = make_product(slug="fotos-viejas", stock_units=1)
    sucia = ProductImage.objects.create(producto=product, imagen=_guardar_tal_cual(default_storage, "productos/vieja.jpg", jpeg_con_gps()))
    limpia = ProductImage.objects.create(producto=product, imagen=_guardar_tal_cual(default_storage, "productos/limpia.jpg", limpiar_imagen(jpeg_con_gps()).contenido))
    pago = Payment.objects.create(
        pedido=make_order(v), proveedor="manual_yape_plin", monto=100, idempotency_key="viejo",
        comprobante=_guardar_tal_cual(comprobantes, "comprobantes/viejo.png", png_con_metadatos()),
    )
    ProductImage.objects.create(producto=product, imagen="productos/perdida.jpg")
    actualizado_en = pago.actualizado_en

    out, err = _limpiar("--dry-run")
    assert "por limpiar: 2" in out and "ya estaban limpias: 1" in out and "no encontradas: 1" in out
    assert "productos/perdida.jpg" in err
    assert tiene_gps(leer(default_storage, "productos/vieja.jpg"))
    assert ProductImage.objects.get(pk=sucia.pk).imagen.name == "productos/vieja.jpg"

    out, _ = _limpiar()
    assert "limpiadas: 2" in out and "ya estaban limpias: 1" in out
    sucia.refresh_from_db()
    pago.refresh_from_db()
    assert sucia.imagen.name.startswith("productos/") and sucia.imagen.name.endswith(".jpg") and sucia.imagen.name != "productos/vieja.jpg"
    assert pago.comprobante.name.startswith("comprobantes/") and pago.comprobante.name.endswith(".png")
    assert_sin_metadatos(leer(default_storage, sucia.imagen.name), "JPEG")
    assert_sin_metadatos(leer(comprobantes, pago.comprobante.name), "PNG")
    assert (disco / "privado" / pago.comprobante.name).is_file()  # sigue en la carpeta privada
    assert not default_storage.exists("productos/vieja.jpg") and not comprobantes.exists("comprobantes/viejo.png")
    assert ProductImage.objects.get(pk=limpia.pk).imagen.name == "productos/limpia.jpg"  # la limpia no se tocó
    assert pago.actualizado_en == actualizado_en

    out, _ = _limpiar()
    assert "limpiadas" not in out and "ya estaban limpias: 3" in out


@pytest.mark.django_db
def test_el_comando_limpia_lo_que_ya_esta_en_supabase(supabase):
    product, (v,) = make_product(slug="fotos-s3-viejas", stock_units=1)
    image = ProductImage.objects.create(producto=product, imagen=_guardar_tal_cual(default_storage, "productos/vieja.jpg", jpeg_con_gps()))
    pago = Payment.objects.create(
        pedido=make_order(v), proveedor="manual_yape_plin", monto=100, idempotency_key="s3",
        comprobante=_guardar_tal_cual(comprobantes, "comprobantes/viejo.webp", webp_con_metadatos()),
    )
    out, _ = _limpiar()
    assert "limpiadas: 2" in out
    image.refresh_from_db()
    pago.refresh_from_db()
    assert keys(supabase, "fotos") == [image.imagen.name] and keys(supabase, "comprobantes") == [pago.comprobante.name]
    assert_sin_metadatos(supabase.get_object(Bucket="fotos", Key=image.imagen.name)["Body"].read(), "JPEG")
    assert_sin_metadatos(supabase.get_object(Bucket="comprobantes", Key=pago.comprobante.name)["Body"].read(), "WEBP")


@pytest.mark.django_db
def test_una_foto_cortada_se_rechaza_con_400_sin_guardar_nada(api, disco):
    _, (v,) = make_product(stock_units=1)
    order = make_order(v)
    entera = jpeg_con_gps(size=(400, 300))
    r = api.post(
        f"/api/v1/orders/{order.public_token}/payments/manual/",
        {"comprobante": subida(entera[: len(entera) // 2], "cortada.jpg"), "metodo": "yape"}, format="multipart",
    )
    assert r.status_code == 400, r.content
    assert not Payment.objects.filter(pedido=order).exists()


def mpo_de_celular():
    principal, extra = Image.new("RGB", (60, 40), "red"), Image.new("RGB", (60, 40), "blue")
    buf = io.BytesIO()
    principal.save(buf, "MPO", save_all=True, append_images=[extra], exif=exif_con_gps())
    return buf.getvalue()


@pytest.mark.django_db
def test_una_foto_mpo_de_celular_se_acepta_y_se_guarda_como_jpeg_sin_gps(api, disco):
    datos = mpo_de_celular()
    with Image.open(io.BytesIO(datos)) as img:
        assert img.format == "MPO"
    _, (v,) = make_product(stock_units=1)
    order = make_order(v)
    r = api.post(
        f"/api/v1/orders/{order.public_token}/payments/manual/",
        {"comprobante": subida(datos, "foto.jpg"), "metodo": "yape"}, format="multipart",
    )
    assert r.status_code == 201, r.content
    name = Payment.objects.get(pedido=order).comprobante.name
    assert_sin_metadatos((disco / "privado" / name).read_bytes(), "JPEG")
