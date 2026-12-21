import io
from pathlib import Path

import pytest
from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.urls import reverse
from PIL import Image

from apps.catalog.models import Product, ProductVariant
from apps.core.models import AuditLog
from apps.core.validators import validate_image_file
from apps.inventory.models import InventoryMovement
from apps.inventory import services as stock
from tests.factories import make_product

pytestmark = pytest.mark.django_db

SEED = Path(settings.BASE_DIR).parent / "seed"
TOTAL_SEED = 146  # 20 iniciales + 48 de noviembre, menos 1 fusionado, 7 descartados por la tía (4 bolsos y 3 productos que nunca llegaron), más las toallas, el corazón rosado y los 23 del 9 dic; menos 7 vendidos y más 29 nuevos el 13 dic y 39 el 21 dic

EXPECTED_STOCK = {
    "bolso-corazon-rosado": 1,
    "bolso-corazon-negro-brillos": 2,
    "splash-clasica": 0,  # 5 unidades pendientes de repartir por fragancia
    "splash-bare-vanilla": 2,
    "crema-corporal-cucumber": 2,
    "splash-pink-pineapple": 0,  # cantidad pendiente
    "set-4-splash": 0,  # cantidad pendiente
    "splash-peach": 0,  # cantidad pendiente
    "panalero-rosado-juicy": 1,
    "reloj-bebe-plateado": 0,  # cantidad pendiente
    "set-reloj-aeropostale-rosado": 0,  # cantidad pendiente
    "set-guess-red": 0,  # cantidad pendiente
    "splash-midnight-marshmallow": 0,  # cantidad pendiente
    "splash-pina-tropicale": 0,  # cantidad pendiente
}


def png_bytes(fmt="PNG"):
    buf = io.BytesIO()
    Image.new("RGB", (4, 4), "pink").save(buf, fmt)
    return buf.getvalue()


# --- Seed --------------------------------------------------------------------

PRECIOS_CONFIRMADOS = {
    "bolso-corazon-rosado": 149,
    "bolso-corazon-negro-brillos": 149,
    "panalero-rosado-juicy": 189,  # precio actualizado por la tía el 5 dic 2026
    "reloj-bebe-plateado": 80,
    "set-reloj-aeropostale-rosado": 100,
    "splash-bare-vanilla": 50,
    "splash-midnight-marshmallow": 50,
    "splash-pina-tropicale": 45,
    "splash-pink-pineapple": 45,
    "crema-corporal-cucumber": 40,
    "splash-clasica": 50,
    "set-guess-red": 180,
    "set-4-splash": 75,
}


# Confirmados por la tía el 5 dic 2026 (precio, talla y stock del documento): salen publicados.
CONFIRMADOS_DIC = {"aceite-after-shave-truly", "billetera-guess-negra", "billetera-steve-madden-blanca", "bolso-juicy-monograma-hebilla", "bolso-juicy-negro-corazon", "bolso-marron-monograma", "bolso-tommy-baguette-gamuza", "bolso-tommy-camara-marron", "bolso-tommy-media-luna-marron", "conjunto-calvin-klein-gris-claro", "conjunto-calvin-klein-negro-gris", "conjunto-juicy-top-short-negro", "cooler-bag-juicy-negro", "gorra-guess-cuadros", "gorra-new-balance-azul-marino", "gorra-new-balance-gris", "pack-4-polos-us-polo-blanco-gris", "pack-6-medias-us-polo", "pack-panties-encaje-juicy", "pack-polos-tommy-cotton-essentials", "pack-tangas-steve-madden", "panalero-rosado-juicy", "pantuflas-juicy-animal-print", "polo-armani-exchange-blanco-brillos", "polo-bugs-bunny-rojo", "polera-armani-exchange-crema", "polo-calvin-klein-camel", "polo-calvin-klein-negro-estampado", "polo-calvin-klein-negro-logo-azul", "polo-calvin-klein-rojo-brillos", "polo-camisero-tommy-rayas-azul", "polo-guess-beige-acanalado", "polo-guess-henley-negro", "polo-tommy-hilfiger-negro-letras", "polo-tommy-hilfiger-rosado", "reloj-steve-madden-dorado", "sandalias-calvin-klein-negras", "set-reloj-aeropostale-plateado", "set-reloj-us-polo-dorado", "toalla-nanette-lepore-bordo", "vestido-guess-tejido-rayas"}


# Productos nuevos del 9 dic 2026 con precio y talla (del nombre de la foto o confirmados ese día): salen todos publicados.
NUEVOS_DIC = {"polo-tommy-guinda-franja-azul-blanca", "babydoll-jessica-simpson-rosado", "bolso-gap-azul-marino-lunares", "bolso-gap-crema-logo-negro", "bolso-gap-cuadros-blanco-negro", "bolso-gap-fucsia-logo-blanco", "bolso-gap-rojo", "bolso-gap-rojo-lunares", "polo-tommy-blanco-franja-azul-roja", "polo-tommy-rayas-azul-marino-blanco", "sandalias-calvin-klein-jeans-negras", "bata-juicy-blanca-logos", "bata-juicy-fucsia", "conjunto-lenceria-juicy-rojo", "gorra-tommy-hilfiger-azul-marino", "gorra-tommy-hilfiger-blanca", "gorra-tommy-hilfiger-camel", "pack-3-brasieres-bebe-girls", "pijama-juicy-animal-print-marron", "pijama-juicy-rosada-caja", "pijama-juicy-rosada-camisa-pantalon", "polo-guess-negro-triangulo", "polo-tommy-azul-marino-franja-blanca-roja"}

# Productos nuevos del 13 dic 2026 (fotos de Jason con precio y talla en el nombre): salen todos publicados.
NUEVOS_13_DIC = {"set-reloj-beverly-hills-polo-dorado", "set-reloj-collar-cruz-american-exchange", "juego-collar-aretes-danecraft", "perfume-guess-woman", "barbie-set-bolsos-moda", "vestido-polo-us-polo-negro", "vestido-polo-rosado", "vestido-polo-ralph-lauren-azul-marino", "enterizo-jean-guess-corto", "enterizo-jean-guess-largo-celeste", "cartera-crossbody-calvin-klein-negra", "sandalias-tommy-hilfiger-marrones", "sandalias-nine-west-negras", "sandalias-marrones-piedras", "sandalias-guess-crema", "zapatillas-guess-marrones", "ropa-bano-enteriza-leopardo", "bikini-cebra-estrella-dorada", "bikini-crochet-naranja", "bikini-floral-tropical", "bikini-botanico-verde", "bikini-cebra-neon", "bikini-leopardo-crema", "bikini-azul-marmoleado-pareo", "ropa-bano-enteriza-turquesa-piton", "lentes-tommy-hilfiger-cat-eye", "lentes-tommy-hilfiger-doble-puente", "lentes-steve-madden-aviador", "lentes-guess-mascara-azul"}

# Productos nuevos del 21 dic 2026 (mismo criterio): salen todos publicados.
NUEVOS_21_DIC = {"gorra-calvin-klein-jean-claro", "gorra-calvin-klein-jean-oscuro", "gorra-calvin-klein-negra-logo-pequeno", "sombrero-calvin-klein-jean", "gorra-calvin-klein-jean-gris", "gorra-calvin-klein-beige", "gorra-calvin-klein-negra-bordada", "sombrero-calvin-klein-negro", "polo-calvin-klein-blanco-monograma-gris", "polo-calvin-klein-negro-corto-dama", "polo-calvin-klein-blanco-franjas-negras", "polo-calvin-klein-blanco-universitario", "polo-calvin-klein-blanco-ciudad", "polo-calvin-klein-jeans-blanco-cursiva", "polo-calvin-klein-carbon-monograma", "polo-calvin-klein-carbon-letras", "polo-calvin-klein-jeans-negro-monograma", "polo-calvin-klein-jeans-blanco-new-york", "polo-calvin-klein-jeans-gris-monograma", "polo-calvin-klein-jeans-azul-monograma", "top-calvin-klein-blanco-ribete-negro", "polo-calvin-klein-jeans-blanco-logos", "polo-calvin-klein-jeans-blanco-monograma-negro", "pack-3-bikinis-calvin-klein", "pack-5-tangas-steve-madden-platanos", "zapatillas-guess-camel-borrego", "zapatillas-guess-negras-franja-blanca", "alpargatas-guess-negras", "cartera-tote-tommy-hilfiger-monograma-negro", "cartera-tote-tommy-hilfiger-camel", "cartera-tote-guess-monograma-marron", "mochila-tommy-hilfiger-azul-marino", "mochila-tommy-hilfiger-beige", "jogger-calvin-klein-negro", "jogger-calvin-klein-gris", "pantalon-pijama-calvin-klein-gris", "sandalias-calvin-klein-jeans-rosa", "vestido-calvin-klein-jeans-negro", "vestido-calvin-klein-jeans-crema"}

def test_seed_carga_los_precios_confirmados_y_publica_solo_lo_completo():
    call_command("seed_inventory", dir=str(SEED), verbosity=0)
    assert Product.objects.count() == TOTAL_SEED
    for slug, price in PRECIOS_CONFIRMADOS.items():
        assert Product.objects.get(slug=slug).precio_venta_pen == price, slug
    # Sin costos cargados: la administradora los completa con la calculadora.
    assert not Product.objects.exclude(precio_compra_usd=None, margen=None).exists()
    publicados = set(Product.objects.filter(estado="publicado").values_list("slug", flat=True))
    assert publicados == {"bolso-corazon-rosado", "bolso-corazon-negro-brillos"} | CONFIRMADOS_DIC | NUEVOS_DIC | NUEVOS_13_DIC | NUEVOS_21_DIC

    # El polo Michael Kors ya se vendió: sigue visible, marcado como agotado y con su precio.
    polo = Product.objects.get(slug="polo-michael-kors-negro")
    assert polo.estado == "agotado" and polo.precio_venta_pen == 120
    assert polo.stock_total_disponible == 0

    # Todo lo demás sigue en borrador hasta tener stock y precio.
    assert not Product.objects.exclude(slug__in=publicados | {"polo-michael-kors-negro"}).exclude(estado="borrador").exists()
    assert not Product.objects.filter(precio_venta_pen=None, estado="publicado").exists()


def test_seed_respeta_el_stock_inicial_de_la_tabla():
    call_command("seed_inventory", dir=str(SEED), verbosity=0)
    for slug, expected in EXPECTED_STOCK.items():
        product = Product.objects.get(slug=slug)
        assert sum(v.stock_disponible for v in product.variantes.all()) == expected, slug


def test_seed_de_splash_clasica_tiene_una_variante_por_fragancia():
    call_command("seed_inventory", dir=str(SEED), verbosity=0)
    names = set(ProductVariant.objects.filter(producto__slug="splash-clasica").values_list("nombre", flat=True))
    assert names == {"Pure Seduction", "Bare Vanilla", "Love Spell", "Velvet Petals"}


def test_seed_es_idempotente_y_el_stock_audita_limpio():
    call_command("seed_inventory", dir=str(SEED), verbosity=0)
    movements = InventoryMovement.objects.count()
    call_command("seed_inventory", dir=str(SEED), verbosity=0)
    assert Product.objects.count() == TOTAL_SEED
    assert InventoryMovement.objects.count() == movements
    assert stock.audit_stock() == []


def test_seed_carga_las_fotos_disponibles_y_marca_las_que_faltan():
    call_command("seed_inventory", dir=str(SEED), verbosity=0)
    assert not Product.objects.get(slug="bolso-corazon-rosado").sin_imagen
    assert Product.objects.get(slug="bolso-corazon-rosado").imagenes.count() == 2  # frente y espalda
    # Los que la tía descartó (7 y 8 dic 2026) ya no se cargan.
    assert not Product.objects.filter(slug__in=["bolso-corazon-rojo", "bolso-corazon-plateado-monograma", "bandolero-cuadrado-negro", "bandolero-cuadrado-blanco", "mochila-negra-acolchada", "mochila-pink-deportiva", "set-mini-eau-de-parfum-bombshell"]).exists()
    for slug in ("splash-pink-pineapple",):
        assert Product.objects.get(slug=slug).imagenes.count() == 1, slug
    assert Product.objects.get(slug="splash-bare-vanilla").sin_imagen
    for slug in ("splash-clasica", "splash-midnight-marshmallow", "splash-pina-tropicale"):
        assert not Product.objects.get(slug=slug).sin_imagen, slug


def test_la_crema_no_se_llama_curcuma_ni_queda_con_marca_inventada():
    call_command("seed_inventory", dir=str(SEED), verbosity=0)
    crema = Product.objects.get(slug="crema-corporal-cucumber")
    assert "cúrcuma" not in crema.nombre.lower() and crema.marca.slug == "por-confirmar"
    assert "NO SE PROMOCIONA" in crema.notas_internas and crema.estado == "borrador"


# --- Subida de imágenes ------------------------------------------------------

def test_imagen_real_pasa_la_validacion():
    validate_image_file(SimpleUploadedFile("foto.png", png_bytes("PNG")))
    validate_image_file(SimpleUploadedFile("foto.jpg", png_bytes("JPEG")))


def test_un_ejecutable_renombrado_a_jpg_se_rechaza():
    from django.core.exceptions import ValidationError

    with pytest.raises(ValidationError):
        validate_image_file(SimpleUploadedFile("virus.jpg", b"MZ\x90\x00 esto no es una imagen"))


def test_formato_no_permitido_se_rechaza():
    from django.core.exceptions import ValidationError

    with pytest.raises(ValidationError, match="Formato"):
        validate_image_file(SimpleUploadedFile("anim.gif", png_bytes("GIF")))


def test_imagen_demasiado_grande_se_rechaza(settings):
    from django.core.exceptions import ValidationError

    settings.MAX_IMAGE_UPLOAD_BYTES = 10
    with pytest.raises(ValidationError, match="supera"):
        validate_image_file(SimpleUploadedFile("foto.png", png_bytes("PNG")))


def test_el_archivo_subido_se_renombra_con_uuid(settings, tmp_path):
    from apps.catalog.models import ProductImage

    settings.MEDIA_ROOT = tmp_path
    product, _ = make_product()
    img = ProductImage(producto=product)
    img.imagen.save("../../etc/mi foto.PNG", SimpleUploadedFile("x.png", png_bytes("PNG")))
    assert img.imagen.name.startswith("productos/") and ".." not in img.imagen.name and "mi foto" not in img.imagen.name


# --- Acciones del admin ------------------------------------------------------

def test_publicar_exige_precio_de_venta(client, admin_role):
    product, _ = make_product(estado=Product.Estado.BORRADOR, precio=None)
    client.force_login(admin_role)
    client.post(reverse("admin:catalog_product_changelist"), {"action": "publicar", "_selected_action": [product.pk]})
    product.refresh_from_db()
    assert product.estado == Product.Estado.BORRADOR
    Product.objects.filter(pk=product.pk).update(precio_venta_pen=120)
    client.post(reverse("admin:catalog_product_changelist"), {"action": "publicar", "_selected_action": [product.pk]})
    product.refresh_from_db()
    assert product.estado == Product.Estado.PUBLICADO
    assert AuditLog.objects.filter(accion="accion", objeto_id=str(product.pk)).exists()


def test_ajuste_manual_de_stock_con_motivo(client, admin_role):
    _, (v,) = make_product(stock_units=1)
    client.force_login(admin_role)
    url = reverse("admin:catalog_productvariant_changelist")
    client.post(url, {"action": "ajustar_stock", "_selected_action": [v.pk], "apply": "1", "tipo": "entrada", "cantidad": 3, "motivo": "Llegó pedido"})
    v.refresh_from_db()
    assert v.stock_disponible == 4
    mov = InventoryMovement.objects.filter(variante=v).first()
    assert mov.tipo == "entrada" and mov.motivo == "Llegó pedido" and mov.usuario == admin_role


def test_ajuste_sin_motivo_no_se_aplica(client, admin_role):
    _, (v,) = make_product(stock_units=1)
    client.force_login(admin_role)
    client.post(reverse("admin:catalog_productvariant_changelist"), {"action": "ajustar_stock", "_selected_action": [v.pk], "apply": "1", "tipo": "ajuste", "cantidad": -1, "motivo": ""})
    v.refresh_from_db()
    assert v.stock_disponible == 1


def test_el_stock_no_es_editable_a_mano_en_el_admin(client, admin_role):
    _, (v,) = make_product(stock_units=1)
    client.force_login(admin_role)
    html = client.get(reverse("admin:catalog_productvariant_change", args=[v.pk])).content.decode()
    assert 'name="stock_disponible"' not in html


def test_seed_carga_la_oferta_2_por_90_del_splash_clasica():
    call_command("seed_inventory", dir=str(SEED), verbosity=0)
    splash = Product.objects.get(slug="splash-clasica")
    assert (splash.oferta_cantidad, splash.oferta_precio) == (2, 90)
    assert not Product.objects.exclude(slug="splash-clasica").exclude(oferta_cantidad=None).exists()
