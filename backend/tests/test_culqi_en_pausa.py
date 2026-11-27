"""Culqi en pausa (decisión del 27 nov 2026): con CULQI_ENABLED apagado la tienda no ofrece tarjeta y los
endpoints de Culqi no existen, aunque lleguen PAYMENTS_PROVIDER=culqi y llaves. La app arranca igual, con aviso."""
import io
import json

import pytest
from django.core.management import call_command
from rest_framework.test import APIClient

from apps.payments.checks import culqi_config_check
from apps.payments.models import Payment, PaymentEvent
from apps.payments.providers.culqi_client import CulqiClient
from tests.factories import make_order, make_product

pytestmark = pytest.mark.django_db
SECRET = "secreto-webhook"
PUBLIC = "/api/v1/store-settings/public/"


@pytest.fixture
def culqi_con_llaves(settings, monkeypatch):
    """Todo Culqi configurado menos el interruptor. Si algo intentara hablar con Culqi, el test falla."""
    settings.CULQI_ENABLED = False
    settings.PAYMENTS_PROVIDER = "culqi"
    settings.CULQI_PUBLIC_KEY = "pk_test_x"
    settings.CULQI_SECRET_KEY = "sk_test_x"
    settings.CULQI_WEBHOOK_SECRET = SECRET
    monkeypatch.setattr(CulqiClient, "_request", lambda *a, **k: pytest.fail("Con Culqi en pausa no se llama a su API"))
    return settings


def ids(issues):
    return [i.id for i in issues]


# --- Endpoints ---------------------------------------------------------------

@pytest.mark.parametrize("ruta", ["charge", "order"])
def test_cobro_y_orden_de_culqi_responden_404_con_el_interruptor_apagado(culqi_con_llaves, ruta):
    _, (v,) = make_product(stock_units=1)
    order = make_order(v)
    # Con CSRF exigido: el 404 llega antes que cualquier otra validación, como una ruta que no existe.
    client = APIClient(enforce_csrf_checks=True)
    r = client.post(f"/api/v1/orders/{order.public_token}/payments/culqi/{ruta}/", {"token_id": "tkn", "idempotency_key": "k"}, format="json")
    assert r.status_code == 404
    assert Payment.objects.count() == 0


def test_webhook_de_culqi_responde_404_con_el_interruptor_apagado(api, culqi_con_llaves):
    event = {"id": "evn_1", "type": "charge.creation.succeeded", "data": {"id": "chr_1"}}
    assert api.post(f"/api/v1/webhooks/culqi/{SECRET}/", event, format="json").status_code == 404
    assert PaymentEvent.objects.count() == 0


def test_al_encender_el_interruptor_los_endpoints_vuelven(api, culqi_con_llaves):
    culqi_con_llaves.CULQI_ENABLED = True
    r = api.post(f"/api/v1/webhooks/culqi/{SECRET}/", {"id": "evn_2", "type": "otro.evento", "data": {"id": "x"}}, format="json")
    assert r.status_code == 200 and r.json()["resultado"] == "ignorado"


# --- Configuración pública -----------------------------------------------------

@pytest.mark.parametrize("proveedor", ["culqi", "manual_yape_plin"])
def test_la_configuracion_publica_nunca_ofrece_tarjeta_con_el_interruptor_apagado(api, culqi_con_llaves, proveedor):
    culqi_con_llaves.PAYMENTS_PROVIDER = proveedor
    data = api.get(PUBLIC).json()
    assert data["payments_provider"] == "manual_yape_plin" and data["culqi_public_key"] == ""
    assert "pk_test" not in json.dumps(data) and "sk_test" not in json.dumps(data)


def test_con_el_interruptor_encendido_pero_sin_llaves_tampoco_se_ofrece_tarjeta(api, culqi_con_llaves):
    culqi_con_llaves.CULQI_ENABLED = True
    culqi_con_llaves.CULQI_SECRET_KEY = ""
    assert api.get(PUBLIC).json()["payments_provider"] == "manual_yape_plin"


# --- Avisos al arrancar (system checks) -----------------------------------------

def test_aviso_si_payments_provider_es_culqi_con_el_interruptor_apagado_y_la_app_arranca_igual(culqi_con_llaves):
    assert ids(culqi_config_check()) == ["payments.W001"]
    err = io.StringIO()
    call_command("check", stderr=err)  # es un aviso, no un error: no lanza SystemCheckError
    assert "payments.W001" in err.getvalue()


@pytest.mark.parametrize("falta", ["CULQI_PUBLIC_KEY", "CULQI_SECRET_KEY"])
def test_aviso_si_el_interruptor_esta_encendido_sin_llaves(culqi_con_llaves, falta):
    culqi_con_llaves.CULQI_ENABLED = True
    setattr(culqi_con_llaves, falta, "")
    assert ids(culqi_config_check()) == ["payments.W002"]


def test_sin_avisos_con_la_configuracion_de_lanzamiento_ni_con_culqi_completo(settings):
    settings.CULQI_ENABLED = False
    settings.PAYMENTS_PROVIDER = "manual_yape_plin"
    assert culqi_config_check() == []
    settings.CULQI_ENABLED = True
    settings.PAYMENTS_PROVIDER = "culqi"
    settings.CULQI_PUBLIC_KEY = "pk_test_x"
    settings.CULQI_SECRET_KEY = "sk_test_x"
    assert culqi_config_check() == []
