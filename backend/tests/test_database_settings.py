"""Conexión a la base: Postgres del compose (POSTGRES_*) o base externa por DATABASE_URL (Supabase)."""
import json
import os
import subprocess
import sys

import environ
import pytest
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db.utils import ConnectionHandler

from config.database import assert_ssl, database_settings

SESSION_URL = "postgresql://postgres.abcdefghijklmnop:cl%40ve%2Fsecreta@aws-0-sa-east-1.pooler.supabase.com:5432/postgres"
TRANSACTION_URL = SESSION_URL.replace(":5432/", ":6543/")


@pytest.fixture
def env(monkeypatch):
    for name in ("DATABASE_URL", "DATABASE_POOL_MODE", "DATABASE_CONN_MAX_AGE", "DATABASE_CONNECT_TIMEOUT"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("POSTGRES_DB", "tienda")
    monkeypatch.setenv("POSTGRES_USER", "tienda_user")
    monkeypatch.setenv("POSTGRES_PASSWORD", "clave-local")
    monkeypatch.setenv("POSTGRES_HOST", "db")
    monkeypatch.setenv("POSTGRES_PORT", "5432")
    return monkeypatch


def build():
    return database_settings(environ.Env())


def test_sin_database_url_sigue_el_postgres_del_compose(env):
    cfg = build()
    assert cfg == {
        "ENGINE": "django.db.backends.postgresql", "NAME": "tienda", "USER": "tienda_user", "PASSWORD": "clave-local",
        "HOST": "db", "PORT": "5432", "CONN_MAX_AGE": 60,
    }


def test_database_url_vacia_equivale_a_no_tenerla(env):
    env.setenv("DATABASE_URL", "")
    assert build()["HOST"] == "db"


def test_supabase_en_modo_sesion_con_ssl_obligatorio(env):
    env.setenv("DATABASE_URL", SESSION_URL)
    cfg = build()
    assert cfg["ENGINE"] == "django.db.backends.postgresql"
    assert (cfg["NAME"], cfg["USER"], cfg["HOST"], cfg["PORT"]) == ("postgres", "postgres.abcdefghijklmnop", "aws-0-sa-east-1.pooler.supabase.com", 5432)
    assert cfg["PASSWORD"] == "cl@ve/secreta"  # la URL se decodifica
    assert cfg["OPTIONS"]["sslmode"] == "require"
    assert cfg["OPTIONS"]["connect_timeout"] == 10
    assert cfg["CONN_MAX_AGE"] == 60 and cfg["CONN_HEALTH_CHECKS"] is True
    assert cfg["DISABLE_SERVER_SIDE_CURSORS"] is False


def test_modo_transaccion_apaga_cursores_del_servidor_y_no_usa_prepared_statements(env):
    env.setenv("DATABASE_URL", TRANSACTION_URL)
    env.setenv("DATABASE_POOL_MODE", "transaction")
    cfg = build()
    assert cfg["PORT"] == 6543 and cfg["DISABLE_SERVER_SIDE_CURSORS"] is True
    # Lo que Django le pasa de verdad a psycopg: sin prepared statements ni parámetros del lado del servidor.
    params = ConnectionHandler({"default": cfg})["default"].get_connection_params()
    assert params["prepare_threshold"] is None
    assert params["cursor_factory"].__name__ == "Cursor"
    assert params["sslmode"] == "require"


def test_el_sslmode_de_la_url_se_respeta(env):
    env.setenv("DATABASE_URL", f"{SESSION_URL}?sslmode=verify-full&sslrootcert=/certs/supabase.crt")
    cfg = build()
    assert cfg["OPTIONS"]["sslmode"] == "verify-full" and cfg["OPTIONS"]["sslrootcert"] == "/certs/supabase.crt"


def test_tiempos_de_conexion_configurables(env):
    env.setenv("DATABASE_URL", SESSION_URL)
    env.setenv("DATABASE_CONN_MAX_AGE", "0")
    env.setenv("DATABASE_CONNECT_TIMEOUT", "5")
    cfg = build()
    assert cfg["CONN_MAX_AGE"] == 0 and cfg["OPTIONS"]["connect_timeout"] == 5


@pytest.mark.parametrize("variables, mensaje", [
    ({"DATABASE_URL": SESSION_URL, "DATABASE_POOL_MODE": "statement"}, "DATABASE_POOL_MODE"),
    ({"DATABASE_URL": "mysql://u:p@host:3306/tienda"}, "PostgreSQL"),
    ({"DATABASE_URL": f"{SESSION_URL}?server_side_binding=true"}, "server_side_binding"),
])
def test_configuraciones_invalidas_no_arrancan(env, variables, mensaje):
    for name, value in variables.items():
        env.setenv(name, value)
    with pytest.raises(ImproperlyConfigured, match=mensaje):
        build()


@pytest.mark.parametrize("sslmode", ["disable", "allow", "prefer", ""])
def test_en_produccion_una_base_externa_sin_cifrado_se_rechaza(sslmode):
    cfg = {"HOST": "aws-0-sa-east-1.pooler.supabase.com", "OPTIONS": {"sslmode": sslmode} if sslmode else {}}
    with pytest.raises(ImproperlyConfigured, match="SSL"):
        assert_ssl(cfg)


@pytest.mark.parametrize("host, sslmode", [("aws-0-sa-east-1.pooler.supabase.com", "require"), ("db.abc.supabase.co", "verify-full"), ("db", "disable")])
def test_ssl_aceptado(host, sslmode):
    assert_ssl({"HOST": host, "OPTIONS": {"sslmode": sslmode}}) is None


# --- Los settings reales (en un proceso aparte, como arranca gunicorn) -----------------------------

def _load_settings(module, **extra):
    env = {k: v for k, v in os.environ.items() if k not in ("DATABASE_URL", "DATABASE_POOL_MODE", "MEDIA_STORAGE")}
    env.update({"DJANGO_SETTINGS_MODULE": module, "DJANGO_SECRET_KEY": "clave-solo-para-tests", **extra})
    code = "import json; from django.conf import settings; print(json.dumps(settings.DATABASES['default'], default=str))"
    return subprocess.run([sys.executable, "-c", code], cwd=settings.BASE_DIR, env=env, capture_output=True, text=True, timeout=60)


def test_produccion_con_supabase_usa_la_url_y_ssl():
    r = _load_settings("config.settings.prod", DATABASE_URL=SESSION_URL)
    assert r.returncode == 0, r.stderr
    cfg = json.loads(r.stdout.strip().splitlines()[-1])
    assert cfg["HOST"] == "aws-0-sa-east-1.pooler.supabase.com" and cfg["OPTIONS"]["sslmode"] == "require"


def test_produccion_con_base_externa_sin_ssl_no_arranca():
    r = _load_settings("config.settings.prod", DATABASE_URL=f"{SESSION_URL}?sslmode=disable")
    assert r.returncode != 0 and "SSL" in r.stderr


def test_produccion_sin_database_url_usa_el_postgres_del_compose():
    r = _load_settings("config.settings.prod", POSTGRES_HOST="db")
    assert r.returncode == 0, r.stderr
    cfg = json.loads(r.stdout.strip().splitlines()[-1])
    assert cfg["HOST"] == "db" and "OPTIONS" not in cfg
