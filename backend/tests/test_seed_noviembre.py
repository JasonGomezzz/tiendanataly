"""Seed del catálogo de noviembre: categorías y marcas nuevas; lo confirmado por la tía sale publicado y lo demás queda en borrador."""
from pathlib import Path

import pytest
from django.conf import settings
from django.core.management import call_command

from apps.catalog.models import Brand, Category, Product, ProductImage, ProductVariant

pytestmark = pytest.mark.django_db

SEED = Path(settings.BASE_DIR).parent / "seed"
CATEGORIAS_EN_ORDEN = [
    "Bolsos", "Polos", "Conjuntos y polerones", "Vestidos", "Ropa interior",
    "Gorras", "Calzado", "Relojes y accesorios", "Fragancias", "Cuidado personal", "Hogar",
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


PENDIENTES = {
    "gorra-new-balance-verde-olivo", "gorra-new-balance-negra", "gorra-nike-club-blanca", "polo-guess-negro-marmoleado",
    "pack-4-polos-us-polo-oscuros", "pack-3-boxers-nautica", "serum-facial-24k-niacinamida",
}


def test_lo_que_la_tia_no_confirmo_sigue_en_borrador_sin_precio_ni_stock(api):
    seed()
    pendientes = Product.objects.filter(notas_internas__startswith="Planilla n.º")
    assert set(pendientes.values_list("slug", flat=True)) == PENDIENTES
    assert not pendientes.exclude(estado=Product.Estado.BORRADOR).exists()
    assert not pendientes.exclude(precio_venta_pen=None).exists()
    assert not ProductVariant.objects.filter(producto__in=pendientes, stock_disponible__gt=0).exists()
    assert not [p.slug for p in pendientes.prefetch_related("imagenes") if not p.imagenes.all()]
    # Nada pendiente aparece en la tienda.
    vitrina = {p["slug"] for p in api.get("/api/v1/products/?page_size=200").json()["results"]}
    assert not vitrina & PENDIENTES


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
    assert publico["pack-3-boxers-nautica"] == "hombre"
    assert publico["gorra-nike-club-blanca"] == "unisex"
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
    assert variantes("gorra-new-balance-negra") == [("Única", "unico")]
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
    Product.objects.filter(slug="gorra-nike-club-blanca").update(publico="hombre", nombre="Gorra blanca editada")
    seed()
    gorra = Product.objects.get(slug="gorra-nike-club-blanca")
    assert (gorra.publico, gorra.nombre) == ("hombre", "Gorra blanca editada")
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
