#!/bin/sh
# Respaldo de PostgreSQL (formato custom, comprimido) + fotos/comprobantes subidos.
# Opcional: copia FUERA del servidor con rclone y aviso a un monitor (healthchecks.io u otro) al terminar.
#
# Variables: PGHOST PGUSER PGPASSWORD PGDATABASE, BACKUP_DIR (def. /backups), BACKUP_KEEP_DAYS (def. 14),
#            BACKUP_OFFSITE (destino de rclone, p. ej. offsite:marle-respaldos), BACKUP_OFFSITE_KEEP_DAYS (def. 30),
#            BACKUP_PING_URL (se llama al terminar bien; con /fail al final si algo falla)
#            DATABASE_URL: si existe (base en Supabase), se respalda esa base en vez de PG*; siempre con SSL.
#            BACKUP_MEDIA_REMOTES: buckets de rclone a respaldar si las fotos/comprobantes están en Supabase Storage
#            (p. ej. "supabase:fotos supabase:comprobantes"). Los respaldos de Supabase NO incluyen esos archivos.
set -eu

DIR="${BACKUP_DIR:-/backups}"
KEEP="${BACKUP_KEEP_DAYS:-14}"
OFFSITE="${BACKUP_OFFSITE:-}"
OFFSITE_KEEP="${BACKUP_OFFSITE_KEEP_DAYS:-30}"
PING="${BACKUP_PING_URL:-}"
STAMP="$(date +%Y%m%d-%H%M%S)"

ping_monitor() {
  [ -n "$PING" ] || return 0
  wget -q -T 10 -O /dev/null "${PING}${1:-}" 2>/dev/null || echo "AVISO: no se pudo avisar al monitor"
}

finish() {
  code=$?
  if [ "$code" -eq 0 ]; then
    ping_monitor ""
  else
    echo "ERROR: el respaldo falló (código $code)"
    rm -f "$DIR/db-$STAMP.dump.tmp"
    ping_monitor "/fail"
  fi
}
trap finish EXIT

mkdir -p "$DIR"
if [ -n "${DATABASE_URL:-}" ]; then
  DB_URL="$DATABASE_URL"
  # La base externa va cifrada: si la URL no dice sslmode, se exige SSL.
  case "$DB_URL" in
    *sslmode=*) ;;
    *\?*) DB_URL="$DB_URL&sslmode=require" ;;
    *) DB_URL="$DB_URL?sslmode=require" ;;
  esac
  case "$DB_URL" in
    *sslmode=disable*|*sslmode=allow*|*sslmode=prefer*) echo "AVISO: DATABASE_URL no exige SSL (solo vale para pruebas locales)" ;;
  esac
  # Solo el esquema public (las tablas de Django), sin dueños ni permisos de los roles propios de Supabase:
  # así el volcado se restaura igual en Supabase que en cualquier PostgreSQL.
  pg_dump -Fc --no-owner --no-privileges --schema=public --dbname="$DB_URL" > "$DIR/db-$STAMP.dump.tmp"
else
  pg_dump -Fc --no-owner "$PGDATABASE" > "$DIR/db-$STAMP.dump.tmp"
fi
# Un volcado cortado no sirve: comprobar que se puede leer antes de darlo por bueno.
pg_restore -l "$DIR/db-$STAMP.dump.tmp" > /dev/null
mv "$DIR/db-$STAMP.dump.tmp" "$DIR/db-$STAMP.dump"

# Empaqueta una carpeta si tiene algo: media-<nombre>-FECHA.tar.gz (la retención y la copia externa usan media-*).
pack() {
  if [ -d "$2" ] && [ "$(ls -A "$2" 2>/dev/null)" ]; then
    tar -czf "$DIR/$1-$STAMP.tar.gz" -C "$2" .
  fi
}
pack media /media                   # fotos en disco
pack media-privado /media-privado   # comprobantes de pago en disco (carpeta privada)

# Fotos y comprobantes en Supabase Storage: espejo local con rclone (solo baja lo nuevo) y luego un .tar.gz por bucket.
for REMOTE in ${BACKUP_MEDIA_REMOTES:-}; do
  command -v rclone > /dev/null 2>&1 || { echo "ERROR: hay BACKUP_MEDIA_REMOTES pero rclone no está instalado"; exit 1; }
  NAME="$(printf '%s' "$REMOTE" | tr -c 'A-Za-z0-9_-' '-')"
  rclone sync "$REMOTE" "$DIR/.espejo/$NAME"
  pack "media-$NAME" "$DIR/.espejo/$NAME"
done

# Retención local: borra respaldos con más de $KEEP días
find "$DIR" -type f \( -name 'db-*.dump' -o -name 'media-*.tar.gz' \) -mtime +"$KEEP" -delete

echo "Respaldo listo: $DIR/db-$STAMP.dump ($(du -h "$DIR/db-$STAMP.dump" | cut -f1))"

if [ -n "$OFFSITE" ]; then
  command -v rclone > /dev/null 2>&1 || { echo "ERROR: hay BACKUP_OFFSITE pero rclone no está instalado"; exit 1; }
  rclone copy "$DIR" "$OFFSITE" --include 'db-*.dump' --include 'media-*.tar.gz'
  rclone delete "$OFFSITE" --min-age "${OFFSITE_KEEP}d" --include 'db-*.dump' --include 'media-*.tar.gz'
  echo "Copia externa lista: $OFFSITE"
else
  echo "RECUERDA: sin BACKUP_OFFSITE los respaldos viven solo en este servidor (ver docs/respaldos.md)."
fi
