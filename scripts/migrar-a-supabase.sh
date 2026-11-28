#!/bin/sh
# Copia la base actual de la tienda (Postgres del compose) a una base vacía de Supabase, activa RLS y compara
# la cantidad de filas tabla por tabla. Guía completa: docs/supabase.md.
#
# Uso, en el servidor y con la tienda DETENIDA (que nadie compre mientras se copia):
#   $P stop backend worker beat frontend
#   $P run --rm -e DESTINO_DATABASE_URL='postgresql://postgres.REF:CLAVE@HOST:5432/postgres?sslmode=require' \
#     backup sh /scripts/migrar-a-supabase.sh
#
# Variables: DESTINO_DATABASE_URL (obligatoria; usa la conexión directa o el pooler en MODO SESIÓN, no el de
#            transacción), origen en PGHOST PGUSER PGPASSWORD PGDATABASE (los del compose) u ORIGEN_DATABASE_URL,
#            BACKUP_DIR (def. /backups; ahí queda el volcado usado), FORZAR=si para escribir en una base que ya
#            tiene tablas (no recomendado).
set -eu

DEST="${DESTINO_DATABASE_URL:?Falta DESTINO_DATABASE_URL (la cadena de conexión de Supabase)}"
SRC="${ORIGEN_DATABASE_URL:-${PGDATABASE:?Falta PGDATABASE u ORIGEN_DATABASE_URL}}"
DIR="${BACKUP_DIR:-/backups}"
STAMP="$(date +%Y%m%d-%H%M%S)"
FILE="$DIR/migracion-$STAMP.dump"
SQL_RLS="$(dirname "$0")/supabase-rls.sql"

case "$DEST" in
  *sslmode=*) ;;
  *\?*) DEST="$DEST&sslmode=require" ;;
  *) DEST="$DEST?sslmode=require" ;;
esac

echo "1/5 Revisando que la base de destino esté vacía…"
EXISTENTES="$(psql "$DEST" -tAX -c "select count(*) from pg_tables where schemaname = 'public'")"
if [ "$EXISTENTES" != "0" ] && [ "${FORZAR:-}" != "si" ]; then
  echo "ERROR: la base de destino ya tiene $EXISTENTES tablas en public. Usa un proyecto nuevo (o FORZAR=si si sabes lo que haces)."
  exit 1
fi

echo "2/5 Volcando la base de origen…"
mkdir -p "$DIR"
pg_dump -Fc --no-owner --no-privileges --schema=public --dbname="$SRC" > "$FILE.tmp"
pg_restore -l "$FILE.tmp" > /dev/null
mv "$FILE.tmp" "$FILE"

echo "3/5 Restaurando en Supabase (una sola transacción: si algo falla, no queda nada a medias)…"
# El esquema public ya existe en Supabase (y no es nuestro): se restaura su contenido, no el esquema.
LISTA="$FILE.lista"
pg_restore -l "$FILE" | grep -v -E ' (SCHEMA - public|COMMENT - SCHEMA public) ' > "$LISTA"
pg_restore --no-owner --no-privileges --single-transaction -L "$LISTA" --dbname="$DEST" "$FILE"

echo "4/5 Activando RLS y quitando permisos a la API pública…"
psql "$DEST" -v ON_ERROR_STOP=1 -q -f "$SQL_RLS"

echo "5/5 Comparando filas por tabla…"
FALLA=0
for T in $(psql "$SRC" -tAX -c "select tablename from pg_tables where schemaname = 'public' order by 1"); do
  A="$(psql "$SRC" -tAX -c "select count(*) from public.\"$T\"")"
  B="$(psql "$DEST" -tAX -c "select count(*) from public.\"$T\"")"
  if [ "$A" = "$B" ]; then ESTADO="ok"; else ESTADO="DISTINTO"; FALLA=1; fi
  printf '%-40s origen=%-8s destino=%-8s %s\n' "$T" "$A" "$B" "$ESTADO"
done

if [ "$FALLA" -ne 0 ]; then
  echo "ERROR: hay tablas con distinta cantidad de filas. No cambies DATABASE_URL todavía."
  exit 1
fi
echo "Listo: la base quedó copiada en Supabase con RLS. Volcado usado: $FILE"
echo "Siguiente paso: DATABASE_URL en .env.prod y arrancar con docker-compose.supabase.yml (docs/supabase.md)."
