"""Sesión corta del panel, recuperación de contraseña y verificación del correo de las clientas."""
import importlib
import re
import time
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone
from decimal import Decimal
from urllib.parse import parse_qs, urlsplit

import pytest
from django.apps import apps as django_apps
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.contrib.sessions.models import Session
from django.core import signing
from django.test import Client
from django.utils import timezone
from django_otp.oath import TOTP
from django_otp.plugins.otp_totp.models import TOTPDevice
from rest_framework.test import APIClient
from rest_framework.throttling import ScopedRateThrottle

from apps.accounts.emails import duracion
from apps.accounts.models import Customer
from apps.accounts.verification import REENVIOS_POR_HORA, SALT, crear_token
from apps.shipping.models import ShippingZone
from tests.factories import PASSWORD, make_product, make_user
from tests.test_cart_checkout import CHECKOUT

pytestmark = pytest.mark.django_db
User = get_user_model()

DOCE_HORAS = 12 * 60 * 60
CATORCE_DIAS = 14 * 24 * 60 * 60


def totp_token(device):
    return str(TOTP(device.bin_key, device.step, device.t0, device.digits, device.drift).token()).zfill(device.digits)


def login_api(api, email, password=PASSWORD, **extra):
    return api.post("/api/v1/auth/login/", {"email": email, "password": password, **extra}, format="json")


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


def smtp_caido(*args, **kwargs):
    raise OSError("SMTP caído")


def test_si_falla_el_correo_la_respuesta_no_cambia(api, customer_user, monkeypatch):
    monkeypatch.setattr("apps.accounts.emails.send_mail", smtp_caido)
    a = api.post("/api/v1/auth/password/reset/", {"email": "clienta1@example.com"}, format="json")
    b = api.post("/api/v1/auth/password/reset/", {"email": "nadie@example.com"}, format="json")
    assert a.status_code == b.status_code == 200 and a.json() == b.json()


# --- Verificación del correo de las clientas ----------------------------------------------------

REGISTRO = {
    "email": "Nueva@Example.com", "password": PASSWORD, "nombre": "Nueva Clienta", "telefono": "987654321",
    "acepta_privacidad": True, "acepta_terminos": True,
}
REENVIAR = "/api/v1/auth/email/resend/"


def registrar(api, **extra):
    return api.post("/api/v1/auth/register/", {**REGISTRO, **extra}, format="json")


def token_del_correo(mail):
    enlace = re.search(r"http://localhost:3000/verificar-correo\?\S+", mail.body).group(0)
    return parse_qs(urlsplit(enlace).query)["token"][0]


def verificar(api, token):
    return api.post("/api/v1/auth/email/verify/", {"token": token}, format="json")


def token_de_hace(monkeypatch, user, horas):
    """Token firmado con el reloj atrasado `horas` (la firma guarda la hora en que se creó)."""
    with monkeypatch.context() as m:
        antes = time.time() - horas * 3600
        m.setattr("django.core.signing.time.time", lambda: antes)
        return crear_token(user)


def sin_sesion(api):
    return api.get("/api/v1/auth/session/").json()["authenticated"] is False


def test_el_registro_no_inicia_sesion_y_envia_el_enlace(api, mailoutbox):
    r = registrar(api)
    assert r.status_code == 201
    data = r.json()
    assert data["verificacion_pendiente"] is True and data["email"] == "nueva@example.com"
    assert "vence en 48 horas" in data["detail"]
    assert sin_sesion(api)
    assert User.objects.get(email="nueva@example.com").email_verificado is False
    assert len(mailoutbox) == 1 and mailoutbox[0].to == ["nueva@example.com"]
    assert "Vence en 48 horas" in mailoutbox[0].body


def test_el_enlace_valido_confirma_el_correo_sin_iniciar_sesion(api, mailoutbox):
    registrar(api)
    token = token_del_correo(mailoutbox[0])
    r = verificar(api, token)
    assert r.status_code == 200 and "confirmado" in r.json()["detail"]
    assert User.objects.get(email="nueva@example.com").email_verificado is True
    assert sin_sesion(api)  # el enlace no abre la cuenta: se ingresa con la contraseña
    assert login_api(api, "nueva@example.com").status_code == 200
    assert api.get("/api/v1/me/").status_code == 200
    assert verificar(APIClient(), token).status_code == 200  # abrirlo otra vez no da error


def test_el_enlace_vale_48_horas_y_luego_vence(api, mailoutbox, monkeypatch):
    registrar(api)
    user = User.objects.get(email="nueva@example.com")
    vencido = verificar(api, token_de_hace(monkeypatch, user, 48.1))
    assert vencido.status_code == 400 and vencido.json()["vencido"] is True
    assert User.objects.get(pk=user.pk).email_verificado is False
    assert verificar(api, token_de_hace(monkeypatch, user, 47.9)).status_code == 200


def test_un_enlace_alterado_o_ajeno_no_sirve(api, mailoutbox):
    registrar(api)
    user = User.objects.get(email="nueva@example.com")
    token = token_del_correo(mailoutbox[0])
    payload, marca, firma = token.split(":")
    otro = signing.dumps({"u": user.pk + 1, "e": user.email}, salt=SALT).split(":")[0]
    malos = [
        f"{payload}:{marca}:{firma[:-1]}{'A' if firma[-1] != 'A' else 'B'}",  # firma alterada
        f"{otro}:{marca}:{firma}",  # otro contenido con la firma original
        signing.dumps({"u": user.pk, "e": user.email}),  # firmado para otra cosa (sin la sal de verificación)
        signing.dumps({"u": user.pk, "e": "otra@example.com"}, salt=SALT),  # el correo no es el de la cuenta
        "basura", "a" * 2000, "",
    ]
    for malo in malos:
        assert verificar(api, malo).status_code == 400, malo
    assert User.objects.get(pk=user.pk).email_verificado is False


def test_login_sin_verificar_pide_confirmar_el_correo(api, mailoutbox):
    registrar(api)
    r = login_api(api, "nueva@example.com")
    assert r.status_code == 403 and r.json()["email_no_verificado"] is True
    assert "confirma tu correo" in r.json()["detail"]
    assert sin_sesion(api)
    mala = login_api(api, "nueva@example.com", password="mala-clave-1")
    assert mala.status_code == 400 and "email_no_verificado" not in mala.json()  # sin la contraseña no se dice nada


def test_reenviar_el_enlace(api, mailoutbox):
    registrar(api)
    r = api.post(REENVIAR, {"email": "NUEVA@example.com"}, format="json")
    assert r.status_code == 200 and len(mailoutbox) == 2
    assert verificar(api, token_del_correo(mailoutbox[1])).status_code == 200


def test_reenviar_no_revela_si_el_correo_existe(api, customer_user, mailoutbox):
    registrar(api)
    pendiente = api.post(REENVIAR, {"email": "nueva@example.com"}, format="json")
    nadie = api.post(REENVIAR, {"email": "nadie@example.com"}, format="json")
    ya_verificada = api.post(REENVIAR, {"email": customer_user.email}, format="json")
    assert pendiente.status_code == nadie.status_code == ya_verificada.status_code == 200
    assert pendiente.json() == nadie.json() == ya_verificada.json()
    assert len(mailoutbox) == 2  # el del registro y el reenvío a la cuenta pendiente


def test_reenviar_tiene_limite_por_correo(api, mailoutbox):
    registrar(api)
    for _ in range(REENVIOS_POR_HORA + 2):
        assert APIClient().post(REENVIAR, {"email": "nueva@example.com"}, format="json").status_code == 200
    assert len(mailoutbox) == 1 + REENVIOS_POR_HORA


def test_reenviar_tiene_limite_por_ip(api, monkeypatch):
    monkeypatch.setattr(ScopedRateThrottle, "THROTTLE_RATES", {"email_verification": "2/hour", "anon": "1000/min", "user": "1000/min"})
    codes = [api.post(REENVIAR, {"email": f"x{i}@example.com"}, format="json").status_code for i in range(3)]
    assert codes == [200, 200, 429]


def test_el_staff_no_se_ve_afectado(api, admin_role, mailoutbox):
    admin_role.email_verificado = False
    admin_role.save()
    assert login_staff_api(api, admin_role).status_code == 200  # sigue entrando con su 2FA
    assert APIClient().post(REENVIAR, {"email": admin_role.email}, format="json").status_code == 200
    assert len(mailoutbox) == 0  # no se le mandan enlaces
    assert verificar(APIClient(), crear_token(admin_role)).status_code == 400


def test_restablecer_la_contrasena_tambien_confirma_el_correo(api, mailoutbox):
    registrar(api)
    _, uid, token = pedir_enlace(api, mailoutbox, email="nueva@example.com")
    assert confirmar(api, uid, token).status_code == 200
    assert User.objects.get(email="nueva@example.com").email_verificado is True
    assert login_api(api, "nueva@example.com", password=NUEVA).status_code == 200


def test_si_falla_el_correo_no_queda_una_cuenta_a_medias(api, monkeypatch):
    monkeypatch.setattr("apps.accounts.emails.send_mail", smtp_caido)
    r = registrar(api)
    assert r.status_code == 503
    assert not User.objects.filter(email="nueva@example.com").exists() and not Customer.objects.exists()
    assert sin_sesion(api)


def test_el_honeypot_responde_igual_que_un_registro_real(api, mailoutbox):
    real = registrar(api)
    bot = APIClient().post("/api/v1/auth/register/", {**REGISTRO, "email": "bot@example.com", "sitio_web": "spam"}, format="json")
    assert bot.status_code == real.status_code == 201
    assert set(bot.json()) == set(real.json()) and bot.json()["detail"] == real.json()["detail"]
    assert not User.objects.filter(email="bot@example.com").exists() and len(mailoutbox) == 1


def test_con_el_interruptor_apagado_el_registro_inicia_sesion_como_antes(api, settings, mailoutbox):
    settings.ACCOUNT_EMAIL_VERIFICATION = False
    r = registrar(api)
    assert r.status_code == 201 and r.json()["nombre"] == "Nueva Clienta"
    assert api.get("/api/v1/me/").status_code == 200
    assert len(mailoutbox) == 0
    api.post("/api/v1/auth/logout/")
    assert login_api(api, "nueva@example.com").status_code == 200
    assert APIClient().post(REENVIAR, {"email": "nueva@example.com"}, format="json").status_code == 200
    assert len(mailoutbox) == 0


def test_la_compra_como_invitada_no_cambia(api, mailoutbox):
    registrar(api)  # aunque haya una cuenta sin confirmar en este navegador
    zona = ShippingZone.objects.create(nombre="Delivery Lima", metodo="delivery_lima", costo=Decimal("10"))
    _, (variant,) = make_product()
    api.post("/api/v1/cart/items/", {"variante_id": variant.pk, "cantidad": 1}, format="json")
    r = api.post("/api/v1/checkout/", {**CHECKOUT, "zona_id": zona.pk}, format="json")
    assert r.status_code == 201 and r.json()["token"]


def test_la_migracion_deja_verificadas_las_cuentas_que_ya_existian(db):
    migracion = importlib.import_module("apps.accounts.migrations.0003_marcar_cuentas_existentes_verificadas")
    antigua = make_user("antigua", verified=False)
    migracion.marcar_verificadas(django_apps, None)
    antigua.refresh_from_db()
    assert antigua.email_verificado is True
