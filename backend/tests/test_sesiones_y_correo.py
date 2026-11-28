"""Sesión corta del panel, recuperación de contraseña y verificación del correo de las clientas."""
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone

import pytest
from django.contrib.sessions.models import Session
from django.test import Client
from django.utils import timezone
from django_otp.oath import TOTP
from django_otp.plugins.otp_totp.models import TOTPDevice

from tests.factories import PASSWORD

pytestmark = pytest.mark.django_db

DOCE_HORAS = 12 * 60 * 60
CATORCE_DIAS = 14 * 24 * 60 * 60


def totp_token(device):
    return str(TOTP(device.bin_key, device.step, device.t0, device.digits, device.drift).token()).zfill(device.digits)


def login_api(api, email, **extra):
    return api.post("/api/v1/auth/login/", {"email": email, "password": PASSWORD, **extra}, format="json")


def login_staff_api(api, user):
    device = TOTPDevice.objects.create(user=user, name="tel", confirmed=True)
    return login_api(api, user.email, otp_token=totp_token(device))


def mas_tarde(monkeypatch, segundos):
    """Adelanta el reloj de Django (el que usa la base para saber si una sesión venció)."""
    futuro = datetime.now(dt_timezone.utc) + timedelta(seconds=segundos)
    monkeypatch.setattr("django.utils.timezone.now", lambda: futuro)


def vence_en(response):
    return int(response.cookies["sessionid"]["max-age"])


# --- Sesión del panel: 12 h para is_staff, 14 días para clientas ----------------------------------

def test_la_sesion_del_panel_por_api_vence_a_las_12_horas(api, admin_role, monkeypatch):
    r = login_staff_api(api, admin_role)
    assert r.status_code == 200
    assert DOCE_HORAS - 60 <= vence_en(r) <= DOCE_HORAS
    session = Session.objects.get()
    assert session.expire_date <= timezone.now() + timedelta(seconds=DOCE_HORAS)
    assert api.get("/api/v1/admin/me/").status_code == 200

    mas_tarde(monkeypatch, DOCE_HORAS - 120)
    assert api.get("/api/v1/admin/me/").status_code == 200
    mas_tarde(monkeypatch, DOCE_HORAS + 60)
    assert api.get("/api/v1/admin/me/").status_code in (401, 403)


def test_la_sesion_del_admin_de_django_tambien_vence_a_las_12_horas(admin_role, settings):
    client = Client()
    r = client.post(f"/{settings.ADMIN_URL_PATH}login/", {"username": admin_role.username, "password": PASSWORD})
    assert r.status_code == 302
    assert DOCE_HORAS - 60 <= vence_en(r) <= DOCE_HORAS
    assert DOCE_HORAS - 60 <= client.session.get_expiry_age() <= DOCE_HORAS


def test_usar_el_panel_no_alarga_la_sesion(api, admin_role, monkeypatch):
    login_staff_api(api, admin_role)
    vence = Session.objects.get().expire_date
    mas_tarde(monkeypatch, 6 * 60 * 60)
    session = api.session
    session["visto"] = True
    session.save()  # cualquier cambio posterior guarda la sesión: el vencimiento no se corre
    assert Session.objects.get().expire_date == vence


def test_la_duracion_del_panel_es_configurable(api, staff_role, settings):
    settings.STAFF_SESSION_SECONDS = 3600
    r = login_staff_api(api, staff_role)
    assert 3600 - 60 <= vence_en(r) <= 3600


def test_las_clientas_siguen_con_14_dias(api, customer_user, monkeypatch):
    r = login_api(api, customer_user.email)
    assert r.status_code == 200
    assert vence_en(r) == CATORCE_DIAS
    mas_tarde(monkeypatch, DOCE_HORAS + 60)
    assert api.get("/api/v1/me/").status_code == 200
