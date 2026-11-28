# Respaldos y restauración

## Qué se respalda
- **Base de datos** (pedidos, stock, clientas, pagos): `pg_dump` en formato custom → `db-AAAAMMDD-HHMMSS.dump`.
- **Fotos**: `media-AAAAMMDD-HHMMSS.tar.gz` (volumen `media`).
- **Comprobantes de pago**: `media-privado-AAAAMMDD-HHMMSS.tar.gz` (volumen `private_media`, que nadie publica).
- **Con Supabase Storage**: un `media-<bucket>-AAAAMMDD-HHMMSS.tar.gz` por bucket (ver [Con la base en Supabase](#con-la-base-en-supabase)).

El servicio `backup` del compose de producción hace una copia al arrancar y luego cada 24 h, y borra las de más de `BACKUP_KEEP_DAYS` (14 por defecto). Las copias quedan en el volumen `backups` **del mismo servidor**.

Cada respaldo se **verifica al crearse** (`pg_restore -l`): un volcado cortado no se da por bueno.

## Copia fuera del servidor (lo más importante)

Un respaldo que vive solo en el servidor no sirve si el servidor se pierde. El servicio `backup` ya sabe copiar cada respaldo a otro lugar con rclone, **cifrado** (los respaldos tienen datos personales de las clientas):

1. Crea una cuenta en un almacenamiento externo (Backblaze B2, Cloudflare R2 o similar; revisa en su página el plan gratuito vigente) y una llave de acceso solo para ese bucket.
2. En el servidor: `cp .env.offsite.example .env.offsite`, completa los valores y `chmod 600 .env.offsite`. La frase de cifrado se guarda **también fuera del servidor**: sin ella no se puede restaurar.
3. En `.env.prod`: `BACKUP_OFFSITE=offsite:marle-respaldos` (y `BACKUP_OFFSITE_KEEP_DAYS`, 30 por defecto).
4. `$P up -d` y revisa `$P logs backup`: debe decir *Copia externa lista*. Comprueba el contenido con `$P exec backup rclone ls offsite:marle-respaldos`.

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
$P exec backup sh /scripts/restore.sh /backups/db-AAAAMMDD-HHMMSS.dump marle
$P up -d
$P exec backend python manage.py audit_stock    # confirma que el stock coincide con los movimientos
```
(`marle` = valor de `POSTGRES_DB`; `restore.sh` borra y recrea esa base.) Fotos: `tar -xzf media-AAAAMMDD-HHMMSS.tar.gz -C <volumen media>`. Comprobantes: `tar -xzf media-privado-AAAAMMDD-HHMMSS.tar.gz -C <volumen private_media>`.

## Con la base en Supabase

Con `DATABASE_URL` en `.env.prod` (ver [supabase.md](supabase.md)) el mismo servicio `backup` respalda la base de Supabase:

- `pg_dump` se conecta por `DATABASE_URL` **con SSL** (si la URL no trae `sslmode`, el script exige `require`; contra un servidor sin SSL falla en vez de copiar en claro).
- Vuelca solo el esquema `public` (las tablas de la tienda), sin dueños ni permisos de los roles propios de Supabase, así que el volcado se restaura igual en Supabase que en cualquier PostgreSQL.
- **Los respaldos de Supabase no incluyen los archivos de Storage.** Con `BACKUP_MEDIA_REMOTES="supabase:fotos supabase:comprobantes"` (y el remoto `supabase` en `.env.offsite`), el script baja un espejo de cada bucket con rclone (solo lo nuevo) y lo empaqueta en `media-supabase-fotos-…tar.gz` y `media-supabase-comprobantes-…tar.gz`.
- La copia externa cifrada (`BACKUP_OFFSITE`) y el aviso (`BACKUP_PING_URL`) funcionan igual que antes. Los respaldos diarios de Supabase (plan Pro, 7 días) son una capa más, no la única.

Con `P="docker compose -f docker-compose.prod.yml -f docker-compose.supabase.yml --env-file .env.prod"`:

**Probar la restauración** (cada mes): en un Postgres local de usar y tirar, sin tocar Supabase.
```bash
$P --profile db-local up -d db
$P exec backup sh /scripts/restore.sh /backups/db-AAAAMMDD-HHMMSS.dump restauracion_prueba
$P exec backup psql -d restauracion_prueba -c "select count(*) from catalog_product;"
$P exec backup dropdb restauracion_prueba && $P --profile db-local stop db
```

**Restaurar de verdad en Supabase (desastre):** reemplaza las tablas de la tienda en una sola transacción y vuelve a cerrar la API.
```bash
$P stop backend worker beat frontend
$P exec backup sh -c 'sh /scripts/restore.sh /backups/db-AAAAMMDD-HHMMSS.dump "$DATABASE_URL"'
$P exec backup sh -c 'psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f /scripts/supabase-rls.sql'
$P up -d && $P exec backend python manage.py audit_stock
```
Los archivos se vuelven a subir con `migrar_medios` desde las carpetas extraídas de los `.tar.gz` (`--origen`).

**Probado localmente (27 nov 2026)** con una `DATABASE_URL` hacia el Postgres del compose: respaldo con `pg_dump` por URL, restauración en una base nueva y, por URL, encima de una base que simula Supabase, con los mismos conteos (20 productos, 17 fotos, 10 movimientos de inventario, 50 migraciones). Con un Postgres con TLS la conexión salió cifrada (TLSv1.3).

## Reglas
- Prueba la restauración al menos una vez al mes y antes de cada actualización grande.
- Los respaldos contienen datos personales: protégelos igual que la base (Ley 29733).
