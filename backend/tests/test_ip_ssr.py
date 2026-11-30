"""IP real de la visitante en las peticiones del SSR de Next (apps/core/ip.py y apps/core/throttling.py).

Next llama a Django directo (sin Caddy): todas sus peticiones llegan con la IP de su contenedor. Con el secreto
INTERNAL_API_SECRET manda la IP de la visitante en X-Visitor-Ip; sin el secreto correcto, esa cabecera no vale nada.
"""

import secrets
import uuid

import pytest
from axes.models import AccessAttempt

from apps.core.ip import client_ip, es_servidor_next_sin_visitante, secreto_interno_check
from apps.catalog.models import Product
from apps.core.throttling import AnonThrottle, UserThrottle
from tests import factories
from tests.factories import PASSWORD

pytestmark = pytest.mark.django_db

# Se genera al correr los tests: un secreto escrito en el código lo marca gitleaks (y no debe parecer real).
SECRETO = secrets.token_urlsafe(32)
CONTENEDOR_NEXT = "172.18.0.5"


def _ssr(secreto=SECRETO, ip=None):
    """Cabeceras que pone el servidor de Next (frontend/src/lib/api.ts)."""
    headers = {"REMOTE_ADDR": CONTENEDOR_NEXT}
    if secreto is not None:
        headers["HTTP_X_INTERNAL_API_SECRET"] = secreto
    if ip is not None:
        headers["HTTP_X_VISITOR_IP"] = ip
    return headers


@pytest.mark.parametrize("detras_del_proxy", [True, False])
def test_con_el_secreto_correcto_se_usa_la_ip_de_la_visitante(rf, settings, detras_del_proxy):
    settings.INTERNAL_API_SECRET = SECRETO
    settings.BEHIND_PROXY = detras_del_proxy
    request = rf.get("/", **_ssr(ip="203.0.113.7"))
    assert client_ip(request) == "203.0.113.7"
    assert not es_servidor_next_sin_visitante(request)


@pytest.mark.parametrize(
    "configurado, enviado",
    [
        ("", None),  # sin secreto configurado: todo como antes
        ("", ""),
        ("", "cualquier-cosa"),
        (SECRETO, None),  # el cliente manda la IP pero no el secreto
        (SECRETO, ""),
        (SECRETO, "otro-secreto"),
        (SECRETO, SECRETO[:-1]),  # un prefijo no sirve
        (SECRETO, SECRETO + "x"),
        (SECRETO, SECRETO.upper()),
    ],
)
def test_con_el_secreto_ausente_o_incorrecto_se_ignora_la_ip_enviada(rf, settings, configurado, enviado):
    settings.INTERNAL_API_SECRET = configurado
    settings.BEHIND_PROXY = False
    request = rf.get("/", **_ssr(secreto=enviado, ip="203.0.113.7"))
    assert client_ip(request) == CONTENEDOR_NEXT
    assert not es_servidor_next_sin_visitante(request)


def test_detras_del_proxy_sin_secreto_sigue_mandando_la_ultima_ip_de_caddy(rf, settings):
    settings.INTERNAL_API_SECRET = SECRETO
    settings.BEHIND_PROXY = True
    # Un cliente que pasa por Caddy e intenta hacerse pasar por Next con un secreto inventado.
    request = rf.get(
        "/", HTTP_X_FORWARDED_FOR="1.2.3.4, 198.51.100.20", REMOTE_ADDR="10.0.0.2",
        HTTP_X_INTERNAL_API_SECRET="adivinado", HTTP_X_VISITOR_IP="203.0.113.7",
    )
    assert client_ip(request) == "198.51.100.20"


@pytest.mark.parametrize("enviada", ["", "no-es-una-ip", "203.0.113.7, 198.51.100.1", "999.1.1.1"])
def test_con_el_secreto_correcto_pero_sin_ip_valida_cuenta_como_el_servidor(rf, settings, enviada):
    settings.INTERNAL_API_SECRET = SECRETO
    settings.BEHIND_PROXY = True
    request = rf.get("/", **_ssr(ip=enviada))
    assert client_ip(request) == CONTENEDOR_NEXT
    assert es_servidor_next_sin_visitante(request)


def test_ipv4_escrita_como_ipv6_es_la_misma_visitante(rf, settings):
    settings.INTERNAL_API_SECRET = SECRETO
    assert client_ip(rf.get("/", **_ssr(ip="::ffff:203.0.113.7"))) == "203.0.113.7"
    assert client_ip(rf.get("/", **_ssr(ip="2001:db8::1"))) == "2001:db8::1"


# --- Límites de peticiones ----------------------------------------------------------

@pytest.fixture
def cupos(monkeypatch):
    def poner(anon="3/min", ssr="5/min"):
        rates = {"anon": anon, "ssr": ssr, "user": "1000/min"}
        monkeypatch.setattr(AnonThrottle, "THROTTLE_RATES", rates)
        monkeypatch.setattr(UserThrottle, "THROTTLE_RATES", rates)

    return poner


def _seguimiento(api, **headers):
    # Seguimiento de pedido: lo pide el SSR de Next en cada visita a /pedido/<token> (sin caché).
    return api.get(f"/api/v1/orders/track/{uuid.uuid4()}/", **headers).status_code


def test_el_limite_por_ip_separa_a_dos_visitantes_que_llegan_del_mismo_contenedor(api, settings, cupos):
    settings.INTERNAL_API_SECRET = SECRETO
    settings.BEHIND_PROXY = True
    cupos(anon="3/min")
    ana = [_seguimiento(api, **_ssr(ip="203.0.113.1")) for _ in range(4)]
    assert ana == [404, 404, 404, 429]  # se le acaba su cupo
    assert _seguimiento(api, **_ssr(ip="203.0.113.2")) == 404  # otra visitante tiene el suyo
    # Por Caddy (navegador) la misma visitante comparte el cupo que gastó por el SSR.
    assert _seguimiento(api, HTTP_X_FORWARDED_FOR="203.0.113.1", REMOTE_ADDR="10.0.0.2") == 429


def test_sin_el_secreto_todas_las_visitas_del_ssr_comparten_un_cupo(api, settings, cupos):
    """Así era antes (y sigue siendo sin INTERNAL_API_SECRET): por eso hace falta el secreto en producción."""
    settings.INTERNAL_API_SECRET = ""
    settings.BEHIND_PROXY = True
    cupos(anon="3/min")
    codes = [_seguimiento(api, **_ssr(secreto=None, ip=f"203.0.113.{i}")) for i in range(1, 5)]
    assert codes == [404, 404, 404, 429]


def test_el_servidor_sin_visitante_tiene_su_propio_cupo_y_no_es_ilimitado(api, settings, cupos):
    settings.INTERNAL_API_SECRET = SECRETO
    settings.BEHIND_PROXY = True
    cupos(anon="2/min", ssr="5/min")
    servidor = [api.get("/api/v1/categories/", **_ssr()).status_code for _ in range(6)]
    assert servidor == [200] * 5 + [429]  # más que una visitante, pero con tope
    # No le quitó cupo a las visitantes (ni a una con la IP de su contenedor).
    assert api.get("/api/v1/categories/", **_ssr(ip="203.0.113.1")).status_code == 200
    assert api.get("/api/v1/categories/", REMOTE_ADDR=CONTENEDOR_NEXT).status_code == 200


def test_las_busquedas_al_azar_de_una_visitante_no_agotan_el_cupo_del_servidor(api, settings, cupos):
    """Next manda la búsqueda y los filtros de /tienda sin caché y con la IP de la visitante (getProductsForVisitor):
    quien manda búsquedas al azar gasta solo su cupo, y el catálogo con caché sigue respondiendo para todas."""
    settings.INTERNAL_API_SECRET = SECRETO
    settings.BEHIND_PROXY = True
    cupos(anon="3/min", ssr="5/min")
    atacante = [api.get(f"/api/v1/products/?search=zz{i}", **_ssr(ip="203.0.113.66")).status_code for i in range(6)]
    assert atacante == [200, 200, 200, 429, 429, 429]
    assert api.get("/api/v1/products/", **_ssr()).status_code == 200  # el servidor (caché compartida) no se enteró
    assert api.get("/api/v1/products/?search=bolso", **_ssr(ip="203.0.113.67")).status_code == 200  # otra visitante


def test_el_listado_publicado_trae_justo_las_fichas_que_django_sirve(api):
    """La ficha de un slug que no está en /products/?page_size=200 responde 404 sin consultar a Django
    (isPublishedProduct en frontend/src/lib/api.ts): ese listado debe traer las mismas fichas que sirve el detalle."""
    factories.make_product(slug="bolso-publicado")
    factories.make_product(slug="bolso-agotado", estado=Product.Estado.AGOTADO, stock_units=0)
    factories.make_product(slug="bolso-borrador", estado=Product.Estado.BORRADOR)
    data = api.get("/api/v1/products/?page_size=200").json()
    listados = {p["slug"] for p in data["results"]}
    assert listados == {"bolso-publicado", "bolso-agotado"}
    assert data["count"] == len(data["results"])  # con más de 200, Next vuelve a preguntar a Django
    for slug in ("bolso-publicado", "bolso-agotado", "bolso-borrador", "no-existe"):
        assert (slug in listados) == (api.get(f"/api/v1/products/{slug}/").status_code == 200)


# --- Bloqueo por intentos fallidos (axes) -------------------------------------------

def _login(api, email, password, **headers):
    return api.post("/api/v1/auth/login/", {"email": email, "password": password}, format="json", **headers)


def test_axes_bloquea_por_la_ip_real_que_manda_next(api, customer_user, settings):
    settings.INTERNAL_API_SECRET = SECRETO
    settings.BEHIND_PROXY = True
    for _ in range(5):
        _login(api, customer_user.email, "mala-clave-1", **_ssr(ip="198.51.100.7"))
    assert AccessAttempt.objects.filter(ip_address="198.51.100.7").exists()
    assert not AccessAttempt.objects.filter(ip_address=CONTENEDOR_NEXT).exists()
    assert _login(api, customer_user.email, PASSWORD, **_ssr(ip="198.51.100.7")).status_code == 429
    # Otra visitante que llega por el mismo contenedor no queda bloqueada.
    assert _login(api, customer_user.email, PASSWORD, **_ssr(ip="198.51.100.55")).status_code == 200


def test_sin_el_secreto_un_atacante_no_bloquea_a_otra_ip_haciendose_pasar_por_next(api, customer_user, settings):
    settings.INTERNAL_API_SECRET = SECRETO
    settings.BEHIND_PROXY = True
    for _ in range(5):
        _login(api, customer_user.email, "mala-clave-1", **_ssr(secreto="adivinado", ip="198.51.100.9"))
    assert not AccessAttempt.objects.filter(ip_address="198.51.100.9").exists()
    assert _login(api, customer_user.email, PASSWORD, **_ssr(ip="198.51.100.9")).status_code == 200


# --- Configuración ----------------------------------------------------------------------

@pytest.mark.parametrize("secreto, avisa", [("", False), ("GENERA-UN-SECRETO-INTERNO", True), (SECRETO, False)])
def test_avisa_si_el_secreto_es_corto_o_el_de_ejemplo(settings, secreto, avisa):
    settings.INTERNAL_API_SECRET = secreto
    assert [w.id for w in secreto_interno_check()] == (["core.W001"] if avisa else [])
