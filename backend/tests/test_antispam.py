"""Antispam de los formularios públicos: honeypot (rechazo silencioso) y Cloudflare Turnstile (opcional)."""
import io
import json
import socket
import urllib.error
import urllib.parse
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from apps.accounts.models import Customer
from apps.core import antispam
from apps.inventory.models import StockReservation
from apps.legal.models import Complaint
from apps.orders.models import Order
from apps.payments.models import Payment
from apps.shipping.models import ShippingZone
from tests.factories import PASSWORD, make_order, make_product, make_user

pytestmark = pytest.mark.django_db
User = get_user_model()

SECRET = "1x0000000000000000000000000000000AA"  # llave de prueba de Cloudflare: nunca se llama de verdad aquí
TOKEN = "XXXX.DUMMY.TOKEN.XXXX"

REGISTER = {
    "email": "bot@example.com", "password": PASSWORD, "nombre": "Nueva Clienta", "telefono": "987654321",
    "acepta_privacidad": True, "acepta_terminos": True,
}
COMPLAINT = {
    "nombre": "Ana", "doc_tipo": "DNI", "doc_numero": "12345678", "domicilio": "Calle 1", "telefono": "999", "email": "a@b.com",
    "descripcion_bien": "Bolso", "tipo": "reclamo", "detalle": "Llegó con falla", "pedido_consumidor": "Cambio",
}


def png():
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), "pink").save(buf, "PNG")
    return SimpleUploadedFile("c.png", buf.getvalue(), content_type="image/png")


class FakeCloudflare:
    """Reemplaza urlopen: guarda lo que se envió y responde lo indicado (o lanza el error indicado)."""

    def __init__(self, result=None, error=None):
        self.result, self.error, self.calls = result, error, []

    def __call__(self, req, timeout=None):
        self.calls.append({"url": req.full_url, "body": urllib.parse.parse_qs(req.data.decode()), "timeout": timeout})
        if self.error:
            raise self.error
        payload = json.dumps(self.result).encode()

        class _Res(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        return _Res(payload)


@pytest.fixture
def cloudflare(monkeypatch, settings):
    """Turnstile encendido con una respuesta de Cloudflare simulada (por defecto: token válido)."""
    settings.TURNSTILE_SECRET_KEY = SECRET
    fake = FakeCloudflare({"success": True, "hostname": "example.com"})
    monkeypatch.setattr(antispam.urllib.request, "urlopen", fake)
    return fake


@pytest.fixture
def zona(db):
    return ShippingZone.objects.create(nombre="Delivery Lima", metodo="delivery_lima", costo=Decimal("10"))


def checkout(api, zona, **extra):
    _, (v,) = make_product(stock_units=2)
    api.post("/api/v1/cart/items/", {"variante_id": v.pk, "cantidad": 1}, format="json")
    data = {
        "nombre": "Ana Pérez", "telefono": "987654321", "email": "ana@example.com", "metodo_entrega": "delivery_lima", "zona_id": zona.pk,
        "direccion": {"departamento": "Lima", "provincia": "Lima", "distrito": "Miraflores", "direccion": "Av. Larco 123"},
        "acepta_privacidad": True, "acepta_terminos": True, **extra,
    }
    return api.post("/api/v1/checkout/", data, format="json")


def proof(api, **extra):
    _, (v,) = make_product(stock_units=1)
    order = make_order(v, precio=Decimal("180"))
    return api.post(f"/api/v1/orders/{order.public_token}/payments/manual/", {"comprobante": png(), "metodo": "yape", **extra}, format="multipart")


# --- Honeypot: parece éxito, no crea nada ---------------------------------------------

def test_honeypot_en_checkout_parece_pedido_pero_no_crea_ni_reserva(api, zona):
    r = checkout(api, zona, sitio_web="http://spam.example")
    assert r.status_code == 201 and r.json()["token"]
    assert Order.objects.count() == 0 and Customer.objects.count() == 0
    assert StockReservation.objects.count() == 0
    assert api.get("/api/v1/cart/").json()["count"] == 1  # la bolsa queda intacta


def test_honeypot_en_registro_no_crea_cuenta_ni_inicia_sesion(api):
    r = api.post("/api/v1/auth/register/", {**REGISTER, "sitio_web": "spam"}, format="json")
    assert r.status_code == 201
    assert not User.objects.filter(email="bot@example.com").exists()
    assert api.get("/api/v1/auth/session/").json()["authenticated"] is False


def test_honeypot_en_recuperar_contrasena_responde_igual_sin_enviar_correo(api, customer_user):
    normal = api.post("/api/v1/auth/password/reset/", {"email": "nadie@example.com"}, format="json")
    r = api.post("/api/v1/auth/password/reset/", {"email": customer_user.email, "sitio_web": "x"}, format="json")
    assert r.status_code == 200 and r.json() == normal.json()
    assert len(mail.outbox) == 0


def test_honeypot_en_comprobante_no_guarda_pago_ni_archivo(api):
    r = proof(api, sitio_web="spam")
    assert r.status_code == 201 and r.json() == {"estado": "en_revision", "monto": "180.00"}
    assert Payment.objects.count() == 0


def test_honeypot_en_libro_de_reclamaciones_no_guarda_la_hoja(api):
    r = api.post("/api/v1/complaints/", {**COMPLAINT, "sitio_web": "spam"}, format="json")
    assert r.status_code == 201 and __import__("re").fullmatch(r"\d{4}-\d{6}", r.json()["correlativo"])
    assert Complaint.objects.count() == 0


def test_honeypot_vacio_o_con_espacios_no_bloquea(api):
    r = api.post("/api/v1/complaints/", {**COMPLAINT, "sitio_web": "   "}, format="json")
    assert r.status_code == 201 and Complaint.objects.count() == 1


# --- Sin llaves de Turnstile: no se pide token ----------------------------------------

def test_sin_llaves_los_formularios_funcionan_sin_token(api, zona, settings, monkeypatch):
    settings.TURNSTILE_SECRET_KEY = ""

    def no_llamar(*args, **kwargs):
        raise AssertionError("sin llave no se llama a Cloudflare")

    monkeypatch.setattr(antispam.urllib.request, "urlopen", no_llamar)
    assert checkout(api, zona).status_code == 201
    assert api.post("/api/v1/complaints/", COMPLAINT, format="json").status_code == 201
    assert proof(api).status_code == 201
    assert api.post("/api/v1/auth/register/", REGISTER, format="json").status_code == 201


# --- Turnstile encendido --------------------------------------------------------------

def test_turnstile_sin_token_rechaza_sin_crear_nada(api, zona, cloudflare):
    r = checkout(api, zona)
    assert r.status_code == 400 and r.json()["code"] == "captcha"
    assert Order.objects.count() == 0 and StockReservation.objects.count() == 0
    assert cloudflare.calls == []  # sin token ni se consulta a Cloudflare


@pytest.mark.parametrize("codes", [["invalid-input-response"], ["timeout-or-duplicate"]])
def test_turnstile_token_invalido_o_reusado_rechaza(api, cloudflare, codes):
    cloudflare.result = {"success": False, "error-codes": codes}
    r = api.post("/api/v1/complaints/", {**COMPLAINT, "turnstile_token": "falso"}, format="json")
    assert r.status_code == 400 and r.json()["code"] == "captcha"
    assert Complaint.objects.count() == 0


def test_turnstile_token_invalido_en_registro_comprobante_y_recuperar(api, customer_user, cloudflare):
    cloudflare.result = {"success": False, "error-codes": ["invalid-input-response"]}
    assert api.post("/api/v1/auth/register/", {**REGISTER, "turnstile_token": "falso"}, format="json").status_code == 400
    assert not User.objects.filter(email="bot@example.com").exists()
    assert proof(api, turnstile_token="falso").status_code == 400
    assert Payment.objects.count() == 0
    assert api.post("/api/v1/auth/password/reset/", {"email": customer_user.email, "turnstile_token": "falso"}, format="json").status_code == 400
    assert len(mail.outbox) == 0


def test_turnstile_token_valido_deja_pasar_y_no_envia_datos_personales(api, zona, cloudflare, settings):
    r = checkout(api, zona, turnstile_token=TOKEN)
    assert r.status_code == 201 and Order.objects.count() == 1
    (call,) = cloudflare.calls
    assert call["url"] == antispam.SITEVERIFY_URL
    assert call["body"] == {"secret": [SECRET], "response": [TOKEN]}  # ni IP, ni nombre, ni teléfono
    assert call["timeout"] == settings.TURNSTILE_TIMEOUT


@pytest.mark.parametrize("error", [urllib.error.URLError("caído"), socket.timeout("lento"), TimeoutError()])
def test_turnstile_caido_falla_abierto(api, cloudflare, error):
    cloudflare.error = error
    r = api.post("/api/v1/complaints/", {**COMPLAINT, "turnstile_token": TOKEN}, format="json")
    assert r.status_code == 201 and Complaint.objects.count() == 1


def test_turnstile_con_llave_secreta_mal_configurada_no_frena_las_ventas(api, zona, cloudflare):
    cloudflare.result = {"success": False, "error-codes": ["invalid-input-secret"]}
    assert checkout(api, zona, turnstile_token=TOKEN).status_code == 201


def test_turnstile_token_demasiado_largo_se_rechaza_sin_llamar(api, cloudflare):
    r = api.post("/api/v1/complaints/", {**COMPLAINT, "turnstile_token": "x" * 3000}, format="json")
    assert r.status_code == 400 and cloudflare.calls == []


def test_errores_de_validacion_no_gastan_el_token(api, cloudflare):
    r = api.post("/api/v1/complaints/", {"turnstile_token": TOKEN}, format="json")
    assert r.status_code == 400 and "nombre" in r.json()
    assert cloudflare.calls == []


def test_el_login_no_pide_turnstile(api, cloudflare):
    make_user("clienta9")
    r = api.post("/api/v1/auth/login/", {"email": "clienta9@example.com", "password": PASSWORD}, format="json")
    assert r.status_code == 200 and cloudflare.calls == []
