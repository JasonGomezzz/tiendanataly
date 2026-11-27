"""Catálogo para mujer y hombre: público del producto en la API pública y en el panel."""
import pytest

from apps.catalog.models import Brand, Category, Product
from tests.factories import make_product

pytestmark = pytest.mark.django_db

MUJER, HOMBRE, UNISEX = Product.Publico.MUJER, Product.Publico.HOMBRE, Product.Publico.UNISEX


def slugs(api, qs=""):
    r = api.get(f"/api/v1/products/?{qs}")
    assert r.status_code == 200, r.content
    return sorted(p["slug"] for p in r.json()["results"])


def test_mujer_y_hombre_incluyen_lo_unisex(api):
    make_product(slug="vestido", publico=MUJER)
    make_product(slug="boxer", publico=HOMBRE)
    make_product(slug="gorra", publico=UNISEX)
    assert slugs(api) == ["boxer", "gorra", "vestido"]
    assert slugs(api, "publico=mujer") == ["gorra", "vestido"]
    assert slugs(api, "publico=hombre") == ["boxer", "gorra"]


def test_el_publico_se_combina_con_categoria_y_marca(api):
    polos = Category.objects.create(slug="polos", nombre="Polos")
    guess = Brand.objects.create(slug="guess", nombre="Guess")
    for slug, publico in (("polo-h", HOMBRE), ("polo-m", MUJER), ("polo-u", UNISEX)):
        product, _ = make_product(slug=slug, publico=publico)
        Product.objects.filter(pk=product.pk).update(categoria=polos)
    Product.objects.filter(slug="polo-u").update(marca=guess)
    make_product(slug="bolso-h", publico=HOMBRE)
    assert slugs(api, "publico=hombre&categoria=polos") == ["polo-h", "polo-u"]
    assert slugs(api, "publico=mujer&categoria=polos&marca=guess") == ["polo-u"]
    assert slugs(api, "publico=hombre&categoria=bolsos") == ["bolso-h"]


def test_un_publico_desconocido_se_rechaza(api):
    make_product(slug="gorra", publico=UNISEX)
    assert api.get("/api/v1/products/?publico=nino").status_code == 400
    assert api.get("/api/v1/products/?publico=unisex").status_code == 400


def test_la_api_publica_expone_el_publico(api):
    make_product(slug="gorra", publico=UNISEX)
    assert api.get("/api/v1/products/").json()["results"][0]["publico"] == "unisex"
    assert api.get("/api/v1/products/gorra/").json()["publico"] == "unisex"


def test_los_borradores_no_salen_aunque_se_filtre_por_publico(api):
    make_product(slug="visible-h", publico=HOMBRE)
    make_product(slug="borrador-h", publico=HOMBRE, estado=Product.Estado.BORRADOR)
    make_product(slug="borrador-u", publico=UNISEX, estado=Product.Estado.BORRADOR, precio=None)
    assert slugs(api, "publico=hombre") == ["visible-h"]
    assert slugs(api, "publico=mujer") == []
    assert api.get("/api/v1/products/borrador-h/").status_code == 404


def test_el_panel_crea_y_edita_el_publico(api, admin_role):
    api.force_authenticate(admin_role)
    brand = Brand.objects.create(slug="nb", nombre="New Balance")
    cat = Category.objects.create(slug="gorras", nombre="Gorras")
    r = api.post("/api/v1/admin/products/", {"nombre": "Gorra", "marca": brand.pk, "categoria": cat.pk, "publico": "unisex"}, format="json")
    assert r.status_code == 201, r.json()
    pid = r.json()["id"]
    assert r.json()["publico"] == "unisex"
    assert api.patch(f"/api/v1/admin/products/{pid}/", {"publico": "hombre"}, format="json").json()["publico"] == "hombre"
    assert api.patch(f"/api/v1/admin/products/{pid}/", {"publico": "nino"}, format="json").status_code == 400
    sin_publico = api.post("/api/v1/admin/products/", {"nombre": "Bolso", "marca": brand.pk, "categoria": cat.pk}, format="json").json()
    assert sin_publico["publico"] == "mujer"
    meta = api.get("/api/v1/admin/meta/").json()
    assert [p["value"] for p in meta["publicos"]] == ["mujer", "hombre", "unisex"]
