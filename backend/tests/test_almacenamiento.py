"""Fotos y comprobantes: disco local (por defecto) o Supabase Storage por S3, y comprobantes siempre privados."""
import io
import os

import environ
import pytest
from django.core.exceptions import ImproperlyConfigured
from django.core.files.storage import storages
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from PIL import Image

from apps.catalog.models import ProductImage
from apps.core.storage import PrivateFileSystemStorage
from apps.payments.models import Payment
from config.storage import storages_settings
from tests.factories import make_order, make_product, make_user

# moto lee los endpoints S3 propios al importarse: se define antes. Es un dominio de prueba, no hay red.
MOTO_ENDPOINT = "https://proyecto.storage.supabase.test"
os.environ.setdefault("MOTO_S3_CUSTOM_ENDPOINTS", MOTO_ENDPOINT)
from moto import mock_aws  # noqa: E402

A = "/api/v1/admin"
SUPABASE_ENV = {
    "MEDIA_STORAGE": "s3",
    "MEDIA_S3_ENDPOINT_URL": "https://abcdefghijklmnop.storage.supabase.co/storage/v1/s3",
    "MEDIA_S3_REGION": "sa-east-1",
    "MEDIA_S3_ACCESS_KEY_ID": "llave-de-prueba",
    "MEDIA_S3_SECRET_ACCESS_KEY": "secreto-de-prueba",
    "MEDIA_S3_PUBLIC_BUCKET": "fotos",
    "MEDIA_S3_PRIVATE_BUCKET": "comprobantes",
    "MEDIA_PUBLIC_BASE_URL": "https://abcdefghijklmnop.supabase.co/storage/v1/object/public/fotos",
}


def png(name="captura.png", color="pink"):
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), color).save(buf, "PNG")
    return SimpleUploadedFile(name, buf.getvalue(), content_type="image/png")


def s3_config(monkeypatch, **overrides):
    for name in ("MEDIA_STORAGE", *SUPABASE_ENV):
        monkeypatch.delenv(name, raising=False)
    for name, value in {**SUPABASE_ENV, **overrides}.items():
        monkeypatch.setenv(name, value)
    return storages_settings(environ.Env(), private_root="/no/se/usa", comprobantes_expire=120)


def subir_comprobante(api, order, metodo="yape"):
    r = api.post(f"/api/v1/orders/{order.public_token}/payments/manual/", {"comprobante": png(), "metodo": metodo}, format="multipart")
    assert r.status_code == 201, r.content
    return Payment.objects.get(pedido=order)


# --- Configuración ---------------------------------------------------------------------------------

def test_sin_variables_todo_queda_en_disco_y_los_comprobantes_en_carpeta_privada(monkeypatch, tmp_path):
    monkeypatch.delenv("MEDIA_STORAGE", raising=False)
    config, origins = storages_settings(environ.Env(), private_root=tmp_path / "privado")
    assert config["default"]["BACKEND"] == "django.core.files.storage.FileSystemStorage"
    assert config["comprobantes"] == {"BACKEND": "apps.core.storage.PrivateFileSystemStorage", "OPTIONS": {"location": str(tmp_path / "privado")}}
    assert origins == []


def test_s3_con_bucket_publico_para_fotos_y_privado_para_comprobantes(monkeypatch):
    config, origins = s3_config(monkeypatch)
    fotos, privados = config["default"]["OPTIONS"], config["comprobantes"]["OPTIONS"]
    assert config["default"]["BACKEND"] == config["comprobantes"]["BACKEND"] == "storages.backends.s3.S3Storage"
    assert (fotos["bucket_name"], fotos["querystring_auth"]) == ("fotos", False)
    assert fotos["custom_domain"] == "abcdefghijklmnop.supabase.co/storage/v1/object/public/fotos"
    assert (privados["bucket_name"], privados["querystring_auth"], privados["querystring_expire"]) == ("comprobantes", True, 120)
    assert privados["custom_domain"] is None and privados["default_acl"] is None
    assert origins == ["https://abcdefghijklmnop.storage.supabase.co", "https://abcdefghijklmnop.supabase.co"]


def test_url_publica_de_fotos_y_url_firmada_corta_de_comprobantes_sin_red(monkeypatch, settings):
    config, _ = s3_config(monkeypatch)
    settings.STORAGES = config
    assert storages["default"].url("productos/abc.jpg") == "https://abcdefghijklmnop.supabase.co/storage/v1/object/public/fotos/productos/abc.jpg"
    signed = storages["comprobantes"].url("comprobantes/abc.jpg", expire=120)
    assert signed.startswith("https://abcdefghijklmnop.storage.supabase.co/storage/v1/s3/comprobantes/comprobantes/abc.jpg?")
    assert "X-Amz-Expires=120" in signed and "X-Amz-Signature=" in signed and "X-Amz-Credential=llave-de-prueba" in signed


def test_s3_incompleto_no_arranca(monkeypatch):
    with pytest.raises(ImproperlyConfigured, match="MEDIA_S3_SECRET_ACCESS_KEY"):
        s3_config(monkeypatch, MEDIA_S3_SECRET_ACCESS_KEY="")
    with pytest.raises(ImproperlyConfigured, match="https"):
        s3_config(monkeypatch, MEDIA_PUBLIC_BASE_URL="http://abc.supabase.co/storage/v1/object/public/fotos")


def test_un_valor_viejo_de_media_storage_sigue_en_disco_local(monkeypatch):
    with pytest.warns(UserWarning, match="cloudinary"):
        config, origins = s3_config(monkeypatch, MEDIA_STORAGE="cloudinary")
    assert config["default"]["BACKEND"] == "django.core.files.storage.FileSystemStorage" and origins == []


def test_la_carpeta_privada_no_tiene_url_publica(tmp_path):
    with pytest.raises(ValueError):
        PrivateFileSystemStorage(location=tmp_path).url("comprobantes/x.png")


# --- Comprobantes en disco local --------------------------------------------------------------------

@pytest.fixture
def disco(settings, tmp_path):
    """Carpeta pública (Caddy la sirve en /media) y carpeta privada separadas, como en producción."""
    settings.MEDIA_ROOT = tmp_path / "media"
    settings.STORAGES = {
        **settings.STORAGES,
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "comprobantes": {"BACKEND": "apps.core.storage.PrivateFileSystemStorage", "OPTIONS": {"location": str(tmp_path / "privado")}},
    }
    return tmp_path


@pytest.fixture
def pago_con_comprobante(db, api, disco):
    _, (v,) = make_product(stock_units=1)
    return subir_comprobante(api, make_order(v))


@pytest.mark.django_db
def test_el_comprobante_se_guarda_fuera_de_la_carpeta_publica(pago_con_comprobante, disco):
    name = pago_con_comprobante.comprobante.name
    assert name.startswith("comprobantes/")
    assert (disco / "privado" / name).is_file()
    assert not (disco / "media" / name).exists()


@pytest.mark.django_db
def test_la_administradora_ve_el_comprobante_por_la_vista_protegida(api, admin_role, pago_con_comprobante):
    api.force_authenticate(admin_role)
    detail = api.get(f"{A}/orders/{pago_con_comprobante.pedido_id}/").json()
    url = detail["pagos"][0]["comprobante"]
    assert url == f"{A}/payments/{pago_con_comprobante.pk}/comprobante/"
    r = api.get(url)
    assert r.status_code == 200 and r["Content-Type"] == "image/png"
    assert r["Cache-Control"] == "private, no-store"
    with pago_con_comprobante.comprobante.open("rb") as fh:
        assert b"".join(r.streaming_content) == fh.read()


@pytest.mark.django_db
def test_el_superusuario_tambien_lo_ve(api, superuser, pago_con_comprobante):
    api.force_authenticate(superuser)
    assert api.get(f"{A}/payments/{pago_con_comprobante.pk}/comprobante/").status_code == 200


@pytest.mark.django_db
def test_nadie_sin_permiso_ve_comprobantes(api, staff_role, customer_user, pago_con_comprobante):
    url = f"{A}/payments/{pago_con_comprobante.pk}/comprobante/"
    assert api.get(url).status_code in (401, 403)  # visitante
    api.force_authenticate(customer_user)
    assert api.get(url).status_code == 403  # clienta (aunque sea la dueña del pedido)
    api.force_authenticate(staff_role)
    assert api.get(url).status_code == 403  # Staff no ve pagos
    api.force_authenticate(make_user("suelta", staff=True))
    assert api.get(url).status_code == 403  # is_staff sin rol


@pytest.mark.django_db
def test_con_2fa_obligatorio_una_sesion_sin_verificar_no_ve_comprobantes(api, admin_role, pago_con_comprobante, settings):
    settings.ADMIN_REQUIRE_2FA = True
    api.force_authenticate(admin_role)
    assert api.get(f"{A}/payments/{pago_con_comprobante.pk}/comprobante/").status_code == 403


@pytest.mark.django_db
def test_pago_sin_comprobante_o_inexistente_da_404(api, admin_role, disco):
    _, (v,) = make_product(stock_units=1)
    payment = Payment.objects.create(pedido=make_order(v), proveedor="manual_yape_plin", monto=100, idempotency_key="sin")
    api.force_authenticate(admin_role)
    assert api.get(f"{A}/payments/{payment.pk}/comprobante/").status_code == 404
    assert api.get(f"{A}/payments/999999/comprobante/").status_code == 404
    assert api.get(f"{A}/orders/{payment.pedido_id}/").json()["pagos"][0]["comprobante"] is None


@pytest.mark.django_db
def test_aprobar_y_rechazar_siguen_funcionando_con_la_ruta_del_comprobante(api, admin_role, pago_con_comprobante):
    api.force_authenticate(admin_role)
    assert api.post(f"{A}/payments/{pago_con_comprobante.pk}/approve/").status_code == 200
    assert api.post(f"{A}/payments/{pago_con_comprobante.pk}/comprobante/").status_code in (403, 405)


@pytest.mark.django_db
def test_el_admin_de_django_muestra_el_comprobante_por_la_vista_protegida(superuser, pago_con_comprobante, settings):
    client = Client()
    client.force_login(superuser)
    html = client.get(f"/{settings.ADMIN_URL_PATH}payments/payment/").content.decode()
    assert f"{A}/payments/{pago_con_comprobante.pk}/comprobante/" in html
    assert "/media/comprobantes/" not in html


# --- Supabase Storage simulado con moto (sin red) ---------------------------------------------------

@pytest.fixture
def supabase(monkeypatch, settings):
    config, _ = s3_config(monkeypatch, MEDIA_S3_ENDPOINT_URL=MOTO_ENDPOINT)
    with mock_aws():
        import boto3

        s3 = boto3.client(
            "s3", endpoint_url=MOTO_ENDPOINT, region_name="sa-east-1",
            aws_access_key_id="llave-de-prueba", aws_secret_access_key="secreto-de-prueba",
        )
        for bucket in ("fotos", "comprobantes"):
            s3.create_bucket(Bucket=bucket, CreateBucketConfiguration={"LocationConstraint": "sa-east-1"})
        settings.STORAGES = config
        yield s3


def keys(s3, bucket):
    return [o["Key"] for o in s3.list_objects_v2(Bucket=bucket).get("Contents", [])]


@pytest.mark.django_db
def test_con_s3_el_comprobante_va_al_bucket_privado_y_se_ve_con_url_firmada(api, admin_role, supabase):
    _, (v,) = make_product(stock_units=1)
    payment = subir_comprobante(api, make_order(v), metodo="transferencia")
    assert keys(supabase, "comprobantes") == [payment.comprobante.name]
    assert keys(supabase, "fotos") == []
    head = supabase.head_object(Bucket="comprobantes", Key=payment.comprobante.name)
    assert head["ContentType"] == "image/png" and head["CacheControl"] == "private, no-store"

    url = f"{A}/payments/{payment.pk}/comprobante/"
    assert api.get(url).status_code in (401, 403)  # sin sesión, ni siquiera se genera la firma
    api.force_authenticate(admin_role)
    r = api.get(url)
    assert r.status_code == 302 and r["Cache-Control"] == "private, no-store"
    signed = r["Location"]
    assert signed.startswith(f"{MOTO_ENDPOINT}/comprobantes/{payment.comprobante.name}?")
    assert "X-Amz-Expires=120" in signed and "X-Amz-Signature=" in signed


@pytest.mark.django_db
def test_con_s3_el_staff_no_obtiene_url_firmada(api, staff_role, supabase):
    _, (v,) = make_product(stock_units=1)
    payment = subir_comprobante(api, make_order(v))
    api.force_authenticate(staff_role)
    r = api.get(f"{A}/payments/{payment.pk}/comprobante/")
    assert r.status_code == 403 and "Location" not in r


@pytest.mark.django_db
def test_con_s3_las_fotos_van_al_bucket_publico_con_url_directa(api, admin_role, supabase):
    product, _ = make_product(slug="foto-s3")
    api.force_authenticate(admin_role)
    r = api.post(f"{A}/products/{product.pk}/images/", {"imagen": png("bolso.png")}, format="multipart")
    assert r.status_code == 201, r.content
    image = ProductImage.objects.get(producto=product)
    assert keys(supabase, "fotos") == [image.imagen.name] and keys(supabase, "comprobantes") == []
    assert r.json()[0]["url"] == f"{SUPABASE_ENV['MEDIA_PUBLIC_BASE_URL']}/{image.imagen.name}"
    head = supabase.head_object(Bucket="fotos", Key=image.imagen.name)
    assert head["CacheControl"].startswith("public")
