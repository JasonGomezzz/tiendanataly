# syntax=docker/dockerfile:1
# Una sola receta, dos imágenes (multi-stage) que parten de la MISMA base (Python y librerías del sistema):
#   - prod (la de por defecto): docker-compose.prod.yml y la CI que publica en GHCR. Solo dependencias de
#     producción, código de solo lectura y usuario sin privilegios.
#   - dev: docker-compose.yml (target: dev). Suma pytest, moto y pip-audit; el código se monta desde el disco.
# Las versiones salen de requirements*.txt, fijadas con hashes (ver scripts/compilar-requirements.sh).
FROM python:3.13-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_ROOT_USER_ACTION=ignore

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends libjpeg62-turbo zlib1g \
    && rm -rf /var/lib/apt/lists/*


FROM base AS dev

COPY requirements.txt requirements-dev.txt ./
RUN pip install --require-hashes -r requirements-dev.txt

COPY . .

EXPOSE 8000
CMD ["python", "manage.py", "runserver", "0.0.0.0:8000"]


FROM base AS prod

COPY requirements.txt /tmp/requirements.txt
RUN pip install --require-hashes -r /tmp/requirements.txt && rm /tmp/requirements.txt

# Usuario sin privilegios con UID fijo (los archivos subidos quedan con 10001 en los volúmenes).
RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --create-home --home-dir /home/app --shell /usr/sbin/nologin app

# Solo el código de la app (sin tests ni archivos de desarrollo), de root y de solo lectura para "app".
COPY manage.py ./
COPY config ./config
COPY apps ./apps

# Bytecode compilado al construir (el usuario app no puede escribirlo) y las únicas carpetas en las que escribe:
# fotos, comprobantes y estáticos. Un volumen NUEVO montado ahí hereda este dueño.
RUN python -m compileall -q manage.py config apps \
    && mkdir -p media private_media staticfiles \
    && chown app:app media private_media staticfiles

USER app

EXPOSE 8000
# Mismo chequeo que docker-compose.prod.yml. El header evita la redirección a HTTPS que Django haría a una petición
# interna sin proxy. worker y beat usan esta imagen con otro comando: el compose les pone su propio chequeo.
HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=10 \
    CMD ["python", "-c", "import urllib.request as u; u.urlopen(u.Request('http://localhost:8000/health/', headers={'X-Forwarded-Proto': 'https'}), timeout=4)"]
# /dev/shm: el latido de los workers de gunicorn no pasa por el disco del contenedor.
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "3", "--timeout", "60", "--access-logfile", "-", "--worker-tmp-dir", "/dev/shm"]
