# Despliegue en un VPS con Docker

Arquitectura de producción (`docker-compose.prod.yml`):

```
Internet ─► Caddy (80/443, HTTPS automático)
              ├─ /media/*, /static/*  → archivos desde disco (/media/comprobantes/* siempre 404)
              ├─ /api/*, /health/, /<ADMIN_URL_PATH>  → backend (gunicorn)
              └─ todo lo demás         → frontend (Next.js standalone)
backend ─► PostgreSQL 17, Redis (cache, rate limit, Celery) · worker y beat (expiración de reservas, n8n, limpieza diaria de datos)
backup  ─► pg_dump + fotos y comprobantes cada 24 h, retención configurable
```

**Decisión del 8 dic 2026: sin Supabase.** PostgreSQL corre dentro del servidor y las fotos y comprobantes en su disco, con respaldo diario cifrado fuera del servidor, en Cloudflare R2 ([respaldos.md](respaldos.md)). Supabase Pro costaría más que el propio servidor, así que se descartó. Si un día la tienda crece, el código acepta una base PostgreSQL gestionada (`DATABASE_URL`) y un almacenamiento S3 compatible para los archivos (`MEDIA_STORAGE=s3`, por ejemplo R2).

**Servidor elegido:** AWS Lightsail São Paulo de 2 GB ([sección 8](#8-lightsail-são-paulo-2-gb-paso-a-paso)), con el dominio `natalyimport.com` y su DNS en Cloudflare ([Cloudflare delante](#cloudflare-delante-dns-gratis-y-proxy-opcional)). Comparación de alternativas en [hosting-opciones.md](hosting-opciones.md).

Probado localmente con este mismo compose: HTTPS, CSP, HSTS, enrutamiento, optimizador de imágenes, respaldo y restauración,
bloqueo por IP real detrás del proxy y prueba de carga (ver `docs/checklist-salida.md`).

**Dos formas de desplegar**, con este mismo `docker-compose.prod.yml`: con las imágenes que la CI publica en GHCR y
`scripts/deploy.sh` (recomendado: el servidor no compila y vuelve solo a la versión anterior si algo falla; ver
[sección 7](#7-imágenes-de-ghcr-y-scriptsdeploysh) y, en AWS, [Lightsail São Paulo](#8-lightsail-são-paulo-2-gb-paso-a-paso)),
o compilando en el servidor como en las secciones 2 y 3.

## 1. Servidor

- VPS Linux (Ubuntu 24.04 LTS), mínimo 2 vCPU / 2 GB RAM / 40 GB de disco.
- Acceso solo con **llave SSH** (desactiva contraseña y login de root).
- Firewall: permitir solo 22 (idealmente limitado a tu IP), 80 y 443.
  ```bash
  sudo ufw default deny incoming && sudo ufw allow OpenSSH && sudo ufw allow 80,443/tcp && sudo ufw enable
  ```
- Instala Docker Engine y el plugin Compose (guía oficial de Docker para Ubuntu). Activa actualizaciones automáticas de seguridad (`unattended-upgrades`).
- DNS: registro `A` del dominio (y `www` si quieres) apuntando a la IP del VPS **antes** del primer arranque, para que Caddy obtenga el certificado. Con Cloudflare, ese primer arranque va con la **nube gris** (ver [Cloudflare delante](#cloudflare-delante-dns-gratis-y-proxy-opcional)).

## 2. Primer despliegue

```bash
git clone https://github.com/JasonGomezzz/tiendanataly.git && cd tiendanataly
cp .env.prod.example .env.prod      # completa TODOS los valores marcados GENERA/tu-dominio
IMAGE_TAG=local docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --build   # o scripts/deploy.sh (sección 7)
docker compose -f docker-compose.prod.yml --env-file .env.prod ps     # todo "Up (healthy)"
```

El backend migra la base y crea los grupos de roles solo al arrancar. Después:

```bash
P="docker compose -f docker-compose.prod.yml --env-file .env.prod"
$P exec backend python manage.py createsuperuser            # SOLO el desarrollador
$P exec backend python manage.py seed_inventory             # opcional: carga el inventario inicial
```

### Usuarias del panel y 2FA

1. Entra al admin de Django (`https://TU-DOMINIO/<ADMIN_URL_PATH>`) con el superusuario → *Usuarios* → crea a la administradora: `is_staff` activo, **sin** superusuario, grupo `Administradora`. Usa su correo como nombre de usuario. Para el personal, grupo `Staff`.
2. Activa su 2FA (obligatorio) y entrégale el QR y los códigos de respaldo:
   ```bash
   $P exec backend python manage.py enroll_2fa correo@ejemplo.com
   ```
   Si pierde el celular: `enroll_2fa correo@ejemplo.com --reset`.
3. Ella entra al panel en `https://TU-DOMINIO/admin` con correo, contraseña y el código de su app.
4. El admin de Django pide el ingreso en dos pasos: correo y contraseña → *Continuar*; después, el código de 6 dígitos de la app → *Iniciar sesión*. Si la contraseña está mal, no aparece el campo del código.

### Datos del negocio (Yape, Plin y cuentas bancarias)
Tres formas, a elección: (1) en `/admin` → Ajustes, (2) en el admin de Django → *Cuentas bancarias*, o (3) copiando `seed/negocio.local.yaml` (parte de `seed/negocio.example.yaml`) al servidor y corriendo `$P exec backend python manage.py load_business_data`. Ese archivo está en `.gitignore`: los números de cuenta nunca se suben a GitHub.

### Datos de la tienda
En `/admin` → Ajustes: WhatsApp, Yape/Plin, tipo de cambio, margen y comisión, minutos de reserva. En el admin de Django → *Zonas de envío*: costos reales.

### Dominio único, HSTS y staging (Caddy)

- **Un solo dominio:** con `SITE_WWW_ADDRESS=www.tu-dominio.pe` (y su DNS apuntando al mismo VPS) Caddy saca el certificado de `www` y responde **301** a `https://tu-dominio.pe` conservando la ruta y los parámetros. `http://` siempre pasa a `https://`.
- **HSTS:** Caddy pone `Strict-Transport-Security: max-age=31536000; includeSubDomains` en **todas** las respuestas por HTTPS (tienda, API, fotos), reemplazando el que mandan Next o Django para que haya uno solo. No lo pone en `localhost` ni por HTTP, así que las pruebas locales con `SITE_ADDRESS=localhost` o `:80` no dejan al navegador forzando HTTPS. Sin `preload` a propósito (salir de esa lista toma meses).
- **Staging:** un servidor aparte con este mismo compose y su propio `.env.prod` (el ensayo del 8 dic 2026 corrió en un Lightsail 2 GB sin dominio, con `SITE_ADDRESS=IP-CON-GUIONES.sslip.io`):
  ```bash
  SITE_ENV=staging
  SITE_ADDRESS=staging.tu-dominio.pe
  NEXT_PUBLIC_SITE_URL=https://staging.tu-dominio.pe
  STAGING_AUTH_USER=nataly
  STAGING_AUTH_HASH='$2a$14$...'     # comillas SIMPLES: el hash tiene "$"
  ```
  El hash se genera sin instalar nada (la clave no queda en el historial si la escribes cuando la pide):
  ```bash
  docker run --rm -it caddy:2 caddy hash-password
  ```
  En staging Caddy pide usuario y contraseña en todo el sitio, agrega `X-Robots-Tag: noindex, nofollow` a todas las respuestas (también al 401) y `/robots.txt` responde `Disallow: /`. Si falta el usuario o el hash, Caddy no arranca o responde 401 a todo: staging nunca queda abierto. En producción (`SITE_ENV=production`, el valor por defecto) nada de esto se aplica.
- Comprobar la sintaxis del Caddyfile antes de subirlo:
  ```bash
  docker run --rm -v "$PWD/infra:/etc/caddy" -e SITE_ADDRESS=tu-dominio.pe -e SITE_WWW_ADDRESS=www.tu-dominio.pe caddy:2 caddy validate --config /etc/caddy/Caddyfile
  ```
  Prueba completa (sintaxis en production y staging, IP real con y sin Cloudflare, cabeceras internas borradas), la misma que corre la CI en el job `caddy`:
  ```bash
  sh scripts/probar-caddy.sh
  ```

### Cloudflare delante: DNS gratis y proxy opcional

El DNS del dominio vive en Cloudflare (plan gratuito). Hay dos modos por registro, y Caddy necesita saber cuál usas (`PROXY_DELANTE` en `.env.prod`):

| Modo en Cloudflare | Qué hace | `PROXY_DELANTE` |
|---|---|---|
| **Nube gris** (*DNS only*) | Solo resuelve el nombre: las visitantes llegan directo al servidor | `ninguno` (por defecto) |
| **Nube naranja** (*Proxied*) | Cloudflare se pone en medio: oculta la IP del servidor, frena bots y guarda en caché las fotos | `cloudflare` |

Con la nube naranja **todas** las conexiones llegan desde IPs de Cloudflare. Sin `PROXY_DELANTE=cloudflare`, los límites por IP, el bloqueo por intentos fallidos (axes) y la auditoría verían a todas las clientas como unas pocas IPs y podrían bloquearlas juntas. Con `cloudflare`, Caddy toma la IP real de `CF-Connecting-IP`, pero **solo** si la conexión viene de un rango oficial de Cloudflare (lista en `infra/Caddyfile`, de <https://www.cloudflare.com/ips/>): quien entre directo a la IP del servidor no puede inventarse otra IP con esa cabecera.

Orden recomendado:

1. Crea los registros `A` (dominio y `www`) con la **nube gris** y haz el primer despliegue: Caddy saca el certificado de Let's Encrypt.
2. Si quieres el proxy: en Cloudflare → *SSL/TLS* → modo **Full (strict)** (nunca *Flexible*: dejaría el tramo Cloudflare → servidor sin cifrar y Caddy respondería con redirecciones en bucle). Pon `PROXY_DELANTE=cloudflare` en `.env.prod`, aplica con `$P up -d caddy` y recién entonces cambia los registros a la **nube naranja**.
3. Comprueba que la IP real llega: desde tu celular con datos móviles (sin wifi) entra al panel e inicia sesión; en el admin de Django → *Auditoría*, ese ingreso debe mostrar la IP de tu celular (la que da `curl -4 ifconfig.me` desde ese mismo celular o una web de «cuál es mi IP»), no una de Cloudflare.
4. Para volver atrás: primero la nube gris, después `PROXY_DELANTE=ninguno` y `$P up -d caddy`.

**Recomendación para esta tienda:** lanzar con la nube gris, que ya da HTTPS de punta a punta (Caddy saca y renueva el certificado solo). La naranja es una mejora opcional para cuando la tienda lleve una semana estable: oculta la IP del servidor y frena bots antes de que lleguen. A cambio, Cloudflare descifra el tráfico en su red para poder filtrarlo y lo vuelve a cifrar hacia el servidor. Qué protege la cuenta de Cloudflare y el dominio: [hosting-opciones.md](hosting-opciones.md), «Al comprarlo».

Cloudflare publica cambios de sus rangos en <https://www.cloudflare.com/ips/>: revísalos una vez al año y actualiza `infra/Caddyfile` si cambiaron (rangos revisados el 8 dic 2026).

### IP real de las visitantes en el SSR (`INTERNAL_API_SECRET`)

El navegador llega a Django por Caddy, que pone la IP real en `X-Forwarded-For`. Pero el servidor de Next (páginas, metadatos, sitemap) llama a Django **directo** por la red interna (`API_INTERNAL_URL=http://backend:8000`): sin más, Django ve a todas esas visitas con la IP del contenedor de Next, comparten un solo cupo `anon` (120/min) y con algo de tráfico la tienda respondería 429; el bloqueo por intentos y los demás límites por IP también las verían como una sola persona.

**Generarlo** (uno solo, que leen backend y tienda desde `.env.prod`):

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(48))"     # o: openssl rand -base64 48
```

Pégalo en `INTERNAL_API_SECRET` de `.env.prod` y aplica con `$P up -d` (recrea backend, worker, beat y tienda; no hace falta volver a compilar: Next lo lee al arrancar, no al compilar). Con menos de 32 caracteres, `manage.py check` y el arranque avisan (`core.W001`). Para rotarlo es lo mismo; el caché de datos de Next se vuelve a llenar solo (una consulta por página).

**Cómo funciona** (`frontend/src/lib/api.ts`, `backend/apps/core/ip.py` y `apps/core/throttling.py`):

- Next manda el secreto en `X-Internal-Api-Secret` y Django lo compara en tiempo constante. Solo si coincide cree la IP de `X-Visitor-Ip`; si no, sigue como siempre (`REMOTE_ADDR`, o la última IP de `X-Forwarded-For` con `BEHIND_PROXY`). Sin el secreto configurado todo queda como antes.
- **Peticiones por visitante** (sin caché): el seguimiento de un pedido y el listado de `/tienda`, `/tienda/mujer` o `/tienda/hombre` cuando la visitante pone búsqueda o filtros (`q`, categoría, marca, precio, disponibilidad, orden; `/buscar` manda a `/tienda?q=`). Llevan la IP de la visitante, que Next toma de la **última** IP de `X-Forwarded-For` (la pone Caddy). Cuentan en el cupo de esa visitante, el mismo que usa cuando su navegador llama a la API por Caddy: quien manda búsquedas al azar solo agota el suyo. Cada combinación de filtros casi no se repite, así que el caché no ayudaba.
- **Peticiones con caché de datos** (home, catálogo base sin filtros, categorías, marcas, fichas de producto, ajustes, sitemap) y las de la compilación o del ISR: solo el secreto, **sin IP**. Su respuesta se comparte entre todas las visitantes; Next incluye las cabeceras en la llave de su caché, así que agregar la IP crearía una entrada por IP, y leer la visita volvería dinámicas las páginas estáticas (y en `generateStaticParams` hace fallar el build). Django las cuenta aparte, por la IP del contenedor, con su propio cupo `THROTTLE_SSR` (1200/min por defecto): no se saltan los límites ni le quitan cupo a las visitantes.
- El secreto no lleva `NEXT_PUBLIC_`, así que nunca entra al JavaScript del navegador, y Next no lo agrega a lo que el navegador manda por el rewrite `/api/v1` (desarrollo). Caddy borra `X-Internal-Api-Secret` y `X-Visitor-Ip` si un cliente las manda desde afuera, hacia Django y hacia la tienda, y pone él mismo `X-Forwarded-For`. Next no debe recibir tráfico sin pasar por Caddy (en producción no publica puertos).
- **Fichas inventadas** (`/producto/<cualquier-cosa>`): responden 404 sin consultar a Django si el slug no tiene el formato de Django o no está en el listado publicado, que ya está en caché (`isPublishedProduct`). Así nadie agota `THROTTLE_SSR` con slugs al azar (Django no guarda en caché sus 404). Un producto recién publicado abre al momento: al guardarlo, Django pide la revalidación (`REVALIDATE_SECRET`, con el worker de Celery) y el listado se renueva; si esa llamada falla, abre a más tardar a los 2 minutos (el `revalidate` del listado). Si el listado no llega o viene incompleto (más de 200 productos publicados), se pregunta a Django como antes.

Comprobar del lado de Next (compila contra un Django simulado en los puertos 8120 y 3120, sin tocar la base):

```bash
cd frontend && node scripts/verificar-ip-ssr.mjs     # luego `npm run build` antes de usar .next para otra cosa
```

### Antispam de formularios (honeypot y Cloudflare Turnstile)

Checkout, registro, recuperar contraseña, subir comprobante y Libro de Reclamaciones tienen, además del límite de envíos por IP:

- **Honeypot (siempre activo):** un campo oculto (`sitio_web`) que las personas no ven. Si llega lleno, Django responde como si todo hubiera salido bien, pero no crea nada (ni pedido, ni cuenta, ni correo, ni pago, ni hoja) y deja una línea en el log con la ruta, sin datos del formulario.
- **Turnstile (opcional, gratis):** en el panel de Cloudflare → *Turnstile* → *Add widget*, con el dominio de la tienda (y el de staging) y modo *Managed*. Copia la llave pública a `NEXT_PUBLIC_TURNSTILE_SITE_KEY` y la secreta a `TURNSTILE_SECRET_KEY` en `.env.prod`, y vuelve a compilar (`up -d --build`): la pública se fija al compilar la tienda y la CSP solo permite `challenges.cloudflare.com` si existe. Van **las dos o ninguna**; sin llaves no se pide nada ni se carga ningún script de terceros.
- Django valida cada token con Cloudflare (`siteverify`) enviando solo la llave secreta y el token: **ni la IP ni datos del formulario**. Espera como máximo `TURNSTILE_TIMEOUT` segundos (5 por defecto).
- **Decisión: si Cloudflare no responde, falla abierto.** Ante una caída, un tiempo agotado o una llave secreta mal puesta, el formulario pasa y queda un aviso en el log (error si es la llave, visible en Sentry): una caída ajena no debe frenar las ventas, y el honeypot y los límites por IP siguen activos. Un token ausente, falso, vencido o ya usado siempre se rechaza con «No pudimos comprobar que eres una persona…».
- Para probar en local sin cuenta, Cloudflare publica llaves de prueba que funcionan en `localhost`: pública `1x00000000000000000000AA` con secreta `1x0000000000000000000000000000000AA` (siempre pasa) o `2x0000000000000000000000000000000AA` (siempre falla).

### Cuentas de clientas sin SMTP y «Continuar con Google» (opcional)

Sin SMTP la tienda no ofrece crear cuenta con contraseña (aviso `accounts.W001` al arrancar) y se compra sin cuenta, sin errores. Para que las clientas creen su cuenta o entren con Google, crea un cliente OAuth web en Google Cloud con el dominio (y el de staging) como orígenes autorizados y pon su ID en `GOOGLE_OAUTH_CLIENT_ID` y `NEXT_PUBLIC_GOOGLE_CLIENT_ID` (el secreto del cliente no se usa). Paso a paso y cómo comprobarlo en [acceso-con-google.md](acceso-con-google.md).

### Correo de la tienda: Resend para enviar y Cloudflare para recibir

La tienda manda tres tipos de correo: recuperar la contraseña, confirmar el correo al registrarse y el **aviso de pago a la dueña**. Con dos servicios gratis alcanza:

- **Enviar: Resend.** El plan gratis da 3.000 correos al mes y 100 al día; la tienda usa unos pocos al día. En Resend verifica el dominio (te da los registros DKIM y SPF; el SPF va en el subdominio `send`, así que no choca con el de la raíz) y crea una llave con permiso **solo de envío**. En `.env.prod`:
  ```
  EMAIL_HOST=smtp.resend.com
  EMAIL_PORT=587
  EMAIL_HOST_USER=resend
  EMAIL_HOST_PASSWORD=re_...            # la llave de solo envío
  EMAIL_USE_TLS=true
  DEFAULT_FROM_EMAIL=Naty’s <avisos@tu-dominio.com>
  ```
- **Recibir: Cloudflare Email Routing.** Reenvía `ventas@tu-dominio.com` al Gmail de la dueña, sin casilla que pagar. Cloudflare agrega sus registros MX y su SPF en la raíz del dominio.

**El aviso de pago:** en el panel, **Ajustes → Correo para avisos de pagos**. Cada vez que una clienta sube su Yape, Plin o transferencia llega un correo con el pedido, la fecha y hora de Lima, el monto, la clienta, los productos, el enlace al pedido en el panel y **la captura adjunta**. «Responder» le escribe a la clienta si dejó su correo. Si el envío falla, se reintenta 4 veces; si ese campo está vacío o no hay SMTP, no se envía nada y el pago queda igual en el panel.

El aviso lleva datos de las clientas: el buzón que lo recibe debe tener verificación en 2 pasos.

### Correo con el dominio propio (SPF, DKIM y DMARC)

La tienda manda correos (recuperar contraseña) por el SMTP de `EMAIL_HOST`. Para que lleguen a la bandeja de entrada y nadie pueda mandar correos falsos a nombre de la tienda, el dominio necesita tres registros DNS. Los valores exactos los da el proveedor SMTP que elijas (Brevo, Amazon SES, Google Workspace, Zoho, Mailgun u otro): los de abajo son **ejemplos genéricos** con `tu-dominio.pe` y `tu-proveedor.com`.

1. **Remitente con el mismo dominio.** En `.env.prod`: `DEFAULT_FROM_EMAIL=Naty’s <no-responder@tu-dominio.com>`. El dominio del `From` tiene que ser el que firma DKIM y cubre SPF; si mandas «desde» un `@gmail.com` por otro SMTP, DMARC falla y el correo termina en spam. Antes de mandar nada, verifica el dominio en el panel del proveedor.
2. **SPF**: qué servidores pueden enviar por el dominio.
   ```
   Tipo: TXT   Nombre: @   Valor: v=spf1 include:_spf.tu-proveedor.com ~all
   ```
   - **Un solo** registro `v=spf1` por dominio: si ya existe uno (por ejemplo, del correo de la dueña), agrega el `include:` del proveedor dentro del mismo registro.
   - Máximo 10 consultas DNS en total (cada `include:` cuenta).
   - Algunos proveedores (SES, Mailgun) usan un subdominio propio como remitente técnico (`Return-Path`), por ejemplo `envios.tu-dominio.pe`: en ese caso el SPF va en ese subdominio, tal como lo indique el proveedor.
3. **DKIM**: la firma de cada correo. El proveedor genera la llave y te da el registro:
   ```
   Tipo: TXT     Nombre: selector._domainkey   Valor: v=DKIM1; k=rsa; p=MIIBIjANBgkq...   (llave pública del proveedor)
   Tipo: CNAME   Nombre: selector._domainkey   Valor: selector.dkim.tu-proveedor.com        (otros proveedores usan CNAME)
   ```
   Copia exactamente el selector y el valor que muestre su panel, espera a que el DNS propague y **activa la firma** en el proveedor. Si te deja elegir, usa una llave de 2048 bits. En el DNS solo va la llave pública; la privada nunca sale del proveedor.
4. **DMARC**: qué hacer con los correos que no pasan SPF ni DKIM con el dominio del `From`, y a dónde mandar los reportes. Se sube por etapas:

   | Etapa | Registro TXT en `_dmarc` | Cuándo pasar a la siguiente |
   |---|---|---|
   | 1. Observar | `v=DMARC1; p=none; rua=mailto:dmarc@tu-dominio.pe` | al configurar el correo; no bloquea nada, solo junta reportes |
   | 2. Cuarentena | `v=DMARC1; p=quarantine; rua=mailto:dmarc@tu-dominio.pe` | cuando, tras 2 a 4 semanas de reportes, todo el correo legítimo pasa SPF o DKIM alineado con `tu-dominio.pe` |
   | 3. Rechazo | `v=DMARC1; p=reject; rua=mailto:dmarc@tu-dominio.pe` | después de otras 2 a 4 semanas en cuarentena sin correos legítimos afectados |

   - `rua` recibe un reporte diario en XML con las IP que mandaron correo por el dominio y si pasaron o no; no trae el contenido de los correos. Usa un buzón propio que alguien revise. Si el buzón es de **otro** dominio, ese dominio tiene que autorizarlo con un TXT `tu-dominio.pe._report._dmarc` y valor `v=DMARC1`.
   - No pongas `ruf=` (reportes forenses): pueden incluir partes de los correos, con datos de las clientas.
   - `p=none` no protege; solo sirve para mirar. La meta es `p=reject`.
5. **Cómo verificarlo:**
   - DNS publicado:
     ```bash
     dig +short TXT tu-dominio.pe                       # debe salir un solo "v=spf1 ..."
     dig +short TXT selector._domainkey.tu-dominio.pe    # o CNAME, según el proveedor
     dig +short TXT _dmarc.tu-dominio.pe
     ```
   - Correo real desde la tienda, a una cuenta de prueba (sin datos de clientas):
     ```bash
     $P exec backend python manage.py sendtestemail tu-correo-de-prueba@gmail.com   # sale con DEFAULT_FROM_EMAIL
     ```
     En Gmail abre el correo → *Mostrar original*: debe decir `SPF: PASS`, `DKIM: 'PASS' con el dominio tu-dominio.pe` y `DMARC: 'PASS'`. En cualquier otro cliente, busca la cabecera `Authentication-Results`: `spf=pass`, `dkim=pass header.d=tu-dominio.pe` y `dmarc=pass header.from=tu-dominio.pe`.
   - También sirve un verificador de entregabilidad (te da una dirección temporal y puntúa el correo) o el comprobador de DNS del propio proveedor. Mándales solo correos de prueba.

## 3. Actualizar

```bash
git pull && IMAGE_TAG=local $P build backend frontend      # compila mientras la tienda sigue atendiendo
IMAGE_TAG=local scripts/reiniciar-sin-corte.sh backend frontend   # cambia backend y tienda sin dejar la web caída
IMAGE_TAG=local $P up -d                                   # worker, beat y el resto (backend y tienda ya están al día)
```
`up -d --build` también actualiza, pero apaga el backend antes de prender el nuevo: durante los 30-40 s que tarda en
arrancar, las páginas y las fotos que Next aún no había convertido fallan (salen cuadros grises). `reiniciar-sin-corte.sh`
prende el contenedor nuevo al lado del actual, espera su healthcheck y recién ahí apaga el viejo; probado en el
ensayo el 13 dic 2026 con 206 consultas durante el cambio y 0 fallas. Además, Caddy reintenta hasta 30 s
(`lb_try_duration`) si una visita cae justo en el cambio (`scripts/probar-caddy.sh` lo comprueba).
Las migraciones corren al arrancar el contenedor nuevo, mientras el viejo atiende: si una cambia o borra columnas que
la versión vieja usa, haz la actualización en dos pasos (primero agregar, luego quitar) o en un horario sin ventas.

Antes de actualizar, haz un respaldo manual (`$P exec backup sh /scripts/backup.sh`). Si algo sale mal: `git checkout <commit anterior>` y `up -d --build`; si hubo migraciones destructivas, restaura el respaldo (ver `docs/respaldos.md`).
Con las imágenes de GHCR, `scripts/deploy.sh` hace el respaldo, las migraciones, el chequeo y la vuelta atrás (sección 7).

## 4. Fotos y comprobantes

- **Por defecto (`MEDIA_STORAGE=local`)**: las fotos viven en el volumen `media` y Caddy las sirve en `/media`. Los **comprobantes de pago** viven aparte, en el volumen `private_media`, que Caddy no monta: el panel los ve solo por `/api/v1/admin/payments/<id>/comprobante/`, que exige el permiso de ver pagos y 2FA. Ambos volúmenes entran en el respaldo diario.
- **Con un almacenamiento S3 compatible (`MEDIA_STORAGE=s3`, no se usa hoy)**: fotos en un bucket público y comprobantes en uno privado, vistos con una URL firmada que vence en 120 s. Variables `MEDIA_S3_*` en `.env.example`.
- **Al actualizar desde una versión anterior** (los comprobantes estaban en `media`): después del `up -d --build`, pásalos a la carpeta privada y borra las copias públicas:
  ```bash
  $P exec backend python manage.py migrar_medios --origen /app/media --borrar-comprobantes-publicos --dry-run   # revisa
  $P exec backend python manage.py migrar_medios --origen /app/media --borrar-comprobantes-publicos
  ```
  Mientras tanto Caddy ya responde 404 en `/media/comprobantes/`.

## 5. Monitoreo mínimo

- `docker compose ... ps` y `logs -f backend` ante cualquier reclamo.
- Un chequeo externo gratuito (UptimeRobot o similar) a `https://TU-DOMINIO/health/`.
- Revisa `/admin` → pedidos "Pendiente de pago" con comprobante: es la tarea diaria de la administradora.
- Dependabot (`.github/dependabot.yml`) avisa de actualizaciones y vulnerabilidades, y la CI (`.github/workflows/ci.yml`) corre en cada cambio.
- **Sentry (opcional, plan gratuito):** crea un proyecto de Django, copia su DSN a `SENTRY_DSN` en `.env.prod` y reinicia el backend. Reporta errores del sitio y de las tareas de Celery **sin** datos personales (sin IP, cookies ni cuerpos de peticiones). El frontend aún no reporta a Sentry: ante un fallo en la tienda mira `logs frontend`.
- **Aviso de respaldos:** `BACKUP_PING_URL` (ver `docs/respaldos.md`).
- **No hay soporte técnico 24/7.** El soporte gratis de AWS (*Basic*) atiende solo temas de cuenta y facturación, no problemas del servidor; los planes con soporte técnico empiezan en unos US$ 29 al mes, más que el propio servidor, y no se contratan. Si la tienda se cae un domingo, responde el desarrollador: para eso están el chequeo de `/health/`, Sentry, el aviso de respaldos y las instantáneas automáticas (sección 8, paso 9). La dueña debe saberlo desde el inicio.
- **Limpieza diaria de datos (Ley 29733):** el beat corre `limpiar_datos_vencidos` a las 4:00 (hora de Lima) y el log del `worker` deja una línea «Limpieza de datos vencidos: …» con lo que borró o anonimizó. Para ver qué haría sin tocar nada: `$P exec backend python manage.py limpiar_datos_vencidos --dry-run`. Plazos en `RETENCION_*` (ver `.env.prod.example`); un plazo en 0 o negativo frena el arranque del backend.

## 6. Lista de producción (resumen)

| Punto | Estado |
|---|---|
| Respaldo diario de PostgreSQL y fotos | Hecho; verifica cada volcado y se restaura (ver `docs/respaldos.md`) |
| Copia **fuera** del servidor, cifrada | Hecho en el código; falta crear la cuenta del almacenamiento y llenar `.env.offsite` |
| Aviso si un respaldo falla o no llega | Hecho en el código; falta crear el monitor y poner `BACKUP_PING_URL` |
| `db` y `redis` sin puertos publicados | Hecho: solo los ve la red interna de Docker; el firewall deja pasar solo 22, 80 y 443 |
| Secretos en variables de entorno | Hecho: `.env.prod` y `.env.offsite` fuera de git; en el servidor `chmod 600 .env.prod .env.offsite` |
| `restart: unless-stopped` y healthchecks | Hecho en todos los servicios; healthcheck en base, Redis, backend y tienda |
| gunicorn en vez de `runserver` | Hecho (3 workers) |
| Imágenes sin root ni dependencias de test | Hecho: backend como `app` (UID 10001) solo con `requirements.txt` fijado con hashes; tienda como `node`; `no-new-privileges` y sin capacidades |
| Una sola instancia de `beat` | Hecho; no escalar `beat` (el worker sí se puede escalar) |
| Avisos de errores (Sentry) | Hecho en el backend, apagado hasta poner `SENTRY_DSN`; falta el frontend |
| IP real de las visitantes en el SSR | Hecho en el código; falta generar `INTERNAL_API_SECRET` en `.env.prod` (sección 2) |
| Comprobantes de pago privados | Hecho: carpeta `private_media` (o bucket privado) y vista protegida del panel; Caddy da 404 en `/media/comprobantes/` |
| Base y archivos fuera del servidor | No se usa: Supabase se descartó el 8 dic 2026. El código acepta `DATABASE_URL` y `MEDIA_STORAGE=s3` si la tienda crece |
| IP real detrás de Cloudflare | Hecho: `PROXY_DELANTE=cloudflare` con la nube naranja (sección 2, «Cloudflare delante») |
| Correo del dominio con SPF, DKIM y DMARC | Documentado (sección 2); falta el dominio y el proveedor SMTP |
| «Continuar con Google» | Hecho en el código, apagado hasta poner el ID de cliente (ver `docs/acceso-con-google.md`) |
| Dominio y cuenta de Cloudflare protegidos | Documentado ([hosting-opciones.md](hosting-opciones.md), «Al comprarlo»: 2FA, WHOIS oculto, bloqueo y renovación automática); falta comprar `natalyimport.com` |
| Instantáneas automáticas del servidor | Documentado (sección 8, paso 9); falta activarlas en el servidor de producción |
| Soporte técnico | Sin soporte 24/7 de AWS: responde el desarrollador (sección 5) |

## 7. Imágenes de GHCR y `scripts/deploy.sh`

### Qué publica la CI

- `.github/workflows/imagenes.yml` construye en cada push a `main` (y a mano: Actions → *Imágenes de producción* → *Run workflow*) `ghcr.io/jasongomezzz/tiendanataly-backend` y `ghcr.io/jasongomezzz/tiendanataly-frontend` para `linux/amd64`, revisa que no corran como root ni traigan `.env`, tests o pytest, y las publica con dos tags: el **SHA completo del commit** (el que se despliega) y `latest`. En los PR solo las construye.
- Usa el `GITHUB_TOKEN` del workflow (`contents: read`, `packages: write`): no hay secretos que crear.
- Backend: target `prod` de `backend/Dockerfile` (solo `requirements.txt`, código de solo lectura, usuario `app` con UID 10001). Tienda: `frontend/Dockerfile.prod` (salida standalone, usuario `node`). worker y beat usan la imagen del backend.

### Variables del repositorio (se fijan al compilar la tienda)

GitHub → el repositorio → *Settings* → *Secrets and variables* → *Actions* → pestaña **Variables** → *New repository variable*. Van en el JavaScript que recibe el navegador: **nunca** pongas un secreto ahí. Si falta una, la imagen se compila igual con el valor vacío.

| Variable | Ejemplo | Si queda vacía |
|---|---|---|
| `NEXT_PUBLIC_SITE_URL` | `https://tu-dominio.pe` | enlaces canónicos, sitemap y Open Graph con `http://localhost:3000`: **obligatoria** para producción |
| `NEXT_PUBLIC_STORE_NAME` | `Naty’s` | `Naty’s` |
| `NEXT_PUBLIC_TURNSTILE_SITE_KEY` | llave pública de Turnstile | sin antispam de Cloudflare |
| `NEXT_PUBLIC_GA_ID` | `G-XXXXXXXXXX` | sin Google Analytics |
| `NEXT_PUBLIC_CARD_PAYMENTS` | `false` | `false` (Culqi en pausa) |
| `MEDIA_PUBLIC_BASE_URL` | `https://fotos.tu-dominio.pe` | solo hace falta con `MEDIA_STORAGE=s3` |
| `MEDIA_S3_ENDPOINT_URL` | `https://ID-DE-CUENTA.r2.cloudflarestorage.com` | solo hace falta con `MEDIA_STORAGE=s3` |
| `NEXT_PUBLIC_GOOGLE_CLIENT_ID` | `123…apps.googleusercontent.com` | sin «Continuar con Google» (ver `docs/acceso-con-google.md`) |

Deben coincidir con `.env.prod` (Django lee de ahí las suyas). Si cambias una: *Run workflow* sobre `main` y vuelve a desplegar ese SHA (el tag se reescribe con la imagen nueva).

### Desplegar y volver atrás

En el servidor, cuando el commit de `main` tenga el check verde de *Imágenes de producción*:

```bash
cd ~/tiendanataly && git pull --ff-only          # compose, Caddyfile, scripts y seed al día
./scripts/deploy.sh "$(git rev-parse HEAD)"     # el SHA del commit cuya imagen se despliega
```

1. Descarga las dos imágenes (si el tag no existe todavía, se detiene sin tocar nada).
2. Respaldo completo con `scripts/backup.sh` (base, fotos y comprobantes; también la copia externa si está configurada).
3. Migra con la imagen nueva en un contenedor aparte: si una migración falla, la versión actual sigue atendiendo.
4. Cambia backend y tienda sin corte con `scripts/reiniciar-sin-corte.sh` (sección 3) y después `up -d --wait` para el resto; espera a que todo quede *healthy* (`ESPERA_MAXIMA`, 300 s). Si falla, o si falla `URL_SALUD=https://tu-dominio.pe/health/` cuando la pasas, vuelve solo al tag anterior.
5. Solo si todo salió bien guarda `IMAGE_TAG=<sha>` en `.env.prod`, así `$P ps`, `$P exec`, `$P up -d` usan la misma versión.

- **Volver a mano** a una versión anterior: `./scripts/deploy.sh <sha-anterior>` (los tags SHA no se borran de GHCR).
- La vuelta atrás cambia el código, no la base: si la versión nueva aplicó migraciones que la anterior no entiende, restaura el respaldo del paso 2 (`docs/respaldos.md`).
- **Compilar en el servidor** sigue funcionando (secciones 2 y 3) con `IMAGE_TAG=local ... up -d --build`, o compilando y luego `DESCARGAR=no ./scripts/deploy.sh local`. Compilar la tienda pide más de 1 GB de RAM: en un servidor de 2 GB, con swap.
- **Permisos:** el backend corre como `app` (UID 10001) y solo escribe en `media`, `private_media` y `static`. `deploy.sh` les cambia el dueño si vienen de una versión anterior que corría como root (o de restaurar un respaldo viejo). A mano: `$P run --rm --no-deps --user root --cap-add CHOWN --cap-add DAC_OVERRIDE --cap-add FOWNER --entrypoint chown backend -R app:app /app/media /app/private_media /app/staticfiles`.
- **Disco:** cada versión deja su imagen. Una vez al mes: `docker image prune -a --filter until=720h` (borra las que ningún contenedor usa y tienen más de 30 días).

### Desplegar solo, sin entrar por SSH

El workflow `.github/workflows/desplegar.yml` corre estos mismos pasos por su cuenta en cuanto `main` tiene
el check verde de *Imágenes de producción* (o a mano, desde Actions → «Desplegar en producción» → Run
workflow, para desplegar cualquier SHA o volver atrás sin entrar por SSH).

Para que ese workflow pueda tocar el servidor, el propio `nataly-prod` tiene instalado un **runner de
GitHub Actions** (`~/actions-runner`, corriendo como servicio systemd
`actions.runner.JasonGomezzz-tiendanataly.nataly-prod.service`, usuario `ubuntu`). El workflow usa
`runs-on: [self-hosted, nataly-prod]`, así que ese job se ejecuta directamente en el servidor: el runner
es el que llama hacia GitHub a buscar trabajo (igual que un `git pull`), nunca al revés. Por eso no hace
falta ningún secreto (`LIGHTSAIL_HOST`, `LIGHTSAIL_SSH_KEY`, etc.) ni abrir el firewall a las IPs de
GitHub — la única IP que el firewall de Lightsail debe permitir para el puerto 22 sigue siendo la de quien
entra a mano por SSH (ver paso 8).

Si el runner se cae o hay que reinstalarlo (servidor nuevo, por ejemplo):

```bash
# en el servidor, como ubuntu
mkdir -p ~/actions-runner && cd ~/actions-runner
curl -fsSL -o runner.tar.gz https://github.com/actions/runner/releases/download/v2.339.1/actions-runner-linux-x64-2.339.1.tar.gz
tar xzf runner.tar.gz && rm runner.tar.gz
./config.sh --url https://github.com/JasonGomezzz/tiendanataly --token <TOKEN> \
  --name nataly-prod --labels nataly-prod --work _work --unattended --replace
sudo ./svc.sh install ubuntu
sudo ./svc.sh start
```

El `<TOKEN>` se genera (vale una hora, de un solo uso) con:

```bash
gh api -X POST repos/JasonGomezzz/tiendanataly/actions/runners/registration-token --jq '.token'
```

Revisar que quedó en línea: GitHub → Settings → Actions → Runners, o `gh api
repos/JasonGomezzz/tiendanataly/actions/runners`.

Para pedir que alguien apruebe antes de tocar el servidor en cada despliegue (no solo que quede en verde la
compilación): Settings → Environments → crear `produccion` → *Required reviewers*.

## 8. Lightsail São Paulo (2 GB) paso a paso

Precios vistos en la consola el 8 dic 2026 para São Paulo (sin IGV): **2 GB, US$ 12 al mes** (2 vCPU, 60 GB SSD, 1.5 TB de transferencia) y 4 GB, US$ 24 (2 vCPU, 80 GB SSD, 2 TB). Los dos planes tienen los mismos 2 vCPU: el de 4 GB solo agrega RAM, disco y transferencia. Con las imágenes de GHCR el servidor no compila, así que 2 GB alcanza para la tienda entera (base, Redis, backend, worker, beat, tienda y Caddy) con el swap del paso 5. Si algún día queda chico: instantánea → nueva instancia más grande desde la instantánea → mover la IP estática.

Revisa el precio en la consola antes de crear nada. Lightsail cobra por hora hasta el tope del mes, también con la instancia **detenida**: para dejar de pagar hay que **eliminarla**. La IP estática es gratis solo mientras está adjunta a una instancia, y las instantáneas (*snapshots*) se cobran aparte, a US$ 0,05 por GB al mes (paso 9).

1. **Llave SSH** (en tu computadora; la privada nunca sale de ahí):
   ```bash
   ssh-keygen -t ed25519 -C "nataly-lightsail" -f ~/.ssh/nataly_lightsail
   ```
   Lightsail → *Account* → *SSH keys* → región **São Paulo** → *Upload new* → `~/.ssh/nataly_lightsail.pub`.
2. **Instancia:** *Create instance* → región **São Paulo (sa-east-1)**, zona A → *Linux/Unix* → *OS Only* → **Ubuntu 24.04 LTS** → llave `nataly_lightsail` → plan de **2 GB de RAM** (2 vCPU) → nombre `nataly-prod`.
3. **IP estática:** *Networking* → *Create static IP* → misma región → adjúntala a `nataly-prod`. Esa IP va en el registro `A` del dominio (y de `www`), en Cloudflare con la **nube gris** para el primer despliegue.
4. **Firewall de Lightsail** (instancia → *Networking*), en IPv4 y en IPv6:
   - SSH (22): *Restrict to IP address* con tu IP pública (`curl -4 ifconfig.me`). En IPv6, borra la regla de SSH si no la usas.
   - HTTP (80) y HTTPS (443): abiertos. Borra cualquier otra regla.
   - Si tu IP cambia, actualiza la regla desde la consola. El botón de SSH del navegador deja de funcionar con el 22 limitado: es lo esperado.
5. **Primer ingreso y base del servidor:**
   ```bash
   ssh -i ~/.ssh/nataly_lightsail ubuntu@IP-ESTATICA
   sudo apt-get update && sudo apt-get -y upgrade && sudo apt-get install -y unattended-upgrades
   sudo sshd -T | grep -E '^(passwordauthentication|permitrootlogin) '   # debe decir "no" y "no" o "prohibit-password"
   # 2 GB de swap: un pico de memoria no tumba la base
   sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile
   echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
   # ufw como segunda capa (la primera es el firewall de Lightsail)
   sudo ufw default deny incoming && sudo ufw allow OpenSSH && sudo ufw allow 80,443/tcp && sudo ufw enable
   ```
6. **Docker** (repositorio oficial de Docker para Ubuntu):
   ```bash
   sudo install -m 0755 -d /etc/apt/keyrings
   sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
   echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" | sudo tee /etc/apt/sources.list.d/docker.list
   sudo apt-get update && sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
   # Logs con tope (10 MB x 3 por contenedor) para que no llenen el disco
   echo '{"log-driver": "local", "log-opts": {"max-size": "10m", "max-file": "3"}}' | sudo tee /etc/docker/daemon.json
   sudo systemctl restart docker
   sudo usermod -aG docker ubuntu && exit           # vuelve a entrar para que tome el grupo
   ```
   El grupo `docker` equivale a root: solo para `ubuntu`.
7. **Login a GHCR con un token de solo lectura:** GitHub → tu perfil → *Settings* → *Developer settings* → *Personal access tokens* → *Tokens (classic)* → *Generate new token (classic)*: nombre `nataly-prod-ghcr`, un vencimiento (anótalo para renovarlo) y **solo** el permiso `read:packages`. Según la documentación de GitHub Packages el registro de contenedores pide tokens *classic*; si ya acepta los *fine-grained*, usa uno con solo lectura de paquetes. En el servidor:
   ```bash
   read -rs GHCR_TOKEN && echo "$GHCR_TOKEN" | docker login ghcr.io -u JasonGomezzz --password-stdin; unset GHCR_TOKEN
   chmod 600 ~/.docker/config.json
   ```
   Con solo `read:packages`, si alguien entra al servidor no puede publicar imágenes. (Alternativa: hacer públicos los dos paquetes en GHCR; no llevan secretos, pero se decide aparte.)
8. **Tienda:**
   ```bash
   git clone https://github.com/JasonGomezzz/tiendanataly.git && cd tiendanataly
   cp .env.prod.example .env.prod && chmod 600 .env.prod && nano .env.prod   # todo lo marcado GENERA/tu-dominio
   ./scripts/deploy.sh "$(git rev-parse HEAD)"
   ```
   El DNS tiene que apuntar a la IP estática **antes** de este paso (Caddy saca el certificado al arrancar). El primer despliegue no tiene respaldo previo ni versión a la que volver. Luego sigue con el superusuario, la 2FA y los datos del negocio de la sección 2.
9. **Instantáneas automáticas (recomendado):** instancia → *Snapshots* → *Automatic snapshots* → activar, a una hora de madrugada en Lima. Lightsail guarda las **7 últimas** (una por día) y borra la más vieja.
   - **Costo:** US$ 0,05 por GB al mes. La primera se cobra entera y las siguientes solo por lo que cambió desde la anterior: con el disco de 60 GB, como mucho unos US$ 3 a 3,50 al mes. Se cobran con Lightsail; el monto real se ve en *Billing*.
   - **Para qué sirven:** volver **todo el servidor** al estado de un día anterior si una actualización del sistema o un error de manos lo rompe: se crea una instancia nueva desde la instantánea y se le pasa la IP estática.
   - **No reemplazan** al respaldo diario cifrado fuera del servidor ([respaldos.md](respaldos.md)): las instantáneas viven en la misma cuenta de AWS y se pierden con ella.
   - Al desactivarlas, las que ya existen se siguen cobrando hasta borrarlas a mano.
