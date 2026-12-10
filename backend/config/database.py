"""Conexión a PostgreSQL: Postgres del compose (POSTGRES_*) o una base externa por DATABASE_URL (Supabase).

Sin DATABASE_URL todo queda igual que siempre: el Postgres del compose con las variables POSTGRES_*.
Con DATABASE_URL (una base PostgreSQL gestionada; hoy no se usa):
- La conexión va cifrada: si la URL no trae `sslmode`, se usa `require`. En producción `prod.py` rechaza
  cualquier modo que no cifre (`disable`, `allow`, `prefer`).
- Conexiones persistentes (`DATABASE_CONN_MAX_AGE`, 60 s por defecto) con chequeo de salud antes de reusarlas,
  para sobrevivir a reinicios de la base o del pooler.
- `DATABASE_POOL_MODE`: `session` (conexión directa o pooler de Supabase en modo sesión, puerto 5432; lo
  recomendado) o `transaction` (pooler en modo transacción, puerto 6543). En modo transacción cada consulta
  puede caer en otra conexión del servidor, así que se apagan los cursores del lado del servidor. Los
  prepared statements ya vienen apagados: Django con psycopg 3 usa `prepare_threshold=None` y cursores con
  parámetros del lado del cliente, salvo que alguien active `server_side_binding` (aquí se impide).
"""
import environ
from django.core.exceptions import ImproperlyConfigured

POOL_MODES = ("session", "transaction")
# Modos de libpq que cifran la conexión. verify-ca/verify-full además validan el certificado (sslrootcert).
SSL_MODES_SEGUROS = ("require", "verify-ca", "verify-full")


def database_settings(env):
    """Devuelve el diccionario DATABASES["default"] según el entorno."""
    url = env("DATABASE_URL", default="").strip()
    if not url:
        return {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": env("POSTGRES_DB", default="tiendanataly"),
            "USER": env("POSTGRES_USER", default="tiendanataly"),
            "PASSWORD": env("POSTGRES_PASSWORD", default=""),
            "HOST": env("POSTGRES_HOST", default="db"),
            "PORT": env("POSTGRES_PORT", default="5432"),
            "CONN_MAX_AGE": 60,
        }

    config = environ.Env.db_url_config(url)
    if config.get("ENGINE") != "django.db.backends.postgresql":
        raise ImproperlyConfigured("DATABASE_URL debe ser de PostgreSQL (postgresql://...).")

    pool_mode = env("DATABASE_POOL_MODE", default="session").strip().lower()
    if pool_mode not in POOL_MODES:
        raise ImproperlyConfigured(f"DATABASE_POOL_MODE debe ser uno de {', '.join(POOL_MODES)}; llegó «{pool_mode}».")

    options = config.setdefault("OPTIONS", {})
    options.setdefault("sslmode", "require")
    # Si la base no responde, mejor fallar rápido que dejar colgado a gunicorn.
    options.setdefault("connect_timeout", env.int("DATABASE_CONNECT_TIMEOUT", default=10))
    if options.get("server_side_binding"):
        raise ImproperlyConfigured("No actives server_side_binding: los poolers de Supabase no admiten prepared statements en modo transacción.")

    config["CONN_MAX_AGE"] = env.int("DATABASE_CONN_MAX_AGE", default=60)
    config["CONN_HEALTH_CHECKS"] = True
    config["DISABLE_SERVER_SIDE_CURSORS"] = pool_mode == "transaction"
    return config


def assert_ssl(db_settings):
    """En producción, una base externa sin cifrado no arranca (las credenciales y datos viajarían en claro)."""
    if db_settings.get("HOST") in ("db", "localhost", "127.0.0.1", ""):
        return  # Postgres del compose: misma máquina, red interna de Docker.
    sslmode = (db_settings.get("OPTIONS") or {}).get("sslmode", "")
    if sslmode not in SSL_MODES_SEGUROS:
        raise ImproperlyConfigured(
            f"La base externa debe usar SSL: pon sslmode=require (o verify-full) en DATABASE_URL; llegó «{sslmode or 'sin sslmode'}»."
        )
