#!/bin/sh
# Restaura un respaldo de PostgreSQL en la base indicada (por defecto, una base NUEVA de prueba).
# Uso: sh restore.sh /backups/db-YYYYMMDD-HHMMSS.dump [base_destino]
# Variables: PGHOST PGUSER PGPASSWORD
#
# Base externa (Supabase, desastre): sh restore.sh /backups/db-...dump 'postgresql://...?sslmode=require'
# Reemplaza las tablas de la tienda en esa base (esquema public) en una sola transacción.
set -eu

FILE="${1:?Indica el archivo .dump}"
TARGET="${2:-restauracion_prueba}"

# El esquema public ya existe en toda base nueva (y en Supabase no es nuestro): se restaura su contenido, no el esquema.
LISTA="$(mktemp)"
pg_restore -l "$FILE" | grep -v -E ' (SCHEMA - public|COMMENT - SCHEMA public) ' > "$LISTA"

case "$TARGET" in
  postgres://*|postgresql://*)
    pg_restore --clean --if-exists --no-owner --no-privileges --single-transaction -L "$LISTA" --dbname="$TARGET" "$FILE"
    echo "Restaurado en la base externa. Vuelve a correr: psql \"\$DATABASE_URL\" -v ON_ERROR_STOP=1 -f scripts/supabase-rls.sql"
    exit 0
    ;;
esac

dropdb --if-exists "$TARGET"
createdb "$TARGET"
pg_restore --no-owner --exit-on-error -L "$LISTA" -d "$TARGET" "$FILE"
echo "Restaurado en la base «$TARGET»."
echo "Verifica: psql -d $TARGET -c 'select count(*) from catalog_product;'"
