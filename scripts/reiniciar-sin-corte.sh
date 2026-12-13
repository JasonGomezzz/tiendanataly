#!/usr/bin/env bash
# Cambia los contenedores del backend y de la tienda por la imagen actual SIN dejar la web sin atender.
#
# `docker compose up -d` apaga el contenedor viejo antes de prender el nuevo: el backend tarda 30-40 s en arrancar
# (migraciones, collectstatic, gunicorn) y en ese rato las páginas y las fotos que Next aún no había convertido
# fallan. Aquí, en cambio, por cada servicio:
#   1. se levanta un contenedor nuevo AL LADO del actual (--scale N+1 --no-recreate);
#   2. se espera a que su healthcheck diga "healthy" (mientras tanto, el actual sigue atendiendo);
#   3. recién entonces se apaga el actual, dándole 35 s para terminar lo que esté atendiendo.
# Mientras conviven, el DNS de Docker reparte las conexiones entre los dos, y Caddy reintenta (lb_try_duration) si una
# visita cae justo en el cambio. Si el nuevo no queda sano, se borra y el actual sigue como estaba.
#
# Uso, desde la carpeta del repo en el servidor, después de compilar o descargar las imágenes:
#   scripts/reiniciar-sin-corte.sh backend frontend
# Variables opcionales (las mismas de deploy.sh): ENV_FILE=.env.prod  COMPOSE_FILES="docker-compose.prod.yml"
#   ESPERA_MAXIMA=300 (segundos para quedar healthy)  IMAGE_TAG (manda sobre el de .env.prod)
#
# Solo para backend y frontend: tienen healthcheck, no publican puertos y no tienen nombre fijo. worker y beat se
# recrean con `up -d` (no atienden visitas, y beat tiene que ser uno solo).
set -euo pipefail

cd "$(dirname "$0")/.."

ENV_FILE="${ENV_FILE:-.env.prod}"
COMPOSE_FILES="${COMPOSE_FILES:-docker-compose.prod.yml}"
ESPERA_MAXIMA="${ESPERA_MAXIMA:-300}"

ARCHIVOS=()
for archivo in $COMPOSE_FILES; do ARCHIVOS+=(-f "$archivo"); done
dc() { docker compose "${ARCHIVOS[@]}" --env-file "$ENV_FILE" "$@"; }

if [ "$#" -eq 0 ]; then
  echo "Uso: $0 backend [frontend]" >&2
  exit 2
fi

# Espera a que el contenedor <id> quede healthy. Falla si queda unhealthy, desaparece o se acaba el tiempo.
esperar_sano() {
  local id="$1" fin=$((SECONDS + ESPERA_MAXIMA)) estado
  while [ "$SECONDS" -lt "$fin" ]; do
    estado="$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}sin-chequeo{{end}}' "$id" 2>/dev/null || echo desaparecido)"
    case "$estado" in
      healthy) return 0 ;;
      unhealthy | desaparecido | sin-chequeo)
        echo "    El contenedor nuevo quedó: $estado" >&2
        return 1
        ;;
    esac
    sleep 3
  done
  echo "    El contenedor nuevo no quedó healthy en ${ESPERA_MAXIMA}s" >&2
  return 1
}

for servicio in "$@"; do
  case "$servicio" in
    backend | frontend) ;;
    *)
      echo "Solo backend o frontend (pediste: $servicio). Los demás se recrean con up -d." >&2
      exit 2
      ;;
  esac

  actuales="$(dc ps -q "$servicio" | sort)"
  if [ -z "$actuales" ]; then
    echo "==> $servicio no estaba corriendo: lo levanto"
    dc up -d --no-build --no-deps --wait --wait-timeout "$ESPERA_MAXIMA" "$servicio"
    continue
  fi
  cuantos="$(printf '%s\n' "$actuales" | wc -l | tr -d ' ')"

  echo "==> $servicio: levanto uno nuevo junto al actual"
  dc up -d --no-build --no-deps --no-recreate --scale "$servicio=$((cuantos + 1))" "$servicio"
  nuevo="$(comm -13 <(printf '%s\n' "$actuales") <(dc ps -q "$servicio" | sort))"
  if [ -z "$nuevo" ]; then
    echo "No se creó el contenedor nuevo de $servicio; sigue el actual." >&2
    exit 1
  fi

  echo "    Esperando su healthcheck (máx. ${ESPERA_MAXIMA}s); el actual sigue atendiendo"
  if ! esperar_sano "$nuevo"; then
    docker logs --tail 30 "$nuevo" >&2 || true
    docker rm -f "$nuevo" >/dev/null
    echo "Borré el contenedor nuevo de $servicio; sigue el anterior, sin cambios." >&2
    exit 1
  fi

  echo "    El nuevo está sano: apago el anterior (35 s para terminar lo que atiende)"
  # shellcheck disable=SC2086  # varios ids, uno por línea
  docker stop -t 35 $actuales >/dev/null
  # shellcheck disable=SC2086
  docker rm $actuales >/dev/null
done

dc ps
