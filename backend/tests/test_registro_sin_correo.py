"""Registro sin correo configurado: la tienda no ofrece crear cuenta con contraseña y nunca responde 503 por eso."""
import io

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from rest_framework.test import APIClient

from apps.accounts.checks import cuentas_config_check
from apps.accounts.emails import correo_configurado, registro_con_correo_disponible
from apps.accounts.models import Consent, Customer
from tests.test_sesiones_y_correo import REGISTRO, login_api, registrar

pytestmark = pytest.mark.django_db
User = get_user_model()

PUBLIC = "/api/v1/store-settings/public/"
SMTP = "django.core.mail.backends.smtp.EmailBackend"


@pytest.fixture
def sin_correo(settings):
    """Producción sin SMTP: backend smtp y EMAIL_HOST vacío, con la verificación activa (por defecto)."""
    settings.EMAIL_BACKEND = SMTP
    settings.EMAIL_HOST = ""
    settings.ACCOUNT_EMAIL_VERIFICATION = True
    return settings


def ids(issues):
    return [i.id for i in issues]


# --- ¿Hay correo? -----------------------------------------------------------------------------------

@pytest.mark.parametrize(("backend", "host", "esperado"), [
    (SMTP, "", False),
    (SMTP, "   ", False),
    (SMTP, "smtp.ejemplo.pe", True),
    ("django.core.mail.backends.console.EmailBackend", "", True),  # desarrollo: el correo sale en el log
    ("django.core.mail.backends.locmem.EmailBackend", "", True),  # tests
    ("django.core.mail.backends.dummy.EmailBackend", "smtp.ejemplo.pe", False),  # no entrega nada
])
def test_correo_configurado(settings, backend, host, esperado):
    settings.EMAIL_BACKEND = backend
    settings.EMAIL_HOST = host
    assert correo_configurado() is esperado


def test_sin_verificacion_el_registro_no_necesita_correo(sin_correo):
    sin_correo.ACCOUNT_EMAIL_VERIFICATION = False
    assert registro_con_correo_disponible() is True


# --- Configuración pública ---------------------------------------------------------------------------

def test_la_configuracion_publica_dice_si_hay_registro_con_correo(api, sin_correo):
    assert api.get(PUBLIC).json()["registro_con_correo"] is False
    sin_correo.EMAIL_HOST = "smtp.ejemplo.pe"
    assert api.get(PUBLIC).json()["registro_con_correo"] is True
    sin_correo.EMAIL_HOST = ""
    sin_correo.ACCOUNT_EMAIL_VERIFICATION = False
    assert api.get(PUBLIC).json()["registro_con_correo"] is True


def test_en_desarrollo_y_tests_el_registro_esta_disponible(api):
    assert api.get(PUBLIC).json()["registro_con_correo"] is True


# --- Endpoint de registro ----------------------------------------------------------------------------

def test_sin_correo_el_registro_responde_claro_sin_crear_nada(api, sin_correo, mailoutbox):
    r = registrar(api)
    assert r.status_code == 403  # nunca 503: no es una caída, es que no se ofrece
    data = r.json()
    assert data["registro_no_disponible"] is True
    assert "comprar sin cuenta" in data["detail"]
    assert not User.objects.exists() and not Customer.objects.exists() and not Consent.objects.exists()
    assert len(mailoutbox) == 0
    assert api.get("/api/v1/auth/session/").json()["authenticated"] is False


def test_sin_correo_el_honeypot_recibe_la_misma_respuesta(api, sin_correo):
    real = registrar(api)
    bot = APIClient().post("/api/v1/auth/register/", {**REGISTRO, "sitio_web": "spam"}, format="json")
    assert bot.status_code == real.status_code == 403
    assert bot.json() == real.json()
    assert not User.objects.exists()


def test_al_configurar_el_correo_el_registro_vuelve(api, sin_correo, mailoutbox):
    assert registrar(api).status_code == 403
    sin_correo.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    r = registrar(api)
    assert r.status_code == 201 and r.json()["verificacion_pendiente"] is True
    assert len(mailoutbox) == 1


def test_sin_correo_las_clientas_que_ya_tienen_cuenta_siguen_ingresando(api, sin_correo, customer_user):
    assert login_api(api, customer_user.email).status_code == 200
    assert api.get("/api/v1/me/").status_code == 200


# --- Aviso al arrancar ---------------------------------------------------------------------------------

def test_aviso_al_arrancar_si_la_verificacion_esta_activa_sin_correo(sin_correo):
    assert ids(cuentas_config_check()) == ["accounts.W001"]
    err = io.StringIO()
    call_command("check", stderr=err)  # es un aviso, no un error: la tienda arranca igual
    assert "accounts.W001" in err.getvalue()


def test_sin_aviso_con_correo_o_sin_verificacion(sin_correo):
    sin_correo.EMAIL_HOST = "smtp.ejemplo.pe"
    assert cuentas_config_check() == []
    sin_correo.EMAIL_HOST = ""
    sin_correo.ACCOUNT_EMAIL_VERIFICATION = False
    assert cuentas_config_check() == []
