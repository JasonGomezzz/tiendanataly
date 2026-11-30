"""IP real de la visitante en las peticiones del SSR de Next (apps/core/ip.py).

Next llama a Django directo (sin Caddy): todas sus peticiones llegan con la IP de su contenedor. Con el secreto
INTERNAL_API_SECRET manda la IP de la visitante en X-Visitor-Ip; sin el secreto correcto, esa cabecera no vale nada.
"""

import pytest
from axes.models import AccessAttempt

from apps.core.ip import client_ip, es_servidor_next_sin_visitante, secreto_interno_check
from tests.factories import PASSWORD

pytestmark = pytest.mark.django_db

SECRETO = "secreto-interno-de-prueba-0123456789abcdef"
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
