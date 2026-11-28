"""Limpieza diaria de datos vencidos (Ley 29733): cada regla, lo que NUNCA toca, --dry-run e idempotencia."""
import io
from datetime import date, timedelta
from decimal import Decimal
from io import StringIO

import pytest
from django.contrib.sessions.backends.db import SessionStore
from django.contrib.sessions.models import Session
from django.core.exceptions import ImproperlyConfigured
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import CommandError, call_command
from django.utils import timezone
from PIL import Image

from apps.accounts.models import Address, Consent, Customer
from apps.cart.models import Cart, CartItem
from apps.core import retencion
from apps.core.storage import PrivateFileSystemStorage
from apps.core.tasks import limpiar_datos_vencidos as tarea_diaria
from apps.integrations.models import WebhookOutbox
from apps.orders.models import Order
from apps.orders.reports import sales_report
from apps.payments.models import Payment, PaymentEvent
from config.celery import app as celery_app
from tests.factories import make_customer, make_order, make_product, make_user

pytestmark = pytest.mark.django_db
E = Order.Estado
P = Payment.Estado


def hace(dias):
    return timezone.now() - timedelta(days=dias)


def png():
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), "pink").save(buf, "PNG")
    return SimpleUploadedFile("captura.png", buf.getvalue(), content_type="image/png")


def correr(*args):
    out, err = StringIO(), StringIO()
    call_command("limpiar_datos_vencidos", *args, stdout=out, stderr=err)
    return out.getvalue(), err.getvalue()


@pytest.fixture
def variante(db):
    _, (v,) = make_product(stock_units=0)
    return v


def pedido(variante, estado, *, dias, customer=None, direccion=None, notas="", **extra):
    order = make_order(variante, customer=customer, reserve=False)
    Order.objects.filter(pk=order.pk).update(
        estado=estado, creado_en=hace(dias), actualizado_en=hace(dias), notas=notas,
        direccion_entrega=direccion if direccion is not None else {}, **extra,
    )
    return Order.objects.get(pk=order.pk)


def pago(order, estado, *, dias=0, con_archivo=True):
    p = Payment.objects.create(
        pedido=order, proveedor="manual_yape_plin", metodo="yape", monto=Decimal("100"), estado=estado,
        idempotency_key=f"pago-{Payment.objects.count() + 1}", comprobante=png() if con_archivo else "",
    )
    Payment.objects.filter(pk=p.pk).update(revisado_en=hace(dias) if estado in (P.APROBADO, P.RECHAZADO) else None, actualizado_en=hace(dias))
    return Payment.objects.get(pk=p.pk)


def direccion_completa(distrito="Miraflores"):
    return {
        "departamento": "Lima", "provincia": "Lima", "distrito": distrito, "ubigeo": "150122",
        "direccion": "Av. Larco 123, dpto 401", "referencia": "Frente al parque, puerta azul",
    }


# --- Carritos ---------------------------------------------------------------------------------------------

def test_borra_carritos_sin_actividad_y_conserva_los_recientes(variante):
    viejo, reciente = Cart.objects.create(), Cart.objects.create()
    CartItem.objects.create(cart=viejo, variante=variante)
    Cart.objects.filter(pk=viejo.pk).update(actualizado_en=hace(31))
    Cart.objects.filter(pk=reciente.pk).update(actualizado_en=hace(29))

    assert retencion.limpiar_datos_vencidos().conteos["carritos"] == 1
    assert list(Cart.objects.all()) == [reciente]
    assert not CartItem.objects.exists()


def test_agregar_cambiar_o_quitar_productos_cuenta_como_actividad(api):
    _, (v,) = make_product(stock_units=5)
    r = api.post("/api/v1/cart/items/", {"variante_id": v.pk, "cantidad": 1}, format="json")
    cart = Cart.objects.get()
    item_id = r.json()["items"][0]["id"]

    for accion in (
        lambda: api.post("/api/v1/cart/items/", {"variante_id": v.pk, "cantidad": 1}, format="json"),
        lambda: api.patch(f"/api/v1/cart/items/{item_id}/", {"cantidad": 3}, format="json"),
        lambda: api.delete(f"/api/v1/cart/items/{item_id}/"),
    ):
        Cart.objects.filter(pk=cart.pk).update(actualizado_en=hace(40))
        assert accion().status_code in (200, 201)
        cart.refresh_from_db()
        assert cart.actualizado_en > hace(1)
    assert retencion.limpiar_datos_vencidos().conteos["carritos"] == 0


# --- Sesiones -----------------------------------------------------------------------------------------------

def test_borra_las_sesiones_vencidas(settings):
    assert settings.SESSION_ENGINE == "django.contrib.sessions.backends.db"  # motor por defecto: sesiones en la base
    vencida, vigente = SessionStore(), SessionStore()
    vencida.create()
    vigente.create()
    Session.objects.filter(pk=vencida.session_key).update(expire_date=hace(1))

    assert retencion.limpiar_datos_vencidos().conteos["sesiones"] == 1
    assert list(Session.objects.values_list("pk", flat=True)) == [vigente.session_key]


def test_con_sesiones_en_cache_no_falla(settings):
    settings.SESSION_ENGINE = "django.contrib.sessions.backends.cache"
    assert retencion.limpiar_datos_vencidos().conteos["sesiones"] == 0
    assert retencion.limpiar_datos_vencidos(dry_run=True).conteos["sesiones"] == 0


# --- Outbox y eventos de pago --------------------------------------------------------------------------------

def test_borra_solo_los_eventos_salientes_enviados_hace_mas_de_90_dias():
    def evento(estado, enviado_dias):
        e = WebhookOutbox.objects.create(evento="order.created", payload={"cliente": "Ana"}, estado=estado)
        WebhookOutbox.objects.filter(pk=e.pk).update(creado_en=hace(200), enviado_en=hace(enviado_dias) if enviado_dias is not None else None)
        return e

    evento(WebhookOutbox.Estado.ENVIADO, 91)
    reciente = evento(WebhookOutbox.Estado.ENVIADO, 89)
    pendiente = evento(WebhookOutbox.Estado.PENDIENTE, None)
    fallido = evento(WebhookOutbox.Estado.FALLIDO, None)

    assert retencion.limpiar_datos_vencidos().conteos["outbox"] == 1
    assert set(WebhookOutbox.objects.values_list("pk", flat=True)) == {reciente.pk, pendiente.pk, fallido.pk}


def test_borra_solo_los_eventos_de_pago_procesados_hace_mas_de_180_dias():
    def evento(n, procesado, dias):
        e = PaymentEvent.objects.create(proveedor="culqi", event_id=f"evt_{n}", payload={"email": "a@b.com"}, procesado=procesado)
        PaymentEvent.objects.filter(pk=e.pk).update(recibido_en=hace(dias))
        return e

    evento(1, True, 181)
    reciente = evento(2, True, 179)
    sin_procesar = evento(3, False, 400)

    assert retencion.limpiar_datos_vencidos().conteos["eventos_pago"] == 1
    assert set(PaymentEvent.objects.values_list("pk", flat=True)) == {reciente.pk, sin_procesar.pk}


# --- Comprobantes ------------------------------------------------------------------------------------------------

def test_borra_el_archivo_de_comprobantes_rechazados_viejos_y_deja_el_registro(variante):
    order = pedido(variante, E.PENDIENTE_PAGO, dias=100)
    rechazado = pago(order, P.RECHAZADO, dias=91)
    archivo, storage = rechazado.comprobante.name, rechazado.comprobante.storage
    reciente = pago(order, P.RECHAZADO, dias=89)
    assert storage.exists(archivo)

    assert retencion.limpiar_datos_vencidos().conteos["comprobantes"] == 1

    rechazado.refresh_from_db()
    assert not rechazado.comprobante and not storage.exists(archivo)
    assert rechazado.estado == P.RECHAZADO and rechazado.monto == Decimal("100")  # el registro del pago queda
    reciente.refresh_from_db()
    assert reciente.comprobante and storage.exists(reciente.comprobante.name)


def test_nunca_toca_comprobantes_aprobados_ni_en_revision_aunque_sean_viejos(variante):
    aprobado = pago(pedido(variante, E.ENTREGADO, dias=900), P.APROBADO, dias=900)
    en_revision = pago(pedido(variante, E.PENDIENTE_PAGO, dias=900), P.EN_REVISION, dias=900)

    assert retencion.limpiar_datos_vencidos().conteos["comprobantes"] == 0
    for p in (aprobado, en_revision):
        p.refresh_from_db()
        assert p.comprobante and p.comprobante.storage.exists(p.comprobante.name)


def test_si_el_almacenamiento_falla_el_registro_queda_y_se_reintenta(variante, monkeypatch):
    order = pedido(variante, E.PENDIENTE_PAGO, dias=100)
    falla, ok = pago(order, P.RECHAZADO, dias=91), pago(order, P.RECHAZADO, dias=91)
    original = PrivateFileSystemStorage.delete

    def delete(self, name):
        if name == falla.comprobante.name:
            raise OSError("bucket no disponible")
        return original(self, name)

    monkeypatch.setattr(PrivateFileSystemStorage, "delete", delete)
    resultado = retencion.limpiar_datos_vencidos()
    assert resultado.conteos["comprobantes"] == 1 and resultado.comprobantes_con_error == [falla.pk]
    falla.refresh_from_db()
    ok.refresh_from_db()
    assert falla.comprobante and not ok.comprobante

    monkeypatch.undo()
    assert retencion.limpiar_datos_vencidos().conteos["comprobantes"] == 1  # al día siguiente sí sale
    falla.refresh_from_db()
    assert not falla.comprobante


# --- Pedidos sin pago ---------------------------------------------------------------------------------------------

def test_anonimiza_pedidos_expirados_o_cancelados_sin_pago_de_hace_mas_de_180_dias(variante):
    invitada = make_customer(nombre="Ana Pérez")
    Customer.objects.filter(pk=invitada.pk).update(email="ana@example.com", doc_tipo="DNI", doc_numero="12345678")
    Consent.objects.create(customer=invitada, tipo=Consent.Tipo.PRIVACIDAD, ip="203.0.113.9")
    expirado = pedido(
        variante, E.EXPIRADO, dias=181, customer=invitada, direccion=direccion_completa(), notas="Llamar a Ana al 999",
        doc_tipo="DNI", doc_numero="12345678", utm_source="instagram", utm_medium="social",
    )
    pago(expirado, P.RECHAZADO, dias=181, con_archivo=False)  # un pago rechazado no lo frena
    cancelado = pedido(variante, E.CANCELADO, dias=200, direccion=direccion_completa("Surco"))

    resultado = retencion.limpiar_datos_vencidos()
    assert resultado.conteos["pedidos"] == 2 and resultado.conteos["clientas"] == 2

    expirado.refresh_from_db()
    assert expirado.anonimizado
    assert expirado.direccion_entrega == {"departamento": "Lima", "provincia": "Lima", "distrito": "Miraflores", "ubigeo": "150122"}
    assert expirado.notas == "" and expirado.doc_tipo == "" and expirado.doc_numero == ""
    # Se conserva lo que no identifica a nadie: estado, montos, productos, ubigeo y UTM.
    assert expirado.estado == E.EXPIRADO and expirado.total_pen == Decimal("100") and expirado.items.count() == 1
    assert expirado.utm_source == "instagram"
    invitada.refresh_from_db()
    assert invitada.anonimizado and invitada.nombre == "Cliente eliminada"
    assert (invitada.telefono, invitada.email, invitada.doc_tipo, invitada.doc_numero) == ("", "", "", "")
    assert Consent.objects.get(customer=invitada).ip is None
    cancelado.refresh_from_db()
    assert cancelado.anonimizado and cancelado.cliente.anonimizado


def test_nunca_toca_pedidos_pagados_ni_con_pago_aprobado_o_en_revision(variante):
    def intacto(order):
        order.refresh_from_db()
        order.cliente.refresh_from_db()
        return (
            not order.anonimizado and order.direccion_entrega == direccion_completa() and order.notas == "nota"
            and not order.cliente.anonimizado and order.cliente.telefono == "999999999"
        )

    vendidos = [pedido(variante, estado, dias=900, direccion=direccion_completa(), notas="nota") for estado in (E.PAGADO, E.ENTREGADO, E.EN_CAMINO)]
    # Cancelado DESPUÉS de pagar (reembolso): el pago aprobado es respaldo contable.
    cancelado_pagado = pedido(variante, E.CANCELADO, dias=900, direccion=direccion_completa(), notas="nota")
    pago(cancelado_pagado, P.APROBADO, dias=900, con_archivo=False)
    # Expirado con un comprobante que nadie revisó todavía: puede aprobarse tarde.
    expirado_en_revision = pedido(variante, E.EXPIRADO, dias=900, direccion=direccion_completa(), notas="nota")
    pago(expirado_en_revision, P.EN_REVISION, dias=900, con_archivo=False)
    # Sin pago, pero con movimiento reciente o aún pendiente.
    reciente = pedido(variante, E.CANCELADO, dias=179, direccion=direccion_completa(), notas="nota")
    pendiente = pedido(variante, E.PENDIENTE_PAGO, dias=900, direccion=direccion_completa(), notas="nota")

    resultado = retencion.limpiar_datos_vencidos()
    assert resultado.conteos["pedidos"] == 0 and resultado.conteos["clientas"] == 0
    assert all(intacto(o) for o in [*vendidos, cancelado_pagado, expirado_en_revision, reciente, pendiente])


def test_la_clienta_solo_se_anonimiza_si_ninguno_de_sus_pedidos_hace_falta(variante):
    """Invitada con un pedido vencido y otro pagado: el vencido se anonimiza, sus datos de contacto quedan."""
    invitada = make_customer(nombre="Rosa")
    vencido = pedido(variante, E.EXPIRADO, dias=200, customer=invitada, direccion=direccion_completa())
    pedido(variante, E.PAGADO, dias=200, customer=invitada, direccion=direccion_completa())

    resultado = retencion.limpiar_datos_vencidos()
    assert resultado.conteos["pedidos"] == 1 and resultado.conteos["clientas"] == 0
    vencido.refresh_from_db()
    invitada.refresh_from_db()
    assert vencido.anonimizado and "direccion" not in vencido.direccion_entrega
    assert invitada.nombre == "Rosa" and invitada.telefono == "999999999" and not invitada.anonimizado


def test_las_clientas_con_cuenta_conservan_su_perfil(variante):
    user = make_user("con-cuenta")
    clienta = make_customer(user, nombre="Lucía")
    Address.objects.create(customer=clienta, destinatario="Lucía", telefono="999", distrito="Miraflores", direccion="Av. 1")
    vencido = pedido(variante, E.CANCELADO, dias=365, customer=clienta, direccion=direccion_completa())

    resultado = retencion.limpiar_datos_vencidos()
    assert resultado.conteos["pedidos"] == 1 and resultado.conteos["clientas"] == 0
    vencido.refresh_from_db()
    clienta.refresh_from_db()
    user.refresh_from_db()
    assert vencido.anonimizado and "referencia" not in vencido.direccion_entrega
    assert clienta.nombre == "Lucía" and clienta.addresses.count() == 1 and user.is_active and user.has_usable_password()


def test_la_pagina_ventas_no_cambia_al_anonimizar(variante):
    def ventas():
        return sales_report(date.today() - timedelta(days=400), date.today())

    def venta(estado, distrito, dias):
        return pedido(variante, estado, dias=dias, direccion=direccion_completa(distrito), utm_source="instagram", utm_medium="social", total_pen=Decimal("120"))

    venta(E.PAGADO, "Miraflores", 300)
    venta(E.EXPIRADO, "Surco", 300)
    venta(E.CANCELADO, "Miraflores", 250)
    antes = ventas()

    assert retencion.limpiar_datos_vencidos().conteos["pedidos"] == 2
    assert ventas() == antes
    assert antes["resumen"]["por_estado"][E.EXPIRADO] == 1 and antes["departamentos"][0]["nombre"] == "Lima"


# --- Configuración, --dry-run, idempotencia y tarea ----------------------------------------------------------------

@pytest.fixture
def todo_vencido(variante):
    """Un dato vencido de cada tipo (más un pedido pagado y un comprobante aprobado, que nunca se tocan)."""
    cart = Cart.objects.create()
    Cart.objects.filter(pk=cart.pk).update(actualizado_en=hace(60))
    sesion = SessionStore()
    sesion.create()
    Session.objects.filter(pk=sesion.session_key).update(expire_date=hace(2))
    e = WebhookOutbox.objects.create(evento="order.created", estado=WebhookOutbox.Estado.ENVIADO)
    WebhookOutbox.objects.filter(pk=e.pk).update(enviado_en=hace(100))
    ev = PaymentEvent.objects.create(proveedor="culqi", event_id="evt_viejo", procesado=True)
    PaymentEvent.objects.filter(pk=ev.pk).update(recibido_en=hace(200))
    expirado = pedido(variante, E.EXPIRADO, dias=300, direccion=direccion_completa())
    rechazado = pago(expirado, P.RECHAZADO, dias=300)
    pagado = pedido(variante, E.PAGADO, dias=900, direccion=direccion_completa())
    aprobado = pago(pagado, P.APROBADO, dias=900)
    return {"rechazado": rechazado, "aprobado": aprobado, "pagado": pagado}


TODO_UNO = {"carritos": 1, "sesiones": 1, "outbox": 1, "eventos_pago": 1, "comprobantes": 1, "pedidos": 1, "clientas": 1}
NADA = dict.fromkeys(TODO_UNO, 0)


def foto():
    """Estado completo de las tablas que toca la limpieza, para comparar antes y después."""
    return {
        "carritos": list(Cart.objects.order_by("pk").values()),
        "sesiones": list(Session.objects.order_by("pk").values_list("pk", flat=True)),
        "outbox": list(WebhookOutbox.objects.order_by("pk").values()),
        "eventos_pago": list(PaymentEvent.objects.order_by("pk").values()),
        "pagos": list(Payment.objects.order_by("pk").values()),
        "pedidos": list(Order.objects.order_by("pk").values()),
        "clientas": list(Customer.objects.order_by("pk").values()),
    }


def test_dry_run_cuenta_todo_y_no_cambia_nada(todo_vencido):
    antes = foto()
    resultado = retencion.limpiar_datos_vencidos(dry_run=True)
    assert resultado.dry_run and resultado.conteos == TODO_UNO
    assert foto() == antes
    rechazado = todo_vencido["rechazado"]
    assert rechazado.comprobante.storage.exists(rechazado.comprobante.name)


def test_comando_dry_run_y_luego_de_verdad(todo_vencido):
    antes = foto()
    out, _ = correr("--dry-run")
    assert "--dry-run: no se cambió nada" in out and "carritos sin actividad" in out
    assert "pedidos pagados, comprobantes aprobados" in out
    assert foto() == antes

    out, _ = correr()
    assert "Se borró o anonimizó:" in out
    assert not Cart.objects.exists() and Order.objects.get(estado=E.EXPIRADO).anonimizado


def test_es_idempotente_y_no_toca_lo_contable(todo_vencido):
    assert retencion.limpiar_datos_vencidos().conteos == TODO_UNO
    despues = foto()
    assert retencion.limpiar_datos_vencidos().conteos == NADA
    assert retencion.limpiar_datos_vencidos(dry_run=True).conteos == NADA
    assert foto() == despues

    aprobado, pagado = todo_vencido["aprobado"], todo_vencido["pagado"]
    aprobado.refresh_from_db()
    pagado.refresh_from_db()
    assert aprobado.comprobante and aprobado.comprobante.storage.exists(aprobado.comprobante.name)
    assert pagado.direccion_entrega == direccion_completa() and not pagado.anonimizado


def test_los_plazos_se_configuran_por_settings(variante, settings):
    settings.RETENCION_CARRITOS_DIAS = 5
    settings.RETENCION_PEDIDOS_SIN_PAGO_DIAS = 10
    cart = Cart.objects.create()
    Cart.objects.filter(pk=cart.pk).update(actualizado_en=hace(6))
    pedido(variante, E.EXPIRADO, dias=11, direccion=direccion_completa())

    resultado = retencion.limpiar_datos_vencidos()
    assert resultado.conteos["carritos"] == 1 and resultado.conteos["pedidos"] == 1
    assert retencion.plazos()["carritos_dias"] == 5


def test_trabaja_en_bloques(settings):
    settings.RETENCION_LOTE = 2
    for _ in range(5):
        Cart.objects.create()
    Cart.objects.update(actualizado_en=hace(31))
    assert retencion.limpiar_datos_vencidos().conteos["carritos"] == 5
    assert not Cart.objects.exists()


@pytest.mark.parametrize("valor", [0, -30, "30", None])
def test_un_plazo_invalido_frena_todo_sin_borrar(settings, valor):
    settings.RETENCION_PEDIDOS_SIN_PAGO_DIAS = valor
    cart = Cart.objects.create()
    Cart.objects.filter(pk=cart.pk).update(actualizado_en=hace(31))

    with pytest.raises(ImproperlyConfigured):
        retencion.limpiar_datos_vencidos()
    with pytest.raises(CommandError):
        correr("--dry-run")
    assert Cart.objects.exists()
    assert [e.id for e in retencion.retencion_config_check()] == ["core.E001"]


def test_tarea_diaria_en_el_beat_y_devuelve_los_conteos(todo_vencido):
    programada = celery_app.conf.beat_schedule["limpiar-datos-vencidos"]
    assert programada["task"] == "apps.core.tasks.limpiar_datos_vencidos"
    assert programada["schedule"].hour == {4} and programada["schedule"].minute == {0}

    assert tarea_diaria.delay().get() == {"dry_run": False, **TODO_UNO, "comprobantes_con_error": 0}


def test_la_pagina_de_privacidad_recibe_los_plazos(api, settings):
    settings.RETENCION_CARRITOS_DIAS = 45
    assert api.get("/api/v1/store-settings/public/").json()["retencion"] == {
        "carritos_dias": 45, "outbox_dias": 90, "eventos_pago_dias": 180,
        "comprobantes_rechazados_dias": 90, "pedidos_sin_pago_dias": 180,
    }
