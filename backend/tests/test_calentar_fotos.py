"""Fotos listas de antemano: el worker pide a Next cada versión de cada foto (apps/integrations/fotos.py)."""
import io
import re
import urllib.error

import pytest
from django.conf import settings
from django.core.management import call_command

from apps.catalog.models import Product, ProductImage
from apps.integrations import fotos, tasks
from tests.factories import make_product

FOTO = "/media/productos/abc.jpg"


class Respuesta:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return b"imagen"


@pytest.fixture
def pedidos(monkeypatch):
    """Next simulado: anota (URL, Accept) de cada pedido y responde una imagen."""
    vistos = []

    def falso(req, timeout):
        vistos.append((req.full_url, req.get_header("Accept")))
        return Respuesta()

    monkeypatch.setattr(fotos.urllib.request, "urlopen", falso)
    return vistos


@pytest.fixture
def encoladas(monkeypatch):
    vistas = []
    monkeypatch.setattr(tasks.calentar_fotos, "delay", lambda rutas: vistas.append(rutas))
    return vistas


def test_pide_cada_ancho_en_avif_y_en_webp(settings, pedidos):
    settings.FRONTEND_URL = "http://frontend:3000/"

    r = fotos.calentar([FOTO])

    assert r["fotos"] == 1 and r["fallas"] == 0
    assert r["versiones"] == len(settings.FOTOS_ANCHOS) * 2 == len(pedidos)
    assert pedidos[0] == ("http://frontend:3000/_next/image?url=%2Fmedia%2Fproductos%2Fabc.jpg&w=384&q=75", "image/avif,image/*;q=0.8")
    assert pedidos[1][1] == "image/webp,image/*;q=0.8"
    assert [int(re.search(r"&w=(\d+)", url).group(1)) for url, _ in pedidos[::2]] == settings.FOTOS_ANCHOS


def test_una_version_que_falla_no_corta_las_demas(monkeypatch, caplog):
    def falso(req, timeout):
        if "&w=640&" in req.full_url:
            raise urllib.error.HTTPError(req.full_url, 400, "Bad Request", {}, None)
        if "&w=1600&" in req.full_url:
            raise TimeoutError("timed out")
        return Respuesta()

    monkeypatch.setattr(fotos.urllib.request, "urlopen", falso)

    r = fotos.calentar([FOTO])

    assert r["fallas"] == 4
    assert r["versiones"] == len(settings.FOTOS_ANCHOS) * 2 - 4
    assert "HTTPError 400" in caplog.text and "TimeoutError" in caplog.text


@pytest.mark.django_db
def test_una_foto_nueva_queda_en_cola_al_confirmar_el_guardado(settings, encoladas, django_capture_on_commit_callbacks):
    settings.FOTOS_PRECALENTAR = True
    product, _ = make_product()

    with django_capture_on_commit_callbacks(execute=True):
        ProductImage.objects.create(producto=product, imagen="productos/bolso.jpg")

    assert encoladas == [["/media/productos/bolso.jpg"]]


@pytest.mark.django_db
def test_apagado_no_pide_nada(settings, encoladas, django_capture_on_commit_callbacks):
    settings.FOTOS_PRECALENTAR = False
    product, _ = make_product()

    with django_capture_on_commit_callbacks(execute=True):
        ProductImage.objects.create(producto=product, imagen="productos/bolso.jpg")

    assert encoladas == []


@pytest.mark.django_db
def test_el_comando_deja_en_cola_una_tarea_por_producto_visible(encoladas):
    publicado, _ = make_product()
    agotado, _ = make_product(estado=Product.Estado.AGOTADO, stock_units=0)
    borrador, _ = make_product(estado=Product.Estado.BORRADOR)
    ProductImage.objects.create(producto=publicado, imagen="productos/p2.jpg", orden=1)
    ProductImage.objects.create(producto=publicado, imagen="productos/p1.jpg", orden=0)
    ProductImage.objects.create(producto=agotado, imagen="productos/a.jpg")
    ProductImage.objects.create(producto=borrador, imagen="productos/b.jpg")
    out = io.StringIO()

    call_command("calentar_fotos", "--en-cola", stdout=out)

    assert encoladas == [["/media/productos/p1.jpg", "/media/productos/p2.jpg"], ["/media/productos/a.jpg"]]
    assert "Fotos en cola para el worker: 3 (productos: 2)" in out.getvalue()

    encoladas.clear()
    call_command("calentar_fotos", "--en-cola", "--todas", stdout=io.StringIO())
    assert ["/media/productos/b.jpg"] in encoladas


@pytest.mark.django_db
def test_el_comando_directo_pide_todo_y_resume(pedidos):
    product, _ = make_product()
    ProductImage.objects.create(producto=product, imagen="productos/p1.jpg")
    out = io.StringIO()

    call_command("calentar_fotos", stdout=out)

    assert len(pedidos) == len(settings.FOTOS_ANCHOS) * 2
    assert f"versiones listas: {len(pedidos)} · fallas: 0" in out.getvalue()


def test_los_anchos_coinciden_con_next_config():
    """Si alguien cambia images.deviceSizes en el frontend, el worker debe pedir los mismos anchos."""
    config = settings.BASE_DIR.parent / "frontend" / "next.config.ts"
    if not config.exists():
        pytest.skip("Sin la carpeta frontend al lado (los tests corren dentro del contenedor del backend).")
    texto = config.read_text(encoding="utf-8")
    device_sizes = {int(n) for n in re.search(r"deviceSizes:\s*\[([\d,\s]+)\]", texto).group(1).split(",")}
    qualities = {int(n) for n in re.search(r"qualities:\s*\[([\d,\s]+)\]", texto).group(1).split(",")}

    # 384 es de images.imageSizes (el valor por defecto de Next): lo piden las tarjetas en celulares de 2x.
    assert set(settings.FOTOS_ANCHOS) == device_sizes | {384}
    assert settings.FOTOS_CALIDAD in qualities
