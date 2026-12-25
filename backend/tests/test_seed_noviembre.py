"""Seed del catálogo de noviembre: categorías y marcas nuevas; lo confirmado por la tía sale publicado y lo demás queda en borrador."""
from pathlib import Path

import pytest
from django.conf import settings
from django.core.management import call_command

from apps.catalog.models import Brand, Category, Product, ProductImage, ProductVariant

pytestmark = pytest.mark.django_db

SEED = Path(settings.BASE_DIR).parent / "seed"
CATEGORIAS_EN_ORDEN = [
    "Bolsos", "Mochilas", "Polos", "Conjuntos y polerones", "Pantalones y joggers", "Vestidos y enterizos", "Ropa interior", "Ropa de baño",
    "Gorras", "Calzado", "Lentes de sol", "Relojes y accesorios", "Fragancias", "Cuidado personal", "Juguetes", "Hogar",
]


def seed():
    call_command("seed_inventory", dir=str(SEED), verbosity=0)


def test_el_seed_renombra_y_reordena_las_categorias_existentes():
    # Como estaban antes del catálogo de noviembre.
    Category.objects.create(slug="fragancias", nombre="Fragancias", orden=3)
    Category.objects.create(slug="cuidado-corporal", nombre="Cuidado corporal", orden=4)
    Category.objects.create(slug="relojes-accesorios", nombre="Relojes y accesorios", orden=5)
    seed()
    assert list(Category.objects.values_list("nombre", flat=True)) == CATEGORIAS_EN_ORDEN
    assert Category.objects.get(slug="cuidado-corporal").nombre == "Cuidado personal"


def test_el_seed_carga_las_marcas_nuevas():
    seed()
    nuevas = {
        "new-balance", "nike", "michael-kors", "calvin-klein", "looney-tunes", "tommy-hilfiger",
        "armani-exchange", "us-polo-assn", "nautica", "steve-madden", "truly", "clear-beauty",
    }
    assert nuevas <= set(Brand.objects.values_list("slug", flat=True))
    assert Brand.objects.get(slug="us-polo-assn").nombre == "U.S. Polo Assn."


# Quedaban en borrador sin precio; el 13 dic 2026 Jason avisó que ya se vendieron y se sacaron del catálogo.
VENDIDOS_13_DIC = {
    "gorra-new-balance-verde-olivo", "gorra-new-balance-negra", "gorra-nike-club-blanca", "polo-guess-negro-marmoleado",
    "pack-4-polos-us-polo-oscuros", "pack-3-boxers-nautica", "serum-facial-24k-niacinamida",
}


def test_los_vendidos_ya_no_se_cargan_ni_queda_nada_de_la_planilla_en_borrador():
    seed()
    assert not Product.objects.filter(slug__in=VENDIDOS_13_DIC).exists()
    assert not Product.objects.filter(notas_internas__startswith="Planilla n.º").exists()
    fotos = {f.stem for f in (SEED / "images").iterdir()}
    assert not fotos & VENDIDOS_13_DIC


def test_lo_confirmado_por_la_tia_sale_publicado_con_precio_stock_y_foto(api):
    seed()
    confirmados = Product.objects.filter(notas_internas__startswith="Confirmado por la tía")
    # El polo camel y la polera Armani se completaron el 9 dic con el precio y la talla del nombre de su foto.
    assert dict(confirmados.filter(slug__in=["polo-calvin-klein-camel", "polera-armani-exchange-crema"]).values_list("slug", "precio_venta_pen")) == {
        "polo-calvin-klein-camel": 110, "polera-armani-exchange-crema": 150,
    }
    assert ProductVariant.objects.get(producto__slug="polera-armani-exchange-crema").nombre == "M"
    # El polo Michael Kors ya se vendió: sigue en la tienda pero marcado como agotado.
    vendidos = {"polo-michael-kors-negro"}
    publicables = confirmados.exclude(slug__in=vendidos)
    assert not publicables.exclude(estado=Product.Estado.PUBLICADO).exists()
    assert not publicables.filter(precio_venta_pen=None).exists()
    for p in publicables.prefetch_related("variantes", "imagenes"):
        assert p.imagenes.all(), p.slug
        assert all(v.stock_disponible >= 1 for v in p.variantes.all()), p.slug
    vitrina = {p["slug"] for p in api.get("/api/v1/products/?page_size=200").json()["results"]}
    assert set(publicables.values_list("slug", flat=True)) <= vitrina
    agotado = next(p for p in api.get("/api/v1/products/?page_size=200").json()["results"] if p["slug"] == "polo-michael-kors-negro")
    assert agotado["agotado"] is True


def test_el_seed_asigna_publico_variantes_y_fotos_segun_la_lista():
    seed()
    publico = dict(Product.objects.values_list("slug", "publico"))
    assert publico["polo-tommy-blanco-franja-azul-roja"] == "hombre"
    assert publico["gorra-new-balance-azul-marino"] == "unisex"
    assert publico["vestido-guess-tejido-rayas"] == "mujer"
    assert publico["polo-tommy-hilfiger-negro-letras"] == "mujer"  # la tía lo indicó «dama»
    assert publico["bolso-corazon-rosado"] == "mujer"  # los productos anteriores quedan como "mujer"

    def variantes(slug):
        return list(ProductVariant.objects.filter(producto__slug=slug).order_by("id").values_list("nombre", "atributo"))

    assert variantes("polo-camisero-tommy-rayas-azul") == [("XL", "talla")]
    assert variantes("polo-michael-kors-negro") == [("L", "talla")]
    assert variantes("conjunto-calvin-klein-negro-gris") == [("L (14-16 años)", "talla")]
    assert variantes("conjunto-calvin-klein-gris-claro") == [("M (10-12 años)", "talla")]
    assert variantes("sandalias-calvin-klein-negras") == [("38 (8)", "talla")]
    assert variantes("gorra-new-balance-azul-marino") == [("Única", "unico")]
    stock = dict(ProductVariant.objects.filter(producto__slug="set-reloj-aeropostale-plateado").values_list("nombre", "stock_disponible"))
    assert stock == {"Única": 2}  # la lista trae dos sets iguales
    assert Product.objects.get(slug="toalla-nanette-lepore-bordo").marca.slug == "nanette-lepore"

    def fotos(slug):
        return ProductImage.objects.filter(producto__slug=slug).count()

    assert fotos("bolso-tommy-baguette-gamuza") == 3
    assert fotos("polo-michael-kors-negro") == 2  # delante y atrás (vendido: se ve como agotado)
    assert fotos("conjunto-calvin-klein-negro-gris") == 4  # conjunto, buzo de frente, espalda y detalle
    assert fotos("conjunto-juicy-top-short-negro") == 2  # top y short + bata
    assert list(ProductImage.objects.filter(producto__slug="polera-armani-exchange-crema").values_list("orden", flat=True)) == [0, 1]
    # Las filas por confirmar con la administradora no duplican productos ni dejan el borrador fusionado.
    assert not Product.objects.filter(slug="prenda-juicy-animal-print").exists()
    assert not Product.objects.filter(slug="set-reloj-aeropostale-rosado", notas_internas__startswith="Planilla").exists()


def test_el_seed_es_idempotente_y_no_pisa_lo_editado_en_el_admin():
    seed()
    imagenes = ProductImage.objects.count()
    Product.objects.filter(slug="gorra-new-balance-azul-marino").update(publico="hombre", nombre="Gorra azul editada")
    seed()
    gorra = Product.objects.get(slug="gorra-new-balance-azul-marino")
    assert (gorra.publico, gorra.nombre) == ("hombre", "Gorra azul editada")
    assert ProductImage.objects.count() == imagenes
    assert Category.objects.count() == len(CATEGORIAS_EN_ORDEN)


def test_los_productos_nuevos_del_9_dic_traen_foto_y_precio_y_salen_publicados(api):
    seed()
    nuevos = Product.objects.filter(notas_internas__contains="9 dic 2026").exclude(
        slug__in=["polo-calvin-klein-camel", "polera-armani-exchange-crema"]
    )
    assert nuevos.count() == 23
    assert not [p.slug for p in nuevos.prefetch_related("imagenes") if not p.imagenes.all()]
    assert not nuevos.filter(precio_venta_pen=None).exists()
    assert not nuevos.exclude(estado=Product.Estado.PUBLICADO).exists()
    assert Product.objects.get(slug="bolso-gap-rojo").marca.nombre == "GAP"
    assert list(ProductVariant.objects.filter(producto__slug="babydoll-jessica-simpson-rosado").order_by("id").values_list("nombre", flat=True)) == ["M", "L"]
    vitrina = {p["slug"] for p in api.get("/api/v1/products/?page_size=200").json()["results"]}
    assert {"gorra-tommy-hilfiger-camel", "bolso-gap-rojo", "polo-tommy-guinda-franja-azul-blanca"} <= vitrina
    # Polos Tommy del mismo modelo: S/ 110 el de rayas, el blanco y el guinda con franjas.
    for slug in ("polo-tommy-rayas-azul-marino-blanco", "polo-tommy-blanco-franja-azul-roja", "polo-tommy-guinda-franja-azul-blanca"):
        assert Product.objects.get(slug=slug).precio_venta_pen == 110, slug
    # El azul marino con franjas se queda en S/ 120, como decía el nombre de su foto (confirmado el 9 dic).
    assert Product.objects.get(slug="polo-tommy-azul-marino-franja-blanca-roja").precio_venta_pen == 120
    # Bolsos GAP: S/ 110 los de color entero y S/ 120 los que tienen diseño (cuadros o lunares).
    precios = dict(Product.objects.filter(slug__startswith="bolso-gap-").values_list("slug", "precio_venta_pen"))
    assert {s for s, v in precios.items() if v == 120} == {"bolso-gap-cuadros-blanco-negro", "bolso-gap-azul-marino-lunares", "bolso-gap-rojo-lunares"}
    assert {s for s, v in precios.items() if v == 110} == {"bolso-gap-crema-logo-negro", "bolso-gap-rojo", "bolso-gap-fucsia-logo-blanco"}
    assert Product.objects.get(slug="sandalias-calvin-klein-jeans-negras").precio_venta_pen == 120
    assert Product.objects.get(slug="sandalias-calvin-klein-negras").precio_venta_pen == 130


def test_los_productos_nuevos_del_13_dic_salen_con_foto_de_frente_y_espalda(api):
    seed()
    nuevos = Product.objects.filter(notas_internas__contains="13 dic 2026", orden__gte=92)
    assert nuevos.count() == 29  # 28 del primer lote y el vestido polo azul marino
    assert not nuevos.exclude(estado=Product.Estado.PUBLICADO).exists()
    assert not nuevos.filter(precio_venta_pen=None).exists()
    for p in nuevos.prefetch_related("variantes", "imagenes"):
        assert p.imagenes.all(), p.slug
        assert all(v.stock_disponible >= 1 for v in p.variantes.all()), p.slug
    # Frente (principal) y espalda o de lado: <slug>.jpg y <slug>-2.jpg.
    assert ProductImage.objects.filter(producto__slug="bikini-crochet-naranja").count() == 2
    assert ProductImage.objects.filter(producto__slug="lentes-guess-mascara-azul").count() == 2
    # «S y M» es una de cada talla; el enterizo celeste trae dos en talla S.
    tallas = dict(ProductVariant.objects.filter(producto__slug="vestido-polo-us-polo-negro").values_list("nombre", "stock_disponible"))
    assert tallas == {"S": 1, "M": 1}
    assert ProductVariant.objects.get(producto__slug="enterizo-jean-guess-largo-celeste").stock_disponible == 2
    assert Product.objects.filter(categoria__slug="ropa-de-bano").count() == 9
    assert set(Product.objects.filter(categoria__slug="ropa-de-bano").values_list("precio_venta_pen", flat=True)) == {40}
    # Toda la ropa de baño de S/ 40 es talla S (Jason, 13 dic 2026).
    assert set(ProductVariant.objects.filter(producto__categoria__slug="ropa-de-bano").values_list("nombre", "atributo")) == {("S", "talla")}
    # Las fotos nuevas de los vestidos ya no traen cartera, así que la ficha no la menciona.
    assert not Product.objects.filter(descripcion__icontains="cartera de la foto").exists()
    azul = Product.objects.get(slug="vestido-polo-ralph-lauren-azul-marino")
    assert (azul.marca.slug, azul.precio_venta_pen) == ("ralph-lauren", 160)
    assert dict(azul.variantes.values_list("nombre", "stock_disponible")) == {"S": 1, "M": 1}
    assert Product.objects.filter(categoria__slug="lentes-de-sol").count() == 4
    vitrina = {p["slug"] for p in api.get("/api/v1/products/?page_size=200").json()["results"]}
    assert set(nuevos.values_list("slug", flat=True)) <= vitrina


def test_los_productos_nuevos_del_21_dic_salen_publicados_con_foto_talla_y_stock(api):
    seed()
    nuevos = Product.objects.filter(notas_internas__contains="21 dic 2026")
    assert nuevos.count() == 39
    assert not nuevos.exclude(estado=Product.Estado.PUBLICADO).exists()
    for p in nuevos.prefetch_related("variantes", "imagenes"):
        assert p.imagenes.all(), p.slug
        assert all(v.stock_disponible >= 1 for v in p.variantes.all()), p.slug
    # «Hay 2 unidades» en el nombre de la foto.
    assert ProductVariant.objects.get(producto__slug="gorra-calvin-klein-jean-oscuro").stock_disponible == 2
    assert Product.objects.filter(categoria__slug="mochilas").count() == 2
    tallas = dict(ProductVariant.objects.filter(producto__slug="polo-calvin-klein-blanco-monograma-gris").values_list("nombre", "stock_disponible"))
    assert tallas == {"S": 1, "M": 1, "L": 1}
    vitrina = {p["slug"] for p in api.get("/api/v1/products/?page_size=200").json()["results"]}
    assert set(nuevos.values_list("slug", flat=True)) <= vitrina
