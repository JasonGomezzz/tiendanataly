"""Dónde se guardan los archivos subidos: disco local (como siempre) o Supabase Storage por S3.

Hay dos destinos:
- `default`: fotos de producto y de reseñas. Son públicas.
- `comprobantes`: capturas de pago de las clientas. Son PRIVADAS: nunca tienen URL pública; el panel las
  pide a `/api/v1/admin/payments/<id>/comprobante/`, que revisa permisos y entrega el archivo (disco) o
  redirige a una URL firmada que vence en `COMPROBANTES_URL_EXPIRA_SEGUNDOS` (S3).

Con `MEDIA_STORAGE=local` (o sin la variable) las fotos van a MEDIA_ROOT (Caddy las sirve en /media) y los
comprobantes a PRIVATE_MEDIA_ROOT, una carpeta que nadie sirve.
Con `MEDIA_STORAGE=s3` las fotos van al bucket público y los comprobantes al bucket privado.
"""
import warnings
from urllib.parse import urlsplit

from django.core.exceptions import ImproperlyConfigured

S3_REQUIRED = (
    "MEDIA_S3_ENDPOINT_URL",
    "MEDIA_S3_REGION",
    "MEDIA_S3_ACCESS_KEY_ID",
    "MEDIA_S3_SECRET_ACCESS_KEY",
    "MEDIA_S3_PUBLIC_BUCKET",
    "MEDIA_S3_PRIVATE_BUCKET",
    "MEDIA_PUBLIC_BASE_URL",
)
STATICFILES = {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}


def _origin(url):
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}"


def storages_settings(env, *, private_root, comprobantes_expire=120):
    """Devuelve (STORAGES, orígenes extra para img-src de la CSP)."""
    mode = env("MEDIA_STORAGE", default="local").strip().lower() or "local"
    if mode not in ("local", "s3"):
        # Valores viejos (p. ej. «cloudinary», que nunca se integró) siguen funcionando como hasta hoy: disco local.
        warnings.warn(f"MEDIA_STORAGE=«{mode}» no existe; se usa el disco local. Valores: local | s3.", stacklevel=2)
        mode = "local"
    if mode == "local":
        return {
            "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
            "comprobantes": {
                "BACKEND": "apps.core.storage.PrivateFileSystemStorage",
                "OPTIONS": {"location": str(private_root)},
            },
            "staticfiles": STATICFILES,
        }, []

    values = {name: env(name, default="").strip() for name in S3_REQUIRED}
    missing = [name for name, value in values.items() if not value]
    if missing:
        raise ImproperlyConfigured(f"MEDIA_STORAGE=s3 necesita: {', '.join(missing)}.")
    public_base = values["MEDIA_PUBLIC_BASE_URL"].rstrip("/")
    if not public_base.startswith("https://"):
        raise ImproperlyConfigured("MEDIA_PUBLIC_BASE_URL debe empezar con https://")

    from botocore.config import Config

    common = {
        "endpoint_url": values["MEDIA_S3_ENDPOINT_URL"],
        "region_name": values["MEDIA_S3_REGION"],
        "access_key": values["MEDIA_S3_ACCESS_KEY_ID"],
        "secret_key": values["MEDIA_S3_SECRET_ACCESS_KEY"],
        # Supabase no admite ACL por objeto: la visibilidad la decide el bucket (público o privado).
        "default_acl": None,
        # Los nombres ya son UUID (apps.core.validators.uuid_upload_path): nunca chocan.
        "file_overwrite": True,
        "client_config": Config(
            signature_version="s3v4",
            s3={"addressing_style": "path"},
            # Solo los checksums que S3 exige: los servicios compatibles no siempre aceptan los nuevos por defecto.
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
        ),
    }
    storages = {
        "default": {
            "BACKEND": "storages.backends.s3.S3Storage",
            "OPTIONS": {
                **common,
                "bucket_name": values["MEDIA_S3_PUBLIC_BUCKET"],
                # URL pública directa del bucket público (sin firma): .../storage/v1/object/public/<bucket>
                "custom_domain": public_base.removeprefix("https://"),
                "querystring_auth": False,
                "object_parameters": {"CacheControl": "public, max-age=2592000, immutable"},
            },
        },
        "comprobantes": {
            "BACKEND": "storages.backends.s3.S3Storage",
            "OPTIONS": {
                **common,
                "bucket_name": values["MEDIA_S3_PRIVATE_BUCKET"],
                "custom_domain": None,
                "querystring_auth": True,
                "querystring_expire": comprobantes_expire,
                "object_parameters": {"CacheControl": "private, no-store"},
            },
        },
        "staticfiles": STATICFILES,
    }
    origins = sorted({_origin(public_base), _origin(values["MEDIA_S3_ENDPOINT_URL"])})
    return storages, origins
