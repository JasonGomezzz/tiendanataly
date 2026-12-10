# Supabase: base de datos y archivos (opcional, para más adelante)

> **Estado al 8 dic 2026: no se usa al lanzar.** El 27 nov se había decidido llevar la base y los archivos a Supabase; el 8 dic se cambió: la tienda sale con PostgreSQL dentro del servidor y las fotos en su disco, con respaldo diario cifrado fuera del servidor ([respaldos.md](respaldos.md)). Motivo: el plan gratuito no sirve para una tienda y el Pro costaría más que el propio servidor. Esta guía y el código quedan listos para mudarse cuando la tienda crezca.

Si algún día se muda: PostgreSQL y los archivos (fotos y comprobantes) van en **Supabase**. Django sigue siendo el dueño de los datos: no se usa Supabase Auth ni `supabase-js` en el navegador, y la API pública de Supabase queda cerrada (RLS). En desarrollo todo sigue igual: el Postgres del compose y el disco local.

Todo es **opcional por variables**: sin `DATABASE_URL` ni `MEDIA_STORAGE=s3`, la tienda funciona exactamente como antes.

> Lo marcado **(a verificar)** sale de la documentación pública de Supabase revisada el 27 nov 2026, sin una cuenta real. Confírmalo en el panel antes de pagar o de cambiar producción.

## 1. Qué cambia y qué no

| Pieza | Sin Supabase (hoy) | Con Supabase |
|---|---|---|
| Base de datos | `db` del compose (`POSTGRES_*`) | `DATABASE_URL` con SSL obligatorio; `db` no arranca (`docker-compose.supabase.yml`) |
| Fotos de producto y reseñas | volumen `media`, Caddy las sirve en `/media` | bucket **público** `fotos`, URL directa de Supabase |
| Comprobantes de pago | volumen `private_media` (privado; Caddy no lo monta) | bucket **privado** `comprobantes` |
| Ver un comprobante en el panel | `/api/v1/admin/payments/<id>/comprobante/` entrega el archivo | la misma ruta redirige a una URL firmada que vence en 120 s |
| Respaldo diario | `pg_dump` local + tar de `media` y `private_media` | `pg_dump` por `DATABASE_URL` con SSL + tar de los buckets (`BACKUP_MEDIA_REMOTES`) |
| Servidor (Django, Celery, Redis, Next, Caddy) | VPS | **sigue siendo el VPS**: Supabase no lo reemplaza |

La ruta del comprobante solo responde a cuentas con el permiso «ver pagos» (Administradora y superusuario) y con 2FA verificado. Staff, clientas y visitantes reciben 403 y nunca obtienen la URL firmada.

## 2. Costos, límites y región (a verificar en [supabase.com/pricing](https://supabase.com/pricing))

- **Plan gratuito: no sirve para producción.** Los proyectos gratuitos se **pausan tras una semana sin actividad**, tienen 500 MB de base y no traen respaldos automáticos (la documentación recomienda exportar uno mismo). **(a verificar)**
- **Plan Pro: lo mínimo para la tienda.** Referencia publicada: US$ 25 al mes por organización, no se pausa, respaldos diarios con 7 días de retención y tope de gasto activado por defecto. Revisa en la página de precios cuánta base, almacenamiento de archivos y transferencia incluye, y el costo por exceso. **(a verificar)**
- **IPv4:** la conexión directa a la base es solo IPv6, salvo con el complemento IPv4 (de pago). El pooler compartido sí acepta IPv4 sin costo extra. Por eso aquí se usa el pooler en modo sesión (sección 3). **(a verificar el precio del complemento si algún día se usa)**
- **Los respaldos de Supabase no incluyen los archivos de Storage**, solo la base. Por eso el respaldo propio también copia los buckets (sección 7).
- **Región: São Paulo (`sa-east-1`)**, la más cercana a Lima. Se elige al crear el proyecto y no se cambia después.
- **El servidor de Django debe estar cerca de la base.** Cada página hace varias consultas, y cada consulta paga el viaje de ida y vuelta entre el VPS y Supabase. Con el VPS en EE. UU. o Europa y la base en São Paulo, esa demora se suma muchas veces por página. Elige el VPS en São Paulo (o lo más cerca que ofrezca el proveedor) y mide (sección 8).
- **Cuentas a nombre de la dueña**, como el dominio y el hosting. El desarrollador entra como miembro de la organización.

Costo mensual total con Supabase = VPS + Supabase Pro (+ dominio al año). Con el Postgres local, el costo es solo el VPS. La ventaja de Supabase: base administrada con respaldos, actualizaciones y almacenamiento de archivos fuera del servidor.

## 3. Conexión de Django (`DATABASE_URL`)

En el panel: **Connect** → copia la cadena del **Shared Pooler, modo sesión** (puerto **5432**):

```
postgresql://postgres.REF:CLAVE@aws-N-sa-east-1.pooler.supabase.com:5432/postgres?sslmode=require
```

- El host `aws-N-sa-east-1.pooler.supabase.com` se copia tal cual: el número `N` no se puede deducir de la región.
- `?sslmode=require` cifra la conexión. Si la URL no lo trae, Django lo agrega solo, y en producción **no arranca** con `disable`, `allow` ni `prefer`. Para además validar el certificado: descarga el certificado raíz en *Database Settings*, móntalo en el contenedor y usa `?sslmode=verify-full&sslrootcert=/ruta/al/certificado.crt`. Activa también *Enforce SSL* en *Database Settings*. **(a verificar el nombre exacto de la opción)**
- **Contraseña de la base:** usa solo letras y números (larga). Un `@`, `/` o `$` en la URL hay que escribirlo codificado (`%40`, `%2F`, `%24`), y el `$` además confunde a Docker Compose.

| Modo | Puerto | Cuándo | Qué hace la app |
|---|---|---|---|
| **Sesión** (`DATABASE_POOL_MODE=session`) | 5432 en el pooler | **Recomendado.** Funciona con IPv4 y admite todo lo que usa Django | conexiones persistentes 60 s con chequeo de salud |
| Directa | 5432 en `db.REF.supabase.co` | Solo si el VPS (y Docker) sale por IPv6, o con el complemento IPv4 | igual que sesión |
| Transacción (`DATABASE_POOL_MODE=transaction`) | 6543 en el pooler | Solo si faltan conexiones. No admite prepared statements ni estado por sesión | apaga los cursores del lado del servidor (`DISABLE_SERVER_SIDE_CURSORS`) |

Sobre los prepared statements: Django 5.2 con psycopg 3 ya los trae apagados (`prepare_threshold=None` y parámetros del lado del cliente). La configuración impide activar `server_side_binding`, que los volvería a usar. En modo transacción, además, cada consulta puede caer en otra conexión del servidor: no hay `SET` que dure (Django solo fija la zona horaria UTC si la base no la tiene ya; Supabase usa UTC por defecto **(a verificar)**). Por eso el modo sesión es el recomendado.

Conexiones que usa la tienda: 3 workers de gunicorn + 2 del worker de Celery + beat + el respaldo ≈ 7 a la vez. Revisa el tamaño del pool de tu plan en *Database Settings → Connection pooling*. **(a verificar)**

Variables (en `.env.prod`): `DATABASE_URL`, `DATABASE_POOL_MODE` (session), `DATABASE_CONN_MAX_AGE` (60).

## 4. Archivos en Supabase Storage (`MEDIA_STORAGE=s3`)

1. **Storage → New bucket** `fotos`, marcado como **público**.
2. **Storage → New bucket** `comprobantes`, **sin** marcar público (privado).
3. **Storage → Settings → S3 Connection:** activa la conexión S3, copia el endpoint (`https://REF.storage.supabase.co/storage/v1/s3`) y la región, y genera un par de llaves (*Access key*). Estas llaves dan **acceso total a todos los buckets y saltan RLS**: solo van en `.env.prod`, nunca en el frontend.
4. En `.env.prod`:
   ```
   MEDIA_STORAGE=s3
   MEDIA_S3_ENDPOINT_URL=https://REF.storage.supabase.co/storage/v1/s3
   MEDIA_S3_REGION=sa-east-1
   MEDIA_S3_ACCESS_KEY_ID=...
   MEDIA_S3_SECRET_ACCESS_KEY=...
   MEDIA_S3_PUBLIC_BUCKET=fotos
   MEDIA_PUBLIC_BASE_URL=https://REF.supabase.co/storage/v1/object/public/fotos
   MEDIA_S3_PRIVATE_BUCKET=comprobantes
   COMPROBANTES_URL_EXPIRA_SEGUNDOS=120
   ```
   `MEDIA_PUBLIC_BASE_URL` y `MEDIA_S3_ENDPOINT_URL` también los lee Next **al compilar** (`images.remotePatterns` e `img-src` de la CSP): después de ponerlos, reconstruye el frontend (`up -d --build`).

Detalles de la integración (`backend/config/storage.py`): estilo de ruta (`path`), firma `s3v4`, sin ACL por objeto (Supabase no las admite: la visibilidad la da el bucket), checksums solo cuando S3 los exige y `Cache-Control` largo para fotos y `private, no-store` para comprobantes. Supabase documenta que acepta URL firmadas por parámetros (SigV4) con la conexión S3 activa. **(a verificar con una cuenta real: subir una foto y un comprobante, y abrir el comprobante desde el panel)**

## 5. Cerrar la API pública (RLS)

Supabase publica una API REST (y GraphQL) para las tablas del esquema `public`. La tienda no la usa, así que se cierra con [`scripts/supabase-rls.sql`](../scripts/supabase-rls.sql):

1. RLS activo en **todas** las tablas de `public`, **sin políticas**: con la llave publishable (o la `anon` antigua) no se ve nada.
2. Sin permisos para `anon` y `authenticated` en tablas y secuencias, también para las que se creen después.
3. Un disparador de eventos (`rls_automatico_en_public`) que activa RLS en cada tabla nueva que creen las migraciones. En Supabase el usuario `postgres` puede crearlo (extensión `supautils`).

Django se conecta como `postgres`, dueño de las tablas, y RLS no lo afecta. **Nunca** uses `FORCE ROW LEVEL SECURITY` ni la llave secreta (`sb_secret_…` o `service_role`) en esta tienda.

**Cuándo correrlo** (es idempotente):
- al crear el proyecto (`migrar-a-supabase.sh` ya lo hace),
- **después de cada despliegue que traiga migraciones**: el disparador ya cubre las tablas nuevas, y correrlo de nuevo verifica y repara,
- después de restaurar un respaldo en Supabase.

```bash
$P exec backup sh -c 'psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f /scripts/supabase-rls.sql'
# Al final debe mostrar tablas_sin_rls = 0 y politicas_en_public = 0.
```

**Verificar desde afuera** con la llave **publishable** (*Settings → API Keys*; empieza con `sb_publishable_`; la `anon` antigua sirve igual mientras exista):

```bash
REF=tu-ref; LLAVE=sb_publishable_xxx
for t in catalog_product accounts_user accounts_customer orders_order payments_payment payments_bankaccount; do
  printf '%-22s ' "$t"
  curl -s -w '  [HTTP %{http_code}]\n' "https://$REF.supabase.co/rest/v1/$t?select=*&limit=1" -H "apikey: $LLAVE"
done
```

Resultado correcto, tabla por tabla: un error de permisos (`"code":"42501"`, HTTP 401 o 403) o, si alguien devolvió permisos a mano, `[]`. **Nunca** filas con datos. Si aparece algún dato: corre de nuevo el script y revisa quién dio permisos. Para cerrar también la puerta del todo, en *Settings → API* se puede quitar `public` de los esquemas expuestos o apagar la Data API. **(a verificar la ubicación exacta en el panel)**

Comprobante: la URL pública del bucket privado no debe abrir nada:
```bash
curl -s -o /dev/null -w '%{http_code}\n' "https://$REF.supabase.co/storage/v1/object/public/comprobantes/comprobantes/ARCHIVO.jpg"   # 400/404, nunca 200
```
Y una URL firmada copiada del panel deja de abrir después de 120 s.

## 6. Mudanza paso a paso (del Postgres del VPS a Supabase)

Hazlo en un horario sin ventas: la tienda queda detenida unos minutos.

```bash
P="docker compose -f docker-compose.prod.yml --env-file .env.prod"            # el de siempre
```

1. **Proyecto:** organización de la dueña, plan Pro, región **São Paulo (sa-east-1)**, contraseña de base larga solo con letras y números (guárdala en el gestor de contraseñas). Activa *Enforce SSL*.
2. **Buckets y llaves S3** (sección 4) y llave publishable para la verificación (sección 5).
3. **Respaldo previo:** `$P exec backup sh /scripts/backup.sh` (y confirma que llegó la copia externa).
4. **Detén la tienda:** `$P stop backend worker beat frontend`.
5. **Copia la base** (revisa que el destino esté vacío, restaura en una sola transacción, aplica RLS y compara filas):
   ```bash
   $P run --rm -e DESTINO_DATABASE_URL='postgresql://postgres.REF:CLAVE@aws-N-sa-east-1.pooler.supabase.com:5432/postgres?sslmode=require' \
     backup sh /scripts/migrar-a-supabase.sh
   ```
   Debe terminar en «Listo» con todas las tablas en `ok`. Si algo sale `DISTINTO`, **no sigas**: vuelve a arrancar con `$P up -d` y revisa.
6. **Variables:** en `.env.prod` pon `DATABASE_URL` (la misma cadena), `MEDIA_STORAGE=s3` y las `MEDIA_S3_*` (sección 4), y `BACKUP_MEDIA_REMOTES="supabase:fotos supabase:comprobantes"` con el remoto `supabase` en `.env.offsite` (ver `.env.offsite.example`).
7. **Cambia al compose con Supabase:**
   ```bash
   P="docker compose -f docker-compose.prod.yml -f docker-compose.supabase.yml --env-file .env.prod"
   ```
8. **Copia los archivos** a los buckets. Primero simula, luego copia:
   ```bash
   $P run --rm backend python manage.py migrar_medios --origen /app/media --origen /app/private_media --dry-run
   $P run --rm backend python manage.py migrar_medios --origen /app/media --origen /app/private_media --borrar-comprobantes-publicos
   ```
   Copia cada archivo que figura en la base y salta los que ya están. «NO ENCONTRADO» significa que la base apunta a un archivo que no existe en el disco: anótalo y revísalo. Las copias locales quedan en los volúmenes como respaldo extra; bórralas solo después de una semana sin problemas y con la copia externa al día.
9. **Arranca:** `$P up -d --build` (reconstruye el frontend con los dominios de Storage) y apaga el Postgres local: `$P --profile db-local stop db`.
10. **Verifica:** `$P ps` (todo *healthy*), la tienda muestra las fotos (vienen de `REF.supabase.co`), en `/admin/pedidos` se abre un comprobante, un pedido de prueba con comprobante llega al bucket `comprobantes`, el `curl` de la sección 5 no devuelve datos y `$P exec backup sh /scripts/backup.sh` dice «Respaldo listo».

**Volver atrás** (si algo falla el mismo día): quita `DATABASE_URL` y `MEDIA_STORAGE=s3` de `.env.prod` y vuelve al comando de siempre (`P` sin `docker-compose.supabase.yml`), con `$P up -d --build`. La base local quedó como estaba en el paso 4: los pedidos hechos después en Supabase habría que pasarlos a mano, así que decide rápido.

**Actualizaciones posteriores:** `git pull && $P up -d --build` y luego el script de RLS (sección 5).

## 7. Respaldos con Supabase

Ver [respaldos.md](respaldos.md#con-la-base-en-supabase). En corto: el mismo servicio `backup` hace `pg_dump` de `DATABASE_URL` con SSL (solo el esquema `public`, sin dueños ni permisos propios de Supabase), copia los buckets con rclone y lo sube todo cifrado al almacenamiento externo. Los respaldos de Supabase (Pro: diarios, 7 días) son una capa más, no la única. La imagen del respaldo trae `pg_dump` 17: si el proyecto de Supabase usa una versión mayor de Postgres, hay que subir la imagen (`postgres:18-alpine` o la que toque). **(a verificar la versión en *Settings → Infrastructure*)**

## 8. Medir la latencia entre el VPS y la base

```bash
$P exec backend python manage.py shell -c "
import time; from django.db import connection
c = connection.cursor(); c.execute('select 1')
t = time.perf_counter()
for _ in range(20): c.execute('select 1')
print(f'{(time.perf_counter() - t) / 20 * 1000:.1f} ms por consulta')"
```

Con el VPS en la misma región debería quedar en pocos milisegundos; si pasa de unas decenas, la tienda se sentirá lenta: considera mover el VPS más cerca.

## 9. Cómo se probó (local, sin cuenta de Supabase)

- **Tests automáticos:** settings con y sin `DATABASE_URL` (incluido arrancar `config.settings.prod` en un proceso aparte, y que rechace una base externa sin SSL), modo transacción sin prepared statements, almacenamiento local frente a S3 con buckets simulados por `moto` (sin red), URL firmada solo para la Administradora y el superusuario, 403 para Staff, clientas y visitantes, y `migrar_medios`.
- **Supabase simulado** en el Postgres del compose (roles `anon` y `authenticated` con los permisos por defecto de Supabase): `migrar-a-supabase.sh` copió las 45 tablas con los mismos conteos y aplicó RLS. Luego: `anon` recibe *permission denied*; si se le devuelve `SELECT`, ve 0 filas; una tabla nueva queda con RLS sola y sin permisos para la API; Django (dueño) lee todo, también en modo transacción.
- **SSL:** con un Postgres con TLS, Django en modo producción y `backup.sh` se conectaron cifrados (TLSv1.3) sin poner `sslmode` en la URL; contra un Postgres sin TLS, `backup.sh` se niega («SSL was required»).
- **Respaldo y restauración** por `DATABASE_URL`: el volcado se restauró en una base nueva y, por URL, encima de la base simulada, con los mismos conteos (20 productos, 17 fotos, 10 movimientos, 50 migraciones).
- **Caddy:** `/media/comprobantes/…` responde 404 también con `..`, `//`, `./` y rutas codificadas; las fotos siguen en 200.
