from datetime import timedelta
from pathlib import Path

import environ

from config.database import database_settings
from config.storage import storages_settings

BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env()
environ.Env.read_env(BASE_DIR.parent / ".env")

SECRET_KEY = env("DJANGO_SECRET_KEY")
DEBUG = env.bool("DJANGO_DEBUG", default=False)
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])

INSTALLED_APPS = [
    "apps.core.apps.TiendaAdminConfig",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django_otp",
    "django_otp.plugins.otp_totp",
    "django_otp.plugins.otp_static",
    "axes",
    "corsheaders",
    "csp",
    "rest_framework",
    "django_filters",
    "apps.core.apps.CoreConfig",
    "apps.accounts",
    "apps.catalog",
    "apps.inventory",
    "apps.pricing",
    "apps.cart",
    "apps.orders",
    "apps.payments",
    "apps.shipping",
    "apps.legal",
    "apps.integrations.apps.IntegrationsConfig",
]

AUTH_USER_MODEL = "accounts.User"

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django_otp.middleware.OTPMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "csp.middleware.CSPMiddleware",
    "apps.core.middleware.PermissionsPolicyMiddleware",
    "axes.middleware.AxesMiddleware",
]

AUTHENTICATION_BACKENDS = [
    "axes.backends.AxesStandaloneBackend",
    "django.contrib.auth.backends.ModelBackend",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

# Sin DATABASE_URL: el Postgres del compose (POSTGRES_*), como siempre. Con DATABASE_URL: base externa
# (Supabase) con SSL obligatorio y modo del pooler en DATABASE_POOL_MODE. Detalle en config/database.py.
DATABASES = {"default": database_settings(env)}

REDIS_URL = env("REDIS_URL", default="redis://redis:6379/0")
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": REDIS_URL,
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "es-pe"
TIME_ZONE = "America/Lima"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"
# Permisos explícitos de lo que se sube: sin depender del umask del contenedor (en algunos hosts es 0000 y
# quedarían carpetas 777). Archivos 644 y carpetas 755: el usuario de la app escribe, los demás solo leen.
FILE_UPLOAD_PERMISSIONS = 0o644
FILE_UPLOAD_DIRECTORY_PERMISSIONS = 0o755
# Comprobantes de pago en disco local: carpeta que ni Caddy ni Django publican (ver apps/core/storage.py).
PRIVATE_MEDIA_ROOT = Path(env("PRIVATE_MEDIA_ROOT", default=str(BASE_DIR / "private_media")))
# Vida de la URL firmada de un comprobante cuando están en un bucket privado (Supabase Storage).
COMPROBANTES_URL_EXPIRA = env.int("COMPROBANTES_URL_EXPIRA_SEGUNDOS", default=120)
# MEDIA_STORAGE=local (por defecto, disco) o s3 (Supabase Storage: fotos en bucket público, comprobantes en privado).
STORAGES, MEDIA_STORAGE_ORIGINS = storages_settings(env, private_root=PRIVATE_MEDIA_ROOT, comprobantes_expire=COMPROBANTES_URL_EXPIRA)
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Sesión y CSRF (cookies HttpOnly; nunca tokens en localStorage) ---------
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = env.bool("SESSION_COOKIE_SECURE", default=False)
SESSION_COOKIE_AGE = 60 * 60 * 24 * 14  # clientas: 14 días
# Cuentas del panel (is_staff): la sesión vence a las N segundos de entrar, por API o por el admin de Django
# (apps/accounts/signals.py). 12 h por defecto.
STAFF_SESSION_SECONDS = env.int("STAFF_SESSION_SECONDS", default=60 * 60 * 12)
# Enlace para restablecer la contraseña: vence en estos segundos (1 h) y sirve una sola vez.
PASSWORD_RESET_TIMEOUT = env.int("PASSWORD_RESET_TIMEOUT", default=60 * 60)
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SECURE = env.bool("CSRF_COOKIE_SECURE", default=False)
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=[])

CORS_ALLOWED_ORIGINS = env.list("CORS_ALLOWED_ORIGINS", default=[])
CORS_ALLOW_CREDENTIALS = True

# --- Antispam (apps/core/antispam.py) -----------------------------------------
# Cloudflare Turnstile es opcional: sin llave secreta los formularios no lo piden (el honeypot sigue activo).
TURNSTILE_SECRET_KEY = env("TURNSTILE_SECRET_KEY", default="")
# Segundos máximos esperando a Cloudflare; si no responde, el formulario pasa (ver antispam.py).
TURNSTILE_TIMEOUT = env.float("TURNSTILE_TIMEOUT", default=5.0)

# --- Headers de seguridad ---------------------------------------------------
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"
X_FRAME_OPTIONS = "DENY"
SECURE_SSL_REDIRECT = env.bool("SECURE_SSL_REDIRECT", default=False)
SECURE_HSTS_SECONDS = env.int("SECURE_HSTS_SECONDS", default=0)
SECURE_HSTS_INCLUDE_SUBDOMAINS = SECURE_HSTS_SECONDS > 0
SECURE_HSTS_PRELOAD = SECURE_HSTS_SECONDS > 0
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

CONTENT_SECURITY_POLICY = {
    "DIRECTIVES": {
        "default-src": ["'self'"],
        "img-src": ["'self'", "data:", "https://res.cloudinary.com"],
        "style-src": ["'self'", "'unsafe-inline'"],
        "script-src": ["'self'"],
        "frame-ancestors": ["'none'"],
        "base-uri": ["'self'"],
        "form-action": ["'self'"],
    }
}
# Fotos en Supabase Storage (MEDIA_STORAGE=s3): el admin de Django las muestra desde ese dominio.
CONTENT_SECURITY_POLICY["DIRECTIVES"]["img-src"] += MEDIA_STORAGE_ORIGINS

# --- Subidas ----------------------------------------------------------------
DATA_UPLOAD_MAX_MEMORY_SIZE = 6 * 1024 * 1024
MAX_IMAGE_UPLOAD_BYTES = 5 * 1024 * 1024
ALLOWED_IMAGE_FORMATS = {"JPEG", "PNG", "WEBP"}
# Toda foto se guarda sin metadatos (GPS, celular, fecha) y con su lado mayor hasta este tope (apps/core/imagenes.py).
MAX_IMAGE_SIDE_PX = env.int("MAX_IMAGE_SIDE_PX", default=2560)

# --- Admin / 2FA ------------------------------------------------------------
ADMIN_URL_PATH = env("ADMIN_URL_PATH", default="panel-nataly-cambiar/")
ADMIN_REQUIRE_2FA = env.bool("ADMIN_REQUIRE_2FA", default=False)
OTP_TOTP_ISSUER = env("STORE_NAME", default="Marle Fashion")

# --- Bloqueo por intentos fallidos (django-axes) -----------------------------
AXES_FAILURE_LIMIT = 5
AXES_COOLOFF_TIME = timedelta(minutes=15)
AXES_LOCKOUT_PARAMETERS = [["ip_address", "username"]]
AXES_RESET_ON_SUCCESS = True
# Detrás de Caddy todos llegarían con la IP del proxy y un atacante bloquearía a todas las clientas:
# se usa la IP real (ver apps/core/ip.py).
BEHIND_PROXY = env.bool("BEHIND_PROXY", default=False)
AXES_CLIENT_IP_CALLABLE = "apps.core.ip.client_ip"
# El servidor de Next (SSR) llama directo a Django, sin Caddy: con este secreto compartido manda la IP real de la
# visitante y Django la usa para axes y los límites. Vacío: se ignora y todo sigue como antes (apps/core/ip.py).
INTERNAL_API_SECRET = env("INTERNAL_API_SECRET", default="")

# --- DRF --------------------------------------------------------------------
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework.authentication.SessionAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": [
        "rest_framework.parsers.JSONParser",
        "rest_framework.parsers.MultiPartParser",
    ],
    "DEFAULT_FILTER_BACKENDS": [
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.SearchFilter",
        "rest_framework.filters.OrderingFilter",
    ],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 24,
    "DEFAULT_THROTTLE_CLASSES": [
        # Las de DRF, pero por la IP real también en las peticiones del SSR (apps/core/throttling.py).
        "apps.core.throttling.AnonThrottle",
        "apps.core.throttling.UserThrottle",
    ],
    "NUM_PROXIES": 1 if env.bool("BEHIND_PROXY", default=False) else 0,
    # Límites por IP. Se pueden subir por entorno solo para pruebas de carga (THROTTLE_<NOMBRE>=1000/min).
    "DEFAULT_THROTTLE_RATES": {
        "anon": env("THROTTLE_ANON", default="120/min"),
        "user": env("THROTTLE_USER", default="240/min"),
        "login": env("THROTTLE_LOGIN", default="10/min"),
        "register": env("THROTTLE_REGISTER", default="5/min"),
        "google_login": env("THROTTLE_GOOGLE_LOGIN", default="10/min"),
        "password_reset": env("THROTTLE_PASSWORD_RESET", default="5/hour"),
        "email_verification": env("THROTTLE_EMAIL_VERIFICATION", default="5/hour"),
        "checkout": env("THROTTLE_CHECKOUT", default="10/min"),
        "complaint": env("THROTTLE_COMPLAINT", default="5/hour"),
        "places": env("THROTTLE_PLACES", default="40/min"),
        "shipping_quote": env("THROTTLE_SHIPPING_QUOTE", default="30/min"),
        # Servidor de Next sin visitante (compilación, ISR, caché de datos): cupo propio, aparte del de las visitantes.
        "ssr": env("THROTTLE_SSR", default="1200/min"),
    },
}

# --- Celery -----------------------------------------------------------------
CELERY_BROKER_URL = REDIS_URL
CELERY_RESULT_BACKEND = REDIS_URL
CELERY_TIMEZONE = TIME_ZONE
CELERY_TASK_ALWAYS_EAGER = False

# --- Conservación de datos (Ley 29733; tarea diaria limpiar_datos_vencidos en apps/core/retencion.py) ---
# Días antes de borrar o anonimizar cada dato. Los pedidos pagados y los comprobantes aprobados NO se tocan:
# son respaldo contable y su plazo lo define un contador. Si cambias un plazo, la página de privacidad lo toma sola.
RETENCION_CARRITOS_DIAS = env.int("RETENCION_CARRITOS_DIAS", default=30)
RETENCION_OUTBOX_ENVIADOS_DIAS = env.int("RETENCION_OUTBOX_ENVIADOS_DIAS", default=90)
RETENCION_EVENTOS_PAGO_DIAS = env.int("RETENCION_EVENTOS_PAGO_DIAS", default=180)
RETENCION_COMPROBANTES_RECHAZADOS_DIAS = env.int("RETENCION_COMPROBANTES_RECHAZADOS_DIAS", default=90)
RETENCION_PEDIDOS_SIN_PAGO_DIAS = env.int("RETENCION_PEDIDOS_SIN_PAGO_DIAS", default=180)
# Filas por transacción: bloques cortos para no frenar la tienda mientras limpia.
RETENCION_LOTE = env.int("RETENCION_LOTE", default=500)

# --- Negocio ----------------------------------------------------------------
STORE_NAME = env("STORE_NAME", default="Marle Fashion")
SITE_URL = env("NEXT_PUBLIC_SITE_URL", default="http://localhost:3000").rstrip("/")

# --- Google Maps (opcional: sin llaves, la tienda funciona igual con direcciones escritas a mano) --------
# Llave PÚBLICA del mapa del punto de recojo (Maps Embed API): se restringe por dominio en Google Cloud.
GOOGLE_MAPS_EMBED_KEY = env("GOOGLE_MAPS_EMBED_KEY", default="")
# Llave SECRETA de direcciones sugeridas (Places API nueva): solo vive en el servidor, nunca llega al navegador.
GOOGLE_PLACES_KEY = env("GOOGLE_PLACES_KEY", default="")
# Tope propio por día (autocompletar y detalle por separado): el costo nunca pasa de lo previsto aunque algo falle.
GOOGLE_PLACES_DAILY_LIMIT = env.int("GOOGLE_PLACES_DAILY_LIMIT", default=300)
# Solo cambia en pruebas locales con un Google simulado; en producción no se toca.
GOOGLE_PLACES_BASE = env("GOOGLE_PLACES_BASE", default="https://places.googleapis.com/v1")

# «Continuar con Google» (opcional; ver docs/acceso-con-google.md). ID de cliente web de Google Cloud: es público
# (el secreto del cliente no se usa en ninguna parte). Vacío = sin botón y sus endpoints responden 404.
GOOGLE_OAUTH_CLIENT_ID = env("GOOGLE_OAUTH_CLIENT_ID", default="").strip()

# Correo (recuperar contraseña). En desarrollo se imprime en consola.
EMAIL_HOST = env("EMAIL_HOST", default="")
EMAIL_PORT = env.int("EMAIL_PORT", default=587)
EMAIL_HOST_USER = env("EMAIL_HOST_USER", default="")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", default="")
EMAIL_USE_TLS = env.bool("EMAIL_USE_TLS", default=True)
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="Marle Fashion <no-responder@localhost>")
# Las clientas que se registran confirman su correo con un enlace firmado antes de ingresar (requiere SMTP).
# false solo en entornos sin correo: la cuenta se crea con sesión iniciada, como antes. El staff no cambia (2FA).
ACCOUNT_EMAIL_VERIFICATION = env.bool("ACCOUNT_EMAIL_VERIFICATION", default=True)
# Vida del enlace de confirmación en segundos (48 h).
EMAIL_VERIFICATION_TIMEOUT = env.int("EMAIL_VERIFICATION_TIMEOUT", default=60 * 60 * 48)
STORE_WHATSAPP = env("STORE_WHATSAPP", default="")
PAYMENTS_PROVIDER = env("PAYMENTS_PROVIDER", default="manual_yape_plin")
# Culqi EN PAUSA (decisión del 27 nov 2026): apagado, la tienda no ofrece tarjeta y sus endpoints responden 404
# aunque haya PAYMENTS_PROVIDER=culqi y llaves. Para retomarlo ver docs/pagos-culqi.md.
CULQI_ENABLED = env.bool("CULQI_ENABLED", default=False)
# Culqi. La clave secreta solo vive en el backend. CULQI_API_BASE y la unidad del monto (céntimos)
# deben confirmarse contra el sandbox antes de salir a producción (ver docs/pagos-culqi.md).
CULQI_PUBLIC_KEY = env("CULQI_PUBLIC_KEY", default="")
CULQI_SECRET_KEY = env("CULQI_SECRET_KEY", default="")
CULQI_API_BASE = env("CULQI_API_BASE", default="https://api.culqi.com/v2")
CULQI_WEBHOOK_SECRET = env("CULQI_WEBHOOK_SECRET", default="")
CULQI_WEBHOOK_BASIC_USER = env("CULQI_WEBHOOK_BASIC_USER", default="")
CULQI_WEBHOOK_BASIC_PASSWORD = env("CULQI_WEBHOOK_BASIC_PASSWORD", default="")
FRONTEND_URL = env("FRONTEND_URL", default="http://frontend:3000")
# Fotos listas de antemano (apps/integrations/fotos.py): el worker pide a Next cada foto nueva en estos anchos, en AVIF y
# WebP, para que la clienta reciba la versión ya convertida. Deben ser los images.deviceSizes de frontend/next.config.ts
# más el 384 de imageSizes que usan las tarjetas en celulares (tests/test_calentar_fotos.py lo vigila).
FOTOS_ANCHOS = [384, 640, 828, 1080, 1600]
FOTOS_CALIDAD = 75  # la calidad por defecto de next/image en la tienda
FOTOS_PRECALENTAR = env.bool("FOTOS_PRECALENTAR", default=True)
REVALIDATE_SECRET = env("REVALIDATE_SECRET", default="")
N8N_WEBHOOK_URL = env("N8N_WEBHOOK_URL", default="")
N8N_WEBHOOK_SECRET = env("N8N_WEBHOOK_SECRET", default="")
SEED_DIR = Path(env("SEED_DIR", default="/seed"))
# Sirve /media desde Django (el optimizador de imágenes de Next lo pide por dentro). Caddy los sirve al público.
SERVE_MEDIA = env.bool("SERVE_MEDIA", default=False)

# IGV vigente en Perú, usado al calcular comisiones de pasarela.
IGV_RATE = "0.18"

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "INFO"},
}
