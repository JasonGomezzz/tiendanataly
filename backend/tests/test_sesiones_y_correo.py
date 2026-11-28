"""Sesión corta del panel, recuperación de contraseña y verificación del correo de las clientas."""
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone

import pytest
from django.contrib.auth.tokens import default_token_generator
from django.contrib.sessions.models import Session
from django.test import Client
from django.utils import timezone
from django_otp.oath import TOTP
from django_otp.plugins.otp_totp.models import TOTPDevice
from rest_framework.test import APIClient

from apps.accounts.emails import duracion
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


# --- Recuperar contraseña: 1 h, un solo uso y cierra las demás sesiones ----------------------------

NUEVA = "Otra-Clave-Segura-99"


def pedir_enlace(api, mailoutbox, email="clienta1@example.com"):
    api.post("/api/v1/auth/password/reset/", {"email": email}, format="json")
    body = mailoutbox[-1].body
    uid = body.split("uid=")[1].split("&")[0]
    token = body.split("token=")[1].split()[0]
    return body, uid, token


def confirmar(api, uid, token, password=NUEVA):
    return api.post("/api/v1/auth/password/reset/confirm/", {"uid": uid, "token": token, "password": password}, format="json")


def enlace_de_hace(monkeypatch, api, mailoutbox, minutos):
    """Pide el enlace con el reloj del generador de tokens atrasado `minutos`."""
    with monkeypatch.context() as m:
        antes = datetime.now() - timedelta(minutes=minutos)
        m.setattr(default_token_generator, "_now", lambda: antes)
        _, uid, token = pedir_enlace(api, mailoutbox)
    return uid, token


@pytest.mark.parametrize(("segundos", "texto"), [
    (3600, "1 hora"), (7200, "2 horas"), (172800, "48 horas"), (5400, "1 hora y 30 minutos"), (900, "15 minutos"), (60, "1 minuto"),
])
def test_duracion_legible(segundos, texto):
    assert duracion(segundos) == texto


def test_el_correo_dice_cuanto_dura_el_enlace(api, customer_user, mailoutbox):
    body, _, _ = pedir_enlace(api, mailoutbox)
    assert "Vence en 1 hora y sirve una sola vez" in body
    r = api.post("/api/v1/auth/password/reset/", {"email": "nadie@example.com"}, format="json")
    assert "Vence en 1 hora" in r.json()["detail"]


def test_el_enlace_vale_hasta_una_hora(api, customer_user, mailoutbox, monkeypatch):
    uid, token = enlace_de_hace(monkeypatch, api, mailoutbox, minutos=59)
    assert confirmar(api, uid, token).status_code == 200


def test_el_enlace_vencido_no_sirve(api, customer_user, mailoutbox, monkeypatch):
    uid, token = enlace_de_hace(monkeypatch, api, mailoutbox, minutos=61)
    r = confirmar(api, uid, token)
    assert r.status_code == 400 and "venció" in r.json()["detail"]
    assert login_api(api, customer_user.email).status_code == 200  # la contraseña no cambió


def test_la_duracion_del_enlace_es_configurable(api, customer_user, mailoutbox, monkeypatch, settings):
    settings.PASSWORD_RESET_TIMEOUT = 30 * 60
    uid, token = enlace_de_hace(monkeypatch, api, mailoutbox, minutos=31)
    assert "Vence en 30 minutos" in mailoutbox[-1].body
    assert confirmar(api, uid, token).status_code == 400


def test_el_enlace_sirve_una_sola_vez(api, customer_user, mailoutbox):
    _, uid, token = pedir_enlace(api, mailoutbox)
    assert confirmar(api, uid, token).status_code == 200
    assert confirmar(api, uid, token, password="Tercera-Clave-Segura-77").status_code == 400
    assert APIClient().post("/api/v1/auth/login/", {"email": customer_user.email, "password": NUEVA}, format="json").status_code == 200


def test_restablecer_cierra_las_demas_sesiones(api, customer_user, mailoutbox):
    celular = APIClient()
    assert login_api(celular, customer_user.email).status_code == 200
    assert celular.get("/api/v1/me/").status_code == 200
    _, uid, token = pedir_enlace(api, mailoutbox)
    assert confirmar(api, uid, token).status_code == 200
    assert celular.get("/api/v1/me/").status_code in (401, 403)
    assert celular.get("/api/v1/auth/session/").json()["authenticated"] is False


def test_si_falla_el_correo_la_respuesta_no_cambia(api, customer_user, monkeypatch):
    def caido(*args, **kwargs):
        raise OSError("SMTP caído")

    monkeypatch.setattr("apps.accounts.emails.send_mail", caido)
    a = api.post("/api/v1/auth/password/reset/", {"email": "clienta1@example.com"}, format="json")
    b = api.post("/api/v1/auth/password/reset/", {"email": "nadie@example.com"}, format="json")
    assert a.status_code == b.status_code == 200 and a.json() == b.json()
