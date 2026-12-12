# Respaldos y restauración

## Qué se respalda
- **Base de datos** (pedidos, stock, clientas, pagos): `pg_dump` en formato custom → `db-AAAAMMDD-HHMMSS.dump`.
- **Fotos**: `media-AAAAMMDD-HHMMSS.tar.gz` (volumen `media`).
- **Comprobantes de pago**: `media-privado-AAAAMMDD-HHMMSS.tar.gz` (volumen `private_media`, que nadie publica).

El servicio `backup` del compose de producción hace una copia al arrancar y luego cada 24 h, y borra las de más de `BACKUP_KEEP_DAYS` (14 por defecto). Las copias quedan en el volumen `backups` **del mismo servidor**.

Cada respaldo se **verifica al crearse** (`pg_restore -l`): un volcado cortado no se da por bueno.

## Copia fuera del servidor (lo más importante)

Un respaldo que vive solo en el servidor no sirve si el servidor se pierde. El servicio `backup` ya sabe copiar cada respaldo a otro lugar con rclone, **cifrado** (los respaldos tienen datos personales de las clientas):

1. Crea un bucket en **Cloudflare R2** (10 GB al mes gratis; revisa en su página el plan vigente) y una llave de API con permiso de lectura y escritura **solo para ese bucket**. La cuenta de Cloudflare es la de la dueña, la misma del DNS.
2. En el servidor: `cp .env.offsite.example .env.offsite`, completa los valores y `chmod 600 .env.offsite`. La frase de cifrado se guarda **también fuera del servidor**: sin ella no se puede restaurar.
3. En `.env.prod`: `BACKUP_OFFSITE=offsite:nataly-respaldos` (y `BACKUP_OFFSITE_KEEP_DAYS`, 30 por defecto).
4. `$P up -d` y revisa `$P logs backup`: debe decir *Copia externa lista*. Comprueba el contenido con `$P exec backup rclone ls offsite:nataly-respaldos`.

Probado con un destino local cifrado: los nombres de archivo salen ilegibles en el destino y `rclone ls` los muestra descifrados.

## Aviso si el respaldo falla o deja de llegar

Pon en `.env.prod` `BACKUP_PING_URL` con la dirección de un monitor gratuito (por ejemplo healthchecks.io: crea un chequeo diario y copia su URL de «ping»). El servicio la llama al terminar bien, y le agrega `/fail` si algo falla; si un día no llega ningún aviso, el monitor te escribe. Así te enteras tú antes que la dueña.

## Respaldo manual
```bash
P="docker compose -f docker-compose.prod.yml --env-file .env.prod"
$P exec backup sh /scripts/backup.sh
$P exec backup ls -la /backups
```

## Restaurar (probado)

**1. Probar la restauración en una base de prueba** (no toca la real; hazlo cada mes):
```bash
$P exec backup sh /scripts/restore.sh /backups/db-AAAAMMDD-HHMMSS.dump restauracion_prueba
$P exec backup psql -d restauracion_prueba -c "select count(*) from catalog_product;"
$P exec backup dropdb restauracion_prueba
```
Resultado de la prueba hecha en desarrollo: 12 productos, 10 movimientos de inventario y 0 pedidos en el original = lo mismo en la base restaurada.

**2. Restaurar de verdad (desastre):**
```bash
$P stop backend worker beat frontend            # la base queda sin uso
$P exec backup sh /scripts/restore.sh /backups/db-AAAAMMDD-HHMMSS.dump nataly
$P up -d
$P exec backend python manage.py audit_stock    # confirma que el stock coincide con los movimientos
```
(`nataly` = valor de `POSTGRES_DB`; `restore.sh` borra y recrea esa base.) Fotos: `tar -xzf media-AAAAMMDD-HHMMSS.tar.gz -C <volumen media>`. Comprobantes: `tar -xzf media-privado-AAAAMMDD-HHMMSS.tar.gz -C <volumen private_media>`.

## Con la base o los archivos fuera del servidor (no se usa hoy)

Si algún día la base pasa a un PostgreSQL gestionado (`DATABASE_URL` en `.env.prod`), el mismo servicio `backup` la respalda por esa URL **con SSL** (si la URL no trae `sslmode`, exige `require`) y solo el esquema `public`, así que el volcado se restaura en cualquier PostgreSQL: `sh /scripts/restore.sh <dump> "$DATABASE_URL"`. Si las fotos pasan a un almacenamiento S3 compatible (`MEDIA_STORAGE=s3`), `BACKUP_MEDIA_REMOTES` (remotos de rclone en `.env.offsite`) baja un espejo de cada bucket y lo empaqueta en un `.tar.gz` por bucket. Ver los comentarios de `scripts/backup.sh`.

## Reglas
- Prueba la restauración al menos una vez al mes y antes de cada actualización grande.
- Los respaldos contienen datos personales: protégelos igual que la base (Ley 29733).
