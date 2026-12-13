#!/usr/bin/env bash
# Despliega en el servidor las imágenes que publica la CI en GHCR (docs/despliegue.md, «Imágenes de GHCR»).
#
# Uso, desde la carpeta del repo en el servidor (después de git pull):
#   scripts/deploy.sh <tag>      # tag = SHA completo del commit de main, p. ej. "$(git rev-parse origin/main)"
#
# Pasos: 1) descarga las imágenes  2) respalda la base y los archivos  3) migra con la imagen nueva mientras la
# versión actual sigue atendiendo  4) cambia backend y tienda sin corte (scripts/reiniciar-sin-corte.sh: el nuevo
# se prende al lado del actual y este se apaga recién cuando el nuevo está sano), luego el resto, y espera los
# healthchecks  5) si algo falla, vuelve al tag anterior (el IMAGE_TAG de .env.prod). Solo si todo sale bien
# escribe el tag nuevo en IMAGE_TAG.
#
# Variables opcionales:
#   ENV_FILE=.env.prod
#   COMPOSE_FILES="docker-compose.prod.yml"                               # archivos de compose a usar
#   ESPERA_MAXIMA=300                                                     # segundos para quedar "healthy"
#   URL_SALUD=https://tu-dominio.pe/health/                               # chequeo final desde afuera
#   DESCARGAR=no      # imágenes ya presentes (p. ej. compiladas aquí con IMAGE_TAG=local ... build): no usa GHCR
set -euo pipefail

cd "$(dirname "$0")/.."

NUEVO="${1:-}"
ENV_FILE="${ENV_FILE:-.env.prod}"
COMPOSE_FILES="${COMPOSE_FILES:-docker-compose.prod.yml}"
ESPERA_MAXIMA="${ESPERA_MAXIMA:-300}"
URL_SALUD="${URL_SALUD:-}"
DESCARGAR="${DESCARGAR:-si}"

if [[ ! "$NUEVO" =~ ^[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}$ ]]; then
  echo "Uso: $0 <tag>   (el SHA completo del commit de main, p. ej. \"\$(git rev-parse origin/main)\")" >&2
  exit 2
fi
if [ ! -f "$ENV_FILE" ]; then
  echo "No existe $ENV_FILE (cópialo de .env.prod.example)." >&2
  exit 2
fi

ARCHIVOS=()
for archivo in $COMPOSE_FILES; do ARCHIVOS+=(-f "$archivo"); done
dc() { docker compose "${ARCHIVOS[@]}" --env-file "$ENV_FILE" "$@"; }
# La variable de entorno IMAGE_TAG manda sobre la de .env.prod.
con_tag() { local tag="$1"; shift; IMAGE_TAG="$tag" dc "$@"; }

# Tag que corre ahora. Vacío = "latest" local (lo que se compiló o descargó antes; este script no lo actualiza).
ANTERIOR="$(sed -n 's/^IMAGE_TAG=//p' "$ENV_FILE" | tail -n 1 | tr -d "\"' ")"
ANTERIOR="${ANTERIOR:-latest}"
echo "Desplegando $NUEVO (ahora corre: $ANTERIOR)"

volver_atras() {
  echo "==> FALLÓ el despliegue de $NUEVO. Vuelvo a $ANTERIOR." >&2
  dc logs --no-color --tail 30 backend worker frontend >&2 || true
  if [ "$ANTERIOR" != "latest" ] && [ "$DESCARGAR" != "no" ]; then
    con_tag "$ANTERIOR" pull --quiet backend frontend || echo "AVISO: no se pudo descargar $ANTERIOR; uso la copia local." >&2
  fi
  if con_tag "$ANTERIOR" up -d --no-build --wait --wait-timeout "$ESPERA_MAXIMA"; then
    echo "De vuelta en $ANTERIOR. IMAGE_TAG no cambió." >&2
  else
    echo "ATENCIÓN: $ANTERIOR tampoco quedó sano. Revisa: docker compose ... ps / logs." >&2
  fi
  echo "Si $NUEVO aplicó migraciones que $ANTERIOR no entiende, restaura el respaldo del paso 2 (docs/respaldos.md)." >&2
  exit 1
}

echo "==> 1/5 Descargando las imágenes $NUEVO"
if [ "$DESCARGAR" != "no" ]; then
  con_tag "$NUEVO" pull backend frontend
else
  echo "    DESCARGAR=no: uso las imágenes locales"
fi

# Volúmenes que dejó una versión anterior que corría como root: se les da dueño "app" (UID 10001) una sola vez.
if con_tag "$NUEVO" run --rm --no-deps -T --entrypoint sh backend -c \
  'find /app/media /app/private_media /app/staticfiles ! -user app -print -quit | grep -q .'; then
  echo "    Ajustando el dueño de los volúmenes media, private_media y static"
  con_tag "$NUEVO" run --rm --no-deps -T --user root --cap-add CHOWN --cap-add DAC_OVERRIDE --cap-add FOWNER \
    --entrypoint chown backend -R app:app /app/media /app/private_media /app/staticfiles
fi

echo "==> 2/5 Respaldo previo"
if [ -n "$(dc ps -q --status running backup)" ]; then
  dc exec -T backup sh /scripts/backup.sh
else
  echo "    AVISO: el servicio backup no está corriendo (¿primer despliegue?); sigo sin respaldo previo."
fi

echo "==> 3/5 Migraciones con $NUEVO (la versión actual sigue atendiendo)"
if ! con_tag "$NUEVO" run --rm -T backend python manage.py migrate --noinput; then
  echo "Las migraciones fallaron: no se cambió ningún contenedor. Revisa el error de arriba." >&2
  echo "Si quedó alguna aplicada a medias, restaura el respaldo del paso 2 (docs/respaldos.md)." >&2
  exit 1
fi

echo "==> 4/5 Cambiando backend y tienda a $NUEVO sin corte, y luego el resto (máx. ${ESPERA_MAXIMA}s por paso)"
IMAGE_TAG="$NUEVO" ENV_FILE="$ENV_FILE" COMPOSE_FILES="$COMPOSE_FILES" ESPERA_MAXIMA="$ESPERA_MAXIMA" \
  scripts/reiniciar-sin-corte.sh backend frontend || volver_atras
# worker, beat y los demás. backend y tienda ya corren la imagen nueva con esta misma configuración: no se recrean.
con_tag "$NUEVO" up -d --no-build --wait --wait-timeout "$ESPERA_MAXIMA" || volver_atras

if [ -n "$URL_SALUD" ]; then
  echo "    Chequeo desde afuera: $URL_SALUD"
  curl -fsS --retry 5 --retry-delay 3 --retry-all-errors --max-time 10 -o /dev/null "$URL_SALUD" || volver_atras
fi

echo "==> 5/5 Guardando IMAGE_TAG=$NUEVO en $ENV_FILE"
if grep -q '^IMAGE_TAG=' "$ENV_FILE"; then
  sed -i.bak "s/^IMAGE_TAG=.*/IMAGE_TAG=$NUEVO/" "$ENV_FILE" && rm -f "$ENV_FILE.bak"
else
  printf '\nIMAGE_TAG=%s\n' "$NUEVO" >> "$ENV_FILE"
fi

# Fotos listas de antemano (apps/integrations/fotos.py): el worker convierte en segundo plano las versiones que falten;
# las que ya estaban en la caché (volumen next_images) se saltan casi sin costo. Si falla, el despliegue igual sirve.
dc exec -T backend python manage.py calentar_fotos --en-cola \
  || echo "Aviso: no se pudieron encolar las fotos. Córrelo luego: python manage.py calentar_fotos --en-cola" >&2

dc ps
echo "Listo: corre $NUEVO."
