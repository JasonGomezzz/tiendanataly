#!/bin/sh
# Fija backend/requirements.txt y requirements-dev.txt (versiones exactas y hashes) a partir de los .in, con
# pip-compile dentro de un contenedor con el MISMO Python que la imagen del backend (lee el FROM del Dockerfile).
#
# Uso, desde la raíz del repo:
#   sh scripts/compilar-requirements.sh                            # tras editar un .in; no sube lo demás
#   sh scripts/compilar-requirements.sh --upgrade-package django   # sube una dependencia dentro de su rango
#   sh scripts/compilar-requirements.sh --upgrade                  # sube todo dentro de los rangos
# Después: reconstruir (docker compose build backend), correr los tests y commitear los .in y los .txt juntos.
set -eu

cd "$(dirname "$0")/../backend"
PYTHON_IMAGE="$(sed -n 's/^FROM \(python:[^ ]*\).*/\1/p' Dockerfile | head -n 1)"
PIP_TOOLS_VERSION=7.7.0
OPCIONES="--generate-hashes --allow-unsafe --strip-extras --quiet"

docker run --rm -v "$PWD:/src" -w /src -e PIP_DISABLE_PIP_VERSION_CHECK=1 -e PIP_ROOT_USER_ACTION=ignore \
  "$PYTHON_IMAGE" sh -euc "
    pip install --quiet pip-tools==$PIP_TOOLS_VERSION
    # Primero producción: requirements-dev.in la usa como restricción (-c requirements.txt).
    pip-compile $OPCIONES $* --output-file=requirements.txt requirements.in
    pip-compile $OPCIONES $* --output-file=requirements-dev.txt requirements-dev.in
  "
echo "Listo: backend/requirements.txt y backend/requirements-dev.txt (Python de $PYTHON_IMAGE)."
