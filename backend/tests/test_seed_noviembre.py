"""Seed del catálogo de noviembre: categorías y marcas nuevas, 48 productos en borrador con sus fotos."""
from pathlib import Path

import pytest
from django.conf import settings
from django.core.management import call_command

from apps.catalog.models import Brand, Category, Product, ProductImage, ProductVariant

pytestmark = pytest.mark.django_db

SEED = Path(settings.BASE_DIR).parent / "seed"
CATEGORIAS_EN_ORDEN = [
    "Bolsos", "Mochilas", "Polos", "Conjuntos y polerones", "Vestidos", "Ropa interior",
    "Gorras", "Calzado", "Relojes y accesorios", "Fragancias", "Cuidado personal",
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


def test_el_catalogo_de_noviembre_entra_en_borrador_sin_precio_ni_stock(api):
    seed()
    nuevos = Product.objects.filter(notas_internas__startswith="Planilla n.º")
    assert nuevos.count() == 48
    assert not nuevos.exclude(estado=Product.Estado.BORRADOR).exists()
    assert not nuevos.exclude(precio_venta_pen=None).exists()
    assert not ProductVariant.objects.filter(producto__in=nuevos, stock_disponible__gt=0).exists()
    assert not [p.slug for p in nuevos.prefetch_related("imagenes") if not p.imagenes.all()]
    # Nada del catálogo nuevo aparece en la tienda mientras sea borrador.
    vitrina = {p["slug"] for p in api.get("/api/v1/products/?page_size=200").json()["results"]}
    assert not vitrina & set(nuevos.values_list("slug", flat=True))


def test_el_seed_asigna_publico_variantes_y_fotos_segun_la_lista():
    seed()
    publico = dict(Product.objects.values_list("slug", "publico"))
    assert publico["pack-3-boxers-nautica"] == "hombre"
    assert publico["gorra-nike-club-blanca"] == "unisex"
    assert publico["vestido-guess-tejido-rayas"] == "mujer"
    assert publico["bolso-corazon-rojo"] == "mujer"  # los productos anteriores quedan como "mujer"

    def variantes(slug):
        return list(ProductVariant.objects.filter(producto__slug=slug).values_list("nombre", "atributo"))

    assert variantes("polo-camisero-tommy-rayas-azul") == [("XL", "talla")]
    assert variantes("polo-michael-kors-negro") == [("Talla por confirmar", "talla")]
    assert variantes("gorra-new-balance-negra") == [("Única", "unico")]
    assert ProductImage.objects.filter(producto__slug="bolso-tommy-baguette-gamuza").count() == 3
    assert list(ProductImage.objects.filter(producto__slug="polera-armani-exchange-crema").values_list("orden", flat=True)) == [0, 1]
    # Las filas 49 a 51 de la lista (por confirmar con la administradora) no se cargan ni duplican productos.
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
