"""«Continuar con Google»: verificación del ID token, cuentas nuevas y existentes, staff, nonce y protecciones.

Los tokens se firman aquí con una llave RSA propia y un certificado autofirmado que reemplaza al de Google
(se simula la descarga de https://www.googleapis.com/oauth2/v1/certs). Nunca se llama a Google de verdad.
"""
import io
import json
import time
import urllib.error
from datetime import datetime, timedelta, timezone

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from google.auth import crypt, jwt
from rest_framework.test import APIClient
from rest_framework.throttling import ScopedRateThrottle

from apps.accounts import google
from apps.accounts.checks import cuentas_config_check
from apps.accounts.models import Consent, Customer
from apps.core.models import AuditLog
from tests.factories import PASSWORD

pytestmark = pytest.mark.django_db
User = get_user_model()

CLIENT_ID = "1234567890-abc123.apps.googleusercontent.com"
NONCE_URL = "/api/v1/auth/google/nonce/"
LOGIN_URL = "/api/v1/auth/google/"
PUBLIC = "/api/v1/store-settings/public/"
CASILLAS = {"acepta_privacidad": True, "acepta_terminos": True}


def _llave_y_certificado():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    nombre = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "prueba")])
    ahora = datetime.now(timezone.utc)
    cert = (
        x509.CertificateBuilder().subject_name(nombre).issuer_name(nombre).public_key(key.public_key())
        .serial_number(x509.random_serial_number()).not_valid_before(ahora - timedelta(days=1))
        .not_valid_after(ahora + timedelta(days=1)).sign(key, hashes.SHA256())
    )
    privada = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    return privada.decode(), cert.public_bytes(serialization.Encoding.PEM).decode()


LLAVE, CERT = _llave_y_certificado()
OTRA_LLAVE, OTRO_CERT = _llave_y_certificado()


class RespuestaFalsa(io.BytesIO):
    def __init__(self, body, headers):
        super().__init__(body)
        self.headers = headers

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@pytest.fixture
def google_certs(monkeypatch, settings):
    """Google activo y su endpoint de certificados simulado. `estado["certs"]` es lo que devuelve; `estado["llamadas"]` cuenta."""
    settings.GOOGLE_OAUTH_CLIENT_ID = CLIENT_ID
    estado = {"certs": {"kid-1": CERT}, "llamadas": 0, "caido": False}

    def urlopen(req, timeout=None):
        assert req.full_url == google.CERTS_URL and timeout == google.TIMEOUT_SEGUNDOS
        estado["llamadas"] += 1
        if estado["caido"]:
            raise urllib.error.URLError("sin conexión")
        return RespuestaFalsa(json.dumps(estado["certs"]).encode(), {"Cache-Control": "public, max-age=19000, must-revalidate"})

    monkeypatch.setattr(google.urllib.request, "urlopen", urlopen)
    return estado


def pedir_nonce(client):
    r = client.get(NONCE_URL)
    assert r.status_code == 200 and r["Cache-Control"] == "no-store"
    return r.json()["nonce"]


def id_token(nonce, /, *, llave=LLAVE, kid="kid-1", sin=(), **cambios):
    ahora = int(time.time())
    claims = {
        "iss": "https://accounts.google.com", "aud": CLIENT_ID, "azp": CLIENT_ID, "sub": "109876543210",
        "email": "ana.perez@gmail.com", "email_verified": True, "name": "Ana Pérez", "given_name": "Ana",
        "family_name": "Pérez", "iat": ahora, "exp": ahora + 3600, "nonce": nonce, **cambios,
    }
    for clave in sin:
        claims.pop(clave)
    return jwt.encode(crypt.RSASigner.from_string(llave, key_id=kid), claims).decode()


def entrar(client, token, **extra):
    return client.post(LOGIN_URL, {"credential": token, **extra}, format="json")


def con_sesion(client):
    return client.get("/api/v1/auth/session/").json()["authenticated"] is True


def clienta(email, *, verificada=True, sub=""):
    user = User.objects.create_user(username=email, email=email, password=PASSWORD, email_verificado=verificada, google_sub=sub)
    Customer.objects.create(user=user, nombre="Clienta de Antes", telefono="999999999", email=email)
    return user


# --- Sin configurar: 404 y la tienda no muestra el botón ----------------------------------------------

def test_sin_client_id_los_endpoints_no_existen_y_la_tienda_no_ofrece_google(api, settings):
    settings.GOOGLE_OAUTH_CLIENT_ID = ""
    assert api.get(NONCE_URL).status_code == 404
    assert entrar(api, "x.y.z", **CASILLAS).status_code == 404
    assert APIClient(enforce_csrf_checks=True).post(LOGIN_URL, {"credential": "x.y.z"}, format="json").status_code == 404
    assert api.get(PUBLIC).json()["acceso_google"] is False


def test_con_client_id_la_configuracion_publica_lo_dice(api, google_certs):
    assert api.get(PUBLIC).json()["acceso_google"] is True


# --- Cuenta nueva: casillas obligatorias --------------------------------------------------------------

def test_cuenta_nueva_sin_casillas_no_crea_nada(api, google_certs):
    token = id_token(pedir_nonce(api))
    r = entrar(api, token)
    assert r.status_code == 400
    data = r.json()
    assert data["requiere_consentimiento"] is True
    assert data["email"] == "ana.perez@gmail.com" and data["nombre"] == "Ana Pérez"
    assert not User.objects.exists() and not Customer.objects.exists() and not Consent.objects.exists()
    assert not con_sesion(api)
    # Solo una casilla tampoco alcanza.
    assert entrar(api, token, acepta_privacidad=True).json()["requiere_consentimiento"] is True
    assert not User.objects.exists()


def test_cuenta_nueva_con_casillas_se_crea_verificada_sin_contrasena(api, google_certs):
    token = id_token(pedir_nonce(api))
    assert entrar(api, token).status_code == 400  # primero sin casillas: la tienda las pide y reenvía el mismo token
    r = entrar(api, token, acepta_marketing=True, **CASILLAS)
    assert r.status_code == 201
    assert r.json() == {"id": r.json()["id"], "email": "ana.perez@gmail.com", "nombre": "Ana Pérez", "is_staff": False, "cuenta_nueva": True}
    user = User.objects.get()
    assert user.email == user.username == "ana.perez@gmail.com"
    assert user.email_verificado is True and user.google_sub == "109876543210"
    assert user.has_usable_password() is False and not user.is_staff
    customer = Customer.objects.get(user=user)
    assert customer.nombre == "Ana Pérez" and customer.email == "ana.perez@gmail.com"
    assert sorted(customer.consents.values_list("tipo", flat=True)) == ["marketing", "privacidad", "terminos"]
    assert con_sesion(api)
    assert api.get("/api/v1/me/").json()["nombre"] == "Ana Pérez"


def test_sin_marketing_solo_se_guardan_privacidad_y_terminos(api, google_certs):
    assert entrar(api, id_token(pedir_nonce(api)), **CASILLAS).status_code == 201
    assert sorted(Consent.objects.values_list("tipo", flat=True)) == ["privacidad", "terminos"]


def test_sin_nombre_en_google_usa_el_inicio_del_correo(api, google_certs):
    token = id_token(pedir_nonce(api), sin=("name", "given_name", "family_name"))
    assert entrar(api, token, **CASILLAS).json()["nombre"] == "ana.perez"


# --- Cuenta existente ------------------------------------------------------------------------------------

def test_cuenta_existente_inicia_sesion_y_marca_el_correo_verificado(api, google_certs):
    user = clienta("ana.perez@gmail.com", verificada=False)
    r = entrar(api, id_token(pedir_nonce(api)))  # sin casillas: ya aceptó al registrarse
    assert r.status_code == 200 and r.json()["cuenta_nueva"] is False and r.json()["nombre"] == "Clienta de Antes"
    user.refresh_from_db()
    assert user.email_verificado is True and user.google_sub == "109876543210"
    assert user.has_usable_password()  # su contraseña sigue sirviendo
    assert User.objects.count() == 1 and Consent.objects.count() == 0
    assert con_sesion(api)


def test_el_correo_se_compara_sin_mayusculas(api, google_certs):
    clienta("ana.perez@gmail.com")
    assert entrar(api, id_token(pedir_nonce(api), email="Ana.Perez@Gmail.com")).status_code == 200
    assert User.objects.count() == 1


def test_cuenta_unida_entra_aunque_cambie_su_correo_en_google(api, google_certs):
    user = clienta("ana.perez@gmail.com", sub="109876543210")
    r = entrar(api, id_token(pedir_nonce(api), email="ana.nueva@empresa.pe"))
    assert r.status_code == 200 and r.json()["id"] == user.pk
    assert User.objects.count() == 1


def test_correo_que_google_no_administra_no_entrega_una_cuenta_existente(api, google_certs):
    """Una cuenta de Google creada con un Hotmail quedó «verificada» al crearse, pero ese correo pudo cambiar de dueño."""
    user = clienta("ana@hotmail.com")
    r = entrar(api, id_token(pedir_nonce(api), email="ana@hotmail.com"))
    assert r.status_code == 409 and r.json()["usar_contrasena"] is True
    assert not con_sesion(api)
    user.refresh_from_db()
    assert user.google_sub == ""


def test_google_workspace_si_administra_el_correo(api, google_certs):
    clienta("ana@empresa.pe")
    assert entrar(api, id_token(pedir_nonce(api), email="ana@empresa.pe", hd="empresa.pe")).status_code == 200


def test_cuenta_nueva_con_correo_que_no_es_gmail_si_se_puede_crear_y_volver_a_entrar(api, google_certs):
    token = id_token(pedir_nonce(api), email="ana@hotmail.com")
    assert entrar(api, token, **CASILLAS).status_code == 201
    api.post("/api/v1/auth/logout/")
    otra = APIClient()
    assert entrar(otra, id_token(pedir_nonce(otra), email="ana@hotmail.com")).status_code == 200  # la reconoce por `sub`


def test_cuenta_unida_a_otra_cuenta_de_google_no_se_entrega(api, google_certs):
    clienta("ana.perez@gmail.com", sub="otro-sub")
    assert entrar(api, id_token(pedir_nonce(api))).status_code == 400
    assert not con_sesion(api)


def test_cuenta_desactivada_no_entra(api, google_certs):
    user = clienta("ana.perez@gmail.com")
    user.is_active = False
    user.save()
    assert entrar(api, id_token(pedir_nonce(api))).status_code == 400
    assert not con_sesion(api)


def test_cuenta_eliminada_no_vuelve_a_abrirse_con_google(api, google_certs):
    assert entrar(api, id_token(pedir_nonce(api)), **CASILLAS).status_code == 201
    assert api.delete("/api/v1/me/").status_code == 204
    vieja = User.objects.get()
    assert vieja.google_sub == "" and vieja.is_active is False
    nueva = APIClient()
    r = entrar(nueva, id_token(pedir_nonce(nueva)), **CASILLAS)  # crea una cuenta nueva, con sus propias casillas
    assert r.status_code == 201 and r.json()["id"] != vieja.pk


# --- Staff: nunca con Google -------------------------------------------------------------------------

@pytest.mark.parametrize("rol", ["admin_role", "staff_role", "superuser"])
def test_las_cuentas_del_panel_nunca_entran_con_google(api, google_certs, request, rol):
    staff = request.getfixturevalue(rol)
    r = entrar(api, id_token(pedir_nonce(api), email=staff.email, hd="example.com"), **CASILLAS)
    assert r.status_code == 400
    assert r.json()["detail"] == entrar(APIClient(), "a.b.c").json()["detail"]  # el mismo mensaje que un token malo
    assert not con_sesion(api)
    staff.refresh_from_db()
    assert staff.google_sub == ""
    registro = AuditLog.objects.get(objeto_id=str(staff.pk))
    assert registro.accion == AuditLog.Accion.ACCION and "Google" in registro.cambios["evento"]
    assert registro.usuario is None


def test_staff_con_cuenta_de_google_ya_unida_tampoco_entra(api, google_certs, admin_role):
    admin_role.google_sub = "109876543210"  # p. ej. una clienta a la que luego le dieron acceso al panel
    admin_role.save()
    assert entrar(api, id_token(pedir_nonce(api))).status_code == 400
    assert not con_sesion(api)


# --- Tokens que no se aceptan ----------------------------------------------------------------------------

@pytest.mark.parametrize("cambios", [
    {"iss": "https://evil.example.com"},
    {"iss": "accounts.google.com.evil.example"},
    {"iat": int(time.time()) + 3600, "exp": int(time.time()) + 7200},  # emitido en el futuro
    {"nonce": "otro-nonce"},
    {"sub": ""},
])
def test_token_invalido(api, google_certs, cambios):
    token = id_token(pedir_nonce(api), **cambios)
    r = entrar(api, token, **CASILLAS)
    assert r.status_code == 400 and "requiere_consentimiento" not in r.json()
    assert not User.objects.exists() and not con_sesion(api)


@pytest.mark.parametrize("aud", ["otro.apps.googleusercontent.com", [CLIENT_ID, "otro.apps.googleusercontent.com"]])
def test_aud_incorrecto(api, google_certs, aud):
    assert entrar(api, id_token(pedir_nonce(api), aud=aud), **CASILLAS).status_code == 400
    assert not User.objects.exists()


def test_token_vencido(api, google_certs):
    ahora = int(time.time())
    assert entrar(api, id_token(pedir_nonce(api), iat=ahora - 4000, exp=ahora - 400), **CASILLAS).status_code == 400
    assert not User.objects.exists()


@pytest.mark.parametrize("verificado", [False, "false", None])
def test_correo_no_verificado_en_google(api, google_certs, verificado):
    r = entrar(api, id_token(pedir_nonce(api), email_verified=verificado), **CASILLAS)
    assert r.status_code == 400 and "correo confirmado" in r.json()["detail"]
    assert not User.objects.exists() and not con_sesion(api)


def test_firma_de_otra_llave(api, google_certs):
    token = id_token(pedir_nonce(api), llave=OTRA_LLAVE)  # mismo kid, firmado por quien no es Google
    assert entrar(api, token, **CASILLAS).status_code == 400
    assert not User.objects.exists()


def test_token_alterado(api, google_certs):
    cabecera, _, firma = id_token(pedir_nonce(api)).split(".")
    falso = jwt.encode(crypt.RSASigner.from_string(OTRA_LLAVE, key_id="kid-1"), {"email": "x@gmail.com"}).decode().split(".")[1]
    assert entrar(api, f"{cabecera}.{falso}.{firma}", **CASILLAS).status_code == 400
    assert not User.objects.exists()


@pytest.mark.parametrize("basura", ["", "abc", "a.b", "a.b.c", "x" * 5000, "eyJhbGciOiJub25lIn0.eyJzdWIiOiIxIn0."])
def test_formatos_raros(api, google_certs, basura):
    pedir_nonce(api)
    assert entrar(api, basura, **CASILLAS).status_code == 400
    assert not User.objects.exists()


def test_el_token_de_otro_navegador_no_sirve(api, google_certs):
    """El nonce queda en la sesión de quien lo pidió: un token robado no abre la cuenta en otro navegador."""
    token = id_token(pedir_nonce(api))
    otro = APIClient()
    assert entrar(otro, token, **CASILLAS).status_code == 400  # sin nonce en su sesión
    pedir_nonce(otro)
    assert entrar(otro, token, **CASILLAS).status_code == 400  # con otro nonce
    assert not User.objects.exists()


def test_el_mismo_token_no_sirve_dos_veces(api, google_certs):
    token = id_token(pedir_nonce(api))
    assert entrar(api, token, **CASILLAS).status_code == 201
    api.post("/api/v1/auth/logout/")
    assert entrar(api, token).status_code == 400
    assert not con_sesion(api)


def test_el_nonce_se_reutiliza_hasta_que_se_usa(api, google_certs):
    primero = pedir_nonce(api)
    assert pedir_nonce(api) == primero
    assert entrar(api, id_token(primero), **CASILLAS).status_code == 201
    assert pedir_nonce(api) != primero


# --- Sesión, CSRF y límites ------------------------------------------------------------------------------

def test_entrar_regenera_la_sesion(google_certs):
    client = APIClient()
    nonce = pedir_nonce(client)
    antes = client.cookies["sessionid"].value
    assert entrar(client, id_token(nonce), **CASILLAS).status_code == 201
    despues = client.cookies["sessionid"].value
    assert despues != antes
    assert not Session.objects.filter(session_key=antes).exists()


def test_exige_csrf(google_certs):
    client = APIClient(enforce_csrf_checks=True)
    token = id_token(pedir_nonce(client))
    assert entrar(client, token, **CASILLAS).status_code == 403
    csrf = client.get("/api/v1/auth/csrf/").json()["csrfToken"]
    r = client.post(LOGIN_URL, {"credential": token, **CASILLAS}, format="json", HTTP_X_CSRFTOKEN=csrf)
    assert r.status_code == 201


def test_limite_de_intentos_por_ip(api, google_certs, monkeypatch):
    monkeypatch.setattr(ScopedRateThrottle, "THROTTLE_RATES", {"google_login": "2/min", "anon": "1000/min", "user": "1000/min"})
    pedir_nonce(api)
    codes = [entrar(api, "a.b.c").status_code for _ in range(3)]
    assert codes == [400, 400, 429]


# --- Certificados de Google ------------------------------------------------------------------------------

def test_los_certificados_se_guardan_en_la_cache(api, google_certs):
    for _ in range(3):
        client = APIClient()
        entrar(client, id_token(pedir_nonce(client)), **CASILLAS)
        client.post("/api/v1/auth/logout/")
    assert google_certs["llamadas"] == 1


def test_si_google_rota_sus_llaves_se_vuelven_a_pedir(api, google_certs):
    google.certificados()  # en caché: solo kid-1
    google_certs["certs"] = {"kid-2": CERT}
    r = entrar(api, id_token(pedir_nonce(api), kid="kid-2"), **CASILLAS)
    assert r.status_code == 201 and google_certs["llamadas"] == 2


def test_un_kid_inventado_no_hace_llamar_a_google_en_cada_intento(api, google_certs):
    google.certificados()
    nonce = pedir_nonce(api)
    for _ in range(5):
        assert entrar(api, id_token(nonce, kid="inventado"), **CASILLAS).status_code == 400
    assert google_certs["llamadas"] == 2  # la primera descarga y un solo refresco por minuto


def test_si_google_no_responde_se_dice_claro_y_no_se_crea_nada(api, google_certs):
    google_certs["caido"] = True
    r = entrar(api, id_token(pedir_nonce(api)), **CASILLAS)
    assert r.status_code == 503 and "conectar con Google" in r.json()["detail"]
    assert not User.objects.exists() and not con_sesion(api)


# --- Aviso de configuración -------------------------------------------------------------------------------

def test_aviso_si_el_client_id_no_parece_de_google(settings):
    settings.GOOGLE_OAUTH_CLIENT_ID = "GOCSPX-esto-es-el-secreto"
    assert [i.id for i in cuentas_config_check()] == ["accounts.W002"]
    settings.GOOGLE_OAUTH_CLIENT_ID = CLIENT_ID
    assert cuentas_config_check() == []
