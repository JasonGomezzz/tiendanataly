# Checklist de salida a producción

## Resultados de las pruebas hechas (desarrollo local, mismo compose de producción)

| Prueba | Resultado |
|---|---|
| Tests automáticos (permisos, IDOR, stock, concurrencia, pagos, Culqi, webhooks, panel, seguridad, antispam, envíos, analítica, almacenamiento) | 625 en verde en `main` (8 dic 2026); la CI los corre sobre PostgreSQL en cada PR, incluida la concurrencia de la última unidad y `makemigrations --check` |
| Pedido de punta a punta en el navegador (local, 28 nov 2026) | bolso → checkout con distrito Miraflores (delivery S/ 10, total S/ 130) → Yape → comprobante guardado en almacenamiento privado → la administradora lo ve en el panel y aprueba → pedido **Pagado**, página «¡Gracias por tu compra!», Ventas con 1 pedido en Lima/Miraflores, `audit_stock` consistente; el comprobante sin sesión responde 403 |
| Carga: 40 visitantes simultáneos 30 s (home, tienda, producto, API) | 4 895 peticiones, 0 errores, p95 ≈ 166 ms, ≈ 160 req/s en una sola máquina local |
| Carga: 30 compradoras a la vez por la **última unidad** | exactamente **1** pedido creado, 29 "sin stock", `audit_stock` consistente |
| Respaldo y restauración | restauración en base de prueba con los mismos conteos |
| Bloqueo por intentos fallidos detrás del proxy | bloquea por IP real aunque el atacante falsifique `X-Forwarded-For` |
| `pip-audit` y `npm audit` | 0 vulnerabilidades conocidas |
| Imágenes de producción (local, 30 nov 2026) | backend 552 → 419 MB, como `app` (UID 10001), sin pytest, moto, pip-audit, tests ni `.env`; tienda 334 MB como `node`, sin código fuente ni `.env`. Pila de `docker-compose.prod.yml` en el puerto 8180: `/health/` 200, tienda 200, worker y beat ejecutando tareas; `deploy.sh` probado con respaldo previo, cambio de dueño de volúmenes viejos y vuelta atrás automática ante una tienda que no arranca |
| Lighthouse móvil (build de producción, local) | producto: rendimiento 98, LCP 2.3 s; accesibilidad 100, SEO 100, buenas prácticas 96. **Home: rendimiento 93–96, LCP 2.7–3.3 s (meta 2.5 s no alcanzada en laboratorio local)**: reevaluar en el servidor de prueba (HTTP/2 de Caddy en Lightsail) |
| Ensayo en Lightsail 2 GB, São Paulo (8 dic 2026, `SITE_ENV=staging`) | compilado en el servidor en 1,5 min; toda la pila usa 1,1 GB de RAM y quedan unos 700 MB libres; certificado emitido solo; 401 sin contraseña y `noindex`; `/media/comprobantes/` en 404; respaldo y restauración con los mismos conteos. Destapó el error 500 del ingreso al admin de Django con 2FA (corregido en el PR #58) |
| Lighthouse móvil en el ensayo (9 dic 2026, con #54, #58 y #59 juntos) | home: rendimiento **100**, LCP **1,1 s** con la página ya generada (la primera visita después de un despliegue: 89 y 3,3 s, mientras Next la vuelve a generar); ficha de producto 99, LCP 1,8 s; tienda 100, LCP 1,3 s. CLS 0, accesibilidad y buenas prácticas 100. SEO 58–61 porque staging bloquea la indexación a propósito. Fotos de la tienda: 210 KB en AVIF; la caché de fotos sigue en `HIT` tras recrear el contenedor |
| Lighthouse móvil en el ensayo con todo `main` (9 dic 2026, noche: zoom, carrusel y 67 productos) | home 100, LCP 1,5 s; tienda 100, LCP 1,6 s; fichas de producto 99–100, LCP 1,6–1,9 s con la caché de fotos lista (la primera visita a una foto recién cambiada: 96 y 2,5 s, mientras Next la convierte a AVIF). CLS 0 y buenas prácticas 100. Accesibilidad 97 en las fichas con varias fotos por los puntos del carrusel (8 px): corregido en el PR #66, 100 en local |

## Antes de abrir al público (bloqueantes)

- [ ] Dominio `natalyimport.com` comprado en Cloudflare Registrar en la cuenta **del desarrollador**, pagado por la dueña (ver `docs/hosting-opciones.md`, «Dominio»), y DNS apuntando a la IP estática del servidor, con la nube gris para el primer despliegue.
- [ ] Cuenta de Cloudflare y dominio protegidos (ver `docs/hosting-opciones.md`, «Al comprarlo»): 2FA en la cuenta del desarrollador con los códigos de respaldo guardados fuera del celular, acuerdo escrito con la dueña sobre quién es titular y quién paga, correo de ICANN confirmado antes de 15 días, datos del titular ocultos en WHOIS, bloqueo contra transferencias activado y renovación automática activada con una tarjeta vigente.
- [ ] Instantáneas automáticas activadas en el servidor de producción (como mucho unos US$ 3,50 al mes; ver `docs/despliegue.md`, sección 8, paso 9). No reemplazan al respaldo fuera del servidor.
- [ ] La dueña sabe que AWS no da soporte técnico 24/7 en el plan gratis: ante una caída responde el desarrollador (ver `docs/despliegue.md`, sección 5).
- [ ] Si se activa la nube naranja de Cloudflare: SSL/TLS en **Full (strict)**, `PROXY_DELANTE=cloudflare` en `.env.prod` y comprobar en la Auditoría que llega la IP real (ver `docs/despliegue.md`, «Cloudflare delante»).
- [ ] `.env.prod` completo; `DJANGO_SECRET_KEY`, contraseñas y `ADMIN_URL_PATH` generados al azar; `DJANGO_DEBUG=false`.
- [ ] `INTERNAL_API_SECRET` generado en `.env.prod` (lo leen backend y tienda): sin él, todas las visitas que pasan por el servidor de Next comparten un solo cupo de peticiones y la tienda puede responder 429 con tráfico. Ver `docs/despliegue.md`, «IP real de las visitantes en el SSR».
- [ ] Superusuario técnico creado; administradora y staff **sin** superusuario; 2FA activado con `enroll_2fa` y códigos de respaldo entregados.
- [ ] Correo SMTP configurado y probado. Lo usan recuperar contraseña y **confirmar el correo al registrarse**: con `ACCOUNT_EMAIL_VERIFICATION=true` (por defecto) y sin SMTP, `/cuenta` no ofrece crear cuenta con contraseña (aviso `accounts.W001` al arrancar; se compra sin cuenta o con Google). Probar con una cuenta real: registrarse, recibir el enlace, confirmarlo en `/verificar-correo` e ingresar; y pedir un enlace para restablecer la contraseña.
- [x] **Registro sin correo, sin errores** (en código): sin SMTP la configuración pública dice `registro_con_correo: false`, `/cuenta` oculta el formulario y ofrece comprar sin cuenta, y el endpoint de registro responde 403 con un mensaje claro sin crear nada. Nunca un 503 por falta de correo.
- [x] **«Continuar con Google»** (en código, opcional): botón oficial de Google Identity Services en `/cuenta`; Django verifica firma, `aud`, `iss`, vencimiento, correo verificado y nonce de la sesión; las cuentas del panel nunca entran con Google (queda en Auditoría); cuenta nueva solo con las casillas de privacidad y términos. Ver `docs/acceso-con-google.md`.
- [ ] Si se activa Google: cliente OAuth web en Google Cloud **con la cuenta de la dueña**, app publicada («En producción»), orígenes autorizados `https://tu-dominio.pe` y el de staging, ID de cliente en `GOOGLE_OAUTH_CLIENT_ID` y `NEXT_PUBLIC_GOOGLE_CLIENT_ID` (sin el secreto del cliente), frontend recompilado y prueba con una cuenta de Gmail real (nueva y existente) y con una cuenta del panel (debe rechazarla).
- [ ] **Aviso de pago a la dueña**: en el panel, Ajustes → «Correo para avisos de pagos» con su correo; subir un comprobante de prueba y confirmar que llega el correo con la captura adjunta (ver `docs/despliegue.md`, «Correo de la tienda»).
- [ ] Correo con el dominio propio (ver `docs/despliegue.md`, «Correo con el dominio propio»): `DEFAULT_FROM_EMAIL` con `@tu-dominio.pe`, dominio verificado en el proveedor SMTP, **un solo** registro SPF con su `include:`, DKIM publicado y la firma activada en el proveedor.
- [ ] DMARC publicado en `p=none` con `rua` a un buzón propio (sin `ruf`), y `sendtestemail` a una cuenta de prueba con `spf=pass`, `dkim=pass header.d=tu-dominio.pe` y `dmarc=pass` en las cabeceras.
- [x] Cuentas y sesiones (en código): la sesión del panel se cierra a las 12 h de entrar (`STAFF_SESSION_SECONDS`), el enlace para restablecer la contraseña dura 1 h y sirve una sola vez (`PASSWORD_RESET_TIMEOUT`), cambiarla cierra las demás sesiones, y las clientas nuevas confirman su correo antes de ingresar (enlace de 48 h, reenvío con límite). Las cuentas existentes quedaron verificadas.
- [ ] Respaldo copiado **fuera** del servidor, cifrado, con aviso si falla (`BACKUP_OFFSITE`, `.env.offsite` y `BACKUP_PING_URL`; ver `docs/respaldos.md`) y restauración probada en el servidor real. Es lo más importante de la lista.
- [ ] Sentry (plan gratuito) con `SENTRY_DSN` en `.env.prod`, y un chequeo externo gratuito a `/health/` (ver `docs/despliegue.md`, sección 6).
- [ ] En el servidor: `chmod 600 .env.prod .env.offsite`, firewall solo con 22/80/443, y confirmar con `docker compose ps` que `db` y `redis` no publican puertos y que hay **una sola** instancia de `beat`.
- [ ] Variables del repositorio en GitHub para compilar la tienda (`NEXT_PUBLIC_SITE_URL` con el dominio real, nombre y las opcionales; ver `docs/despliegue.md`, sección 7) y check verde de *Imágenes de producción* en `main`.
- [ ] Servidor creado (Lightsail São Paulo 2 GB: IP estática, firewall con 22 solo a tu IP, 80 y 443, llave SSH, Docker) y `docker login ghcr.io` con un token de solo `read:packages`; primer despliegue con `scripts/deploy.sh <sha>` (ver `docs/despliegue.md`, sección 8).
- [x] WhatsApp del negocio y titular de Yape/Plin y de las cuentas (la dueña), cargados en la base local desde `seed/negocio.local.yaml`.
- [ ] Datos reales que faltan: tipo de cambio, margen, reparto de los splash por fragancia y Peach.
- [ ] **Tarifas de envío reales** en `/admin` → Envíos: delivery en Lima por zona o distrito (¿y el Callao, `0701`?) y el tarifario del courier a provincias (Shalom, Olva u otro), cargado por CSV. Hoy quedan las tarifas de ejemplo migradas de las zonas anteriores (S/ 10 Lima Metropolitana, S/ 20 resto del Perú, recojo gratis). Ver `docs/direcciones-y-envio.md`, parte 1.
- [ ] Peso y medidas de los productos empacados (`/admin` → Productos → *Medidas*) o, al menos, el peso por defecto y el divisor volumétrico del courier en Ajustes → *Envíos*.
- [x] El DNI de la dueña **no hace falta** para la tienda: no se muestra en el sitio ni se guarda en el sistema. Solo lo pedirían Culqi, el banco o SUNAT si ella abre una cuenta o un RUC, y lo escribe ella misma en esos formularios oficiales (nunca en un chat).
- [x] Precios, tallas y stock confirmados por la dueña en su planilla (5 y 7 dic 2026, PR #54): **41 productos publicados y 1 agotado** (el polo Michael Kors, vendido). Las mochilas y el set de mini perfumes que nunca llegaron se quitaron; la categoría Mochilas vuelve cuando lleguen nuevas.
- [x] Quedan en borrador lo que no estaba en su lista (gorras, relojes, splash y sets de fragancia, polo Guess marmoleado, pack de polos U.S. Polo oscuros, bóxers Nautica, crema Cucumber y sérum), el polo CK camel (sin precio) y la polera Armani crema (sin talla).
- [ ] Por confirmar con la dueña: talla del pack U.S. Polo, de las tangas Steve Madden y de los panties Juicy; si las toallas Nanette Lepore son una o un juego; si los dos sets Aéropostale se separan (dama y hombre). Precio y línea de Peach.
- [x] Catálogo de mujer y hombre: cada producto tiene público (mujer, hombre o unisex; lo unisex sale en las dos secciones), menú con Mujer, Hombre y Todo, y `/tienda/mujer` y `/tienda/hombre` en el sitemap. Categorías nuevas: Polos, Conjuntos y polerones, Vestidos, Ropa interior, Gorras y Calzado; *Cuidado corporal* pasa a llamarse *Cuidado personal*.
- [x] Planilla de la dueña (precios, stock y tallas del catálogo de noviembre) recibida y cargada en `seed/inventory.yaml` (PR #54). El número de la planilla sigue al inicio de las notas internas de cada producto.
- [x] Aviso de marcas: dice que la tienda no está afiliada a ninguna de las marcas que vende (pie de página, ficha de producto y términos). La migración solo cambia el texto si nadie lo había editado.
- [ ] Regla nueva de **ropa interior sin cambios ni devoluciones** por higiene (salvo falla de fábrica o producto equivocado, Ley 29571): incluirla en la revisión del asesor junto con los demás textos legales.
- [x] Medios de pago cargados en la base local: Yape y Plin (mismo número), transferencia BCP e Interbank con su CCI. Los números **no están en el repositorio**: viven en `seed/negocio.local.yaml` (ignorado por git).
- [ ] En producción: copiar `seed/negocio.local.yaml` al servidor y correr `python manage.py load_business_data`, o escribirlos en `/admin` → Ajustes (Yape/Plin y *Cuentas para transferencias*). El archivo ya incluye WhatsApp y titulares; al guardar desde `/admin` la tienda se actualiza al instante.
- [x] Logo provisional de Naty’s (`frontend/public/brand/logo.png` y el monograma; ver `docs/marca.md`). La dueña aprobó el diseño; falta que confirme la versión con «Naty’s».
- [ ] Fotos finales de producto en 1200 × 1500 px, JPG sRGB (ver `docs/guia-fotos.md`).
- [x] **Fotos sin metadatos**: toda foto de producto, reseña o comprobante se regraba al guardarse sin EXIF (GPS de donde se tomó, celular, fecha), XMP, IPTC ni comentarios, derecha y con el lado mayor hasta `MAX_IMAGE_SIDE_PX` (2560 px). Ver `docs/guia-fotos.md`.
- [ ] Si el servidor ya tiene fotos o comprobantes subidos antes de ese cambio: `$P exec backend python manage.py limpiar_metadatos_fotos --dry-run`, revisar el conteo y correrlo sin `--dry-run`. Se puede repetir: lo limpio no se toca.
- [ ] **Textos legales** revisados con un asesor: términos, privacidad (Ley 29733), cambios y devoluciones, **Libro de Reclamaciones** (verificar los requisitos vigentes de Indecopi para venta online y completar razón social/RUC en Ajustes).
- [x] Decidido: la dueña vende como **persona natural sin RUC**. Pendiente: poner su nombre completo como titular en términos y privacidad (textos marcados con corchetes; ahí no va el DNI) y que un contador o abogado confirme qué datos del titular debe mostrar una persona natural. Ojo: una actividad comercial habitual suele requerir inscribirse en SUNAT (RUC y régimen), y es probable que Culqi y otras pasarelas lo pidan para abrir la cuenta; confírmalo con un contador antes de depender de la pasarela. La facturación electrónica sigue fuera de alcance (los campos RUC/DNI ya existen).
- [ ] Probar un pedido completo real: Yape/Plin con comprobante → aprobación en el panel → entrega.
- [ ] Alta en Google Search Console con el `sitemap.xml`; revisar la vista previa al compartir un producto en WhatsApp/Instagram.

## Base y archivos (dentro del servidor)

Supabase quedó **descartado** el 8 dic 2026: costaba más que el servidor. La base (PostgreSQL), las fotos (volumen `media`) y los comprobantes (volumen `private_media`) viven en el servidor, con respaldo diario y copia externa cifrada en Cloudflare R2. El código genérico sigue por si la tienda crece: `DATABASE_URL` para una base PostgreSQL gestionada y `MEDIA_STORAGE=s3` para un almacenamiento S3 compatible (por ejemplo R2).

- [x] Comprobantes de pago privados también con disco local (volumen `private_media` + vista protegida del panel). Al actualizar el servidor: `migrar_medios --origen /app/media --borrar-comprobantes-publicos` (ver `docs/despliegue.md`, sección 4).

## Analítica y cookies (ver `docs/analitica.md`)

- [x] Aviso de cookies propio (aceptar / rechazar / configurar), cookie `mf_consent` de 6 meses, Consent Mode v2 con todo denegado por defecto y gtag.js sin cargar hasta aceptar; se reabre desde «Preferencias de cookies» en el pie. No aparece en `/admin` ni se abre solo en checkout y pedido.
- [x] GA4 opcional con `NEXT_PUBLIC_GA_ID` (sin la variable no se carga nada y la CSP no lo permite). Eventos de ecommerce estándar con URLs limpias; `purchase` al ver el pedido ya pagado, con `transaction_id` opaco (HMAC), una vez por pedido.
- [x] Origen del pedido (UTM y página de llegada) guardado en el pedido, y página **Ventas** en el panel solo para la Administradora (departamento, distrito, productos, ticket promedio, canales, conversión).
- [x] Política de privacidad con la sección «Cookies y analítica» (qué cookies, para qué, cuánto duran, cómo retirar el consentimiento).
- [ ] Crear la propiedad GA4 con la cuenta de la dueña, poner `NEXT_PUBLIC_GA_ID` en `.env.prod` y reconstruir el frontend.
- [ ] En GA4 → flujo web → Medición mejorada: **desactivar «cambios de página basados en el historial»** y «búsqueda en el sitio» (obligatorio, ver `docs/analitica.md`, sección 2); activar la redacción de datos; Google Signals apagado.
- [ ] Probar el consentimiento en el dominio real (sin aceptar no hay peticiones a Google; al rechazar se borran las `_ga`) y ver un `purchase` de prueba en Tiempo real.
- [ ] Vincular Search Console con GA4 y armar los enlaces con UTM de la bio de Instagram, WhatsApp y TikTok.

## Conservación de datos (Ley 29733)

- [x] Limpieza diaria `limpiar_datos_vencidos` (Celery beat, 4:00 hora de Lima; reglas en `apps/core/retencion.py`), en bloques transaccionales e idempotente, con comando `--dry-run`. Plazos por defecto, editables con `RETENCION_*`: carritos sin actividad 30 días; sesiones vencidas al vencer; eventos salientes enviados 90; eventos de pago procesados 180; **archivo** de comprobantes rechazados 90 (el registro del pago queda); pedidos expirados o cancelados sin pago aprobado ni en revisión, anonimizados a los 180 días sin movimiento (quedan distrito, montos, productos y UTM: la página Ventas no cambia).
- [x] La política de privacidad muestra esos plazos (los lee de la API) y explica cómo pedir el borrado.
- [x] **No toca** pedidos pagados (tampoco los cancelados después de pagar) ni comprobantes aprobados: son respaldo contable.
- [ ] Plazo de conservación de pedidos pagados y comprobantes aprobados: lo define el **contador**. Ponerlo en la política (hoy dice «[plazo por confirmar con el contador]») y, si corresponde, programar su limpieza.
- [ ] Confirmar con la dueña y el asesor legal los plazos por defecto antes de abrir.
- [ ] En el servidor, después del primer despliegue: `limpiar_datos_vencidos --dry-run`, revisar los números y confirmar al día siguiente la línea «Limpieza de datos vencidos» en `logs worker`.
- [ ] Aún sin plazo ni limpieza automática: avisos de stock («Avísame cuando vuelva»), eventos salientes fallidos (llevan nombre y teléfono), hojas del Libro de Reclamaciones (plazo de Indecopi por confirmar) y la dirección de entrega de los pedidos de una cuenta eliminada. Tampoco hay botón en el panel para anonimizar a una clienta invitada que lo pide por WhatsApp (hoy: `Customer.anonymize()` desde `manage.py shell`).

## P0 de lanzamiento (Fase 3)

- [x] **Staging con noindex y contraseña** (en código): `SITE_ENV=staging` → `robots.txt` con `Disallow: /`, `X-Robots-Tag: noindex, nofollow` en todas las respuestas (también errores) y contraseña en Caddy (`STAGING_AUTH_USER` / `STAGING_AUTH_HASH`). Producción no cambia. Levantado el 8 dic 2026 en Lightsail 2 GB (São Paulo) con una dirección `sslip.io`: 401 sin contraseña y `noindex` comprobados.
- [x] **HTTPS, HSTS y un solo dominio** (en código): Caddy pone HSTS de un año en todas las respuestas HTTPS (tienda, API y fotos; nunca en `localhost`) y responde 301 de `www` al dominio principal con `SITE_WWW_ADDRESS`. Caddyfile validado con `caddy:2` en modo producción, staging y local (`localhost` y `:80`). Falta: registro DNS de `www` y probar con el dominio real (`curl -I https://www.tu-dominio.pe/x?y=1` → 301 a `https://tu-dominio.pe/x?y=1`).
- [x] **Antispam** en checkout, registro, recuperar contraseña, comprobante y Libro de Reclamaciones: honeypot siempre activo (rechazo silencioso que parece éxito) + Cloudflare Turnstile validado en Django, opcional. Si Cloudflare no responde, **falla abierto** (decisión documentada en `docs/despliegue.md`). Falta (opcional): crear el widget en Cloudflare y poner `TURNSTILE_SECRET_KEY` y `NEXT_PUBLIC_TURNSTILE_SITE_KEY`.
- [x] **Botón flotante de WhatsApp** en la tienda con mensaje según la página (en producto: nombre y enlace), 56 px, `aria-label` y foco visible. No aparece en `/admin`, `/checkout` ni en la página del pedido (que ya tiene su botón de WhatsApp con los datos del pedido: una sola llamada a la acción). Sube sola si hay aviso de cookies (`--consent-offset`).
- [x] **LCP del home < 2.5 s en móvil**: medido en el servidor de prueba el 9 dic 2026, **1,1 s** (rendimiento 100; antes, en local: 2.7–3.3 s). Repetir con el dominio real. Qué cambió: la foto principal es la única imagen precargada (`preload` + `fetchPriority="high"`, AVIF/WebP, `sizes` que en celular pide la versión de 640 px); las 2 primeras tarjetas de «Toda la colección» ya no se precargan (están bajo el pliegue y competían por ancho de banda); el logo de la cabecera carga con prioridad baja y sin precarga. Se revisó y ya estaba bien: `next/font` autoalojado con `display: swap` (solo 2 fuentes precargadas, ≈ 64 KB), home estático con ISR y el script de Turnstile no se carga en el home.
- [x] **Accesibilidad**: fotos de la galería con alt «Producto, foto N de M», logo del pie «Logo de …»; las fotos de categoría quedan con `alt=""` a propósito (el nombre ya está en el enlace). Contraste AA: todos los colores de texto del tema pasan (umber 6.8:1, rose-text 5.4:1 sobre blanco); se corrigió el texto de error de la bolsa (rose 2.8:1 → rose-text), los placeholders (→ umber) y el anillo de foco (rose → rose-text, 5.4:1). No se cambió ningún color del tema.
- [x] **Borrar datos de prueba**: `python manage.py purge_test_data --dry-run` (solo cuenta) y `--confirm` (borra en una transacción). Ver abajo.

### Antes de abrir: limpiar datos y rotar llaves

1. Respaldo manual (`$P exec backup sh /scripts/backup.sh`), luego `$P exec backend python manage.py purge_test_data --dry-run`, revisar los números y correr `--confirm`. Borra pedidos, pagos y comprobantes (con sus archivos), eventos de pago, clientas, direcciones, consentimientos, cuentas de clientas, carritos, avisos de stock, reclamaciones y eventos salientes. Devuelve el stock **reservado** con su movimiento (`audit_stock` queda limpio). Lo que un pedido de prueba ya **vendió** no se devuelve solo: el comando lo lista por SKU para ajustarlo con motivo en `/admin`. La numeración de pedidos y reclamaciones continúa (no se reinicia, para no confundir el registro de auditoría).
2. Rotar o crear de cero, sin reutilizar nada de desarrollo ni staging:
   - [ ] `DJANGO_SECRET_KEY` (cierra todas las sesiones de prueba), `POSTGRES_PASSWORD` y `ADMIN_URL_PATH`.
   - [ ] `REVALIDATE_SECRET` y `N8N_WEBHOOK_SECRET` (también en n8n).
   - [ ] `INTERNAL_API_SECRET` (uno nuevo, distinto del de staging).
   - [ ] Contraseñas de las cuentas de staff usadas en pruebas y su 2FA (`enroll_2fa correo --reset`); borrar cuentas de staff de prueba desde el admin.
   - [ ] `EMAIL_HOST_PASSWORD` (contraseña de aplicación del correo).
   - [ ] `GOOGLE_PLACES_KEY` y `GOOGLE_MAPS_EMBED_KEY`: restringidas por IP del servidor y por dominio; si se compartieron en pruebas, crear nuevas.
   - [ ] `TURNSTILE_SECRET_KEY` y `NEXT_PUBLIC_TURNSTILE_SITE_KEY`: nunca las llaves de prueba `1x000…` en producción.
   - [ ] `GOOGLE_OAUTH_CLIENT_ID` / `NEXT_PUBLIC_GOOGLE_CLIENT_ID`: el cliente de producción, que solo autoriza el dominio real (no el de staging ni `localhost`).
   - [ ] `CULQI_*`: en producción vacías mientras Culqi siga en pausa; nunca llaves `test` en producción.
   - [ ] `STAGING_AUTH_USER` / `STAGING_AUTH_HASH`: una contraseña propia de staging, distinta de cualquier otra.
   - [ ] Respaldos: `RCLONE_CONFIG_R2_ACCESS_KEY_ID` / `RCLONE_CONFIG_R2_SECRET_ACCESS_KEY` (llave de R2 limitada al bucket) y `RCLONE_CONFIG_OFFSITE_PASSWORD` (guardar esta última fuera del servidor: sin ella no se restaura), `BACKUP_PING_URL`.
   - [ ] `SENTRY_DSN` del proyecto de producción (`SENTRY_ENVIRONMENT=production`; staging con el suyo).

## Para activar Culqi (EN PAUSA desde el 27 nov 2026; después del lanzamiento)

- [x] Pago con tarjeta apagado y oculto con `CULQI_ENABLED=false` (por defecto): la tienda cobra solo con Yape, Plin y transferencia (BCP, Interbank) con comprobante y aprobación en el panel; los endpoints de Culqi responden 404 y la CSP no incluye sus dominios. El código y los tests de Culqi se conservan.
- [x] Flujo manual cubierto con tests de API: pedido → comprobante (Yape, Plin, BCP, Interbank) → aprobación o rechazo en el panel → `PAGADO` → evento para el aviso por WhatsApp; el rol Staff no aprueba ni rechaza pagos.
- [ ] En `.env.prod` al lanzar: `PAYMENTS_PROVIDER=manual_yape_plin`, `CULQI_ENABLED=false`, `NEXT_PUBLIC_CARD_PAYMENTS=false`, y `manage.py check` sin avisos `payments.W001`/`W002`.
- [ ] Cuenta de Culqi a nombre de la dueña, aprobada.
- [ ] Validar en sandbox los puntos NO verificados de `docs/pagos-culqi.md` (URL base, unidad del monto, campos, estados de orden, formato del webhook).
- [ ] Migrar de Checkout v4 (anunciado como próximo a retirarse) a Checkout Custom.
- [ ] Registrar el webhook en CulqiPanel y probar un cargo, un rechazo y un reintento.
- [ ] `CULQI_ENABLED=true`, `PAYMENTS_PROVIDER=culqi` + llaves en `.env.prod` y `NEXT_PUBLIC_CARD_PAYMENTS=true` recompilando el frontend (pasos en `docs/pagos-culqi.md`); configurar la comisión real en Ajustes y recalcular precios.
- [ ] Al reactivarlo, volver a mencionar la tarjeta en términos y privacidad (hoy dicen que no se aceptan tarjetas).

## Mejoras futuras (no bloquean el lanzamiento)

- [ ] **Google Maps (construido, falta activarlo):** mapa del punto de recojo y sugerencias de dirección en el checkout. Presupuesto previsto S/ 39 al mes. Pasos, topes de gasto y lista de verificación en `docs/direcciones-y-envio.md`; se apaga o enciende con `GOOGLE_MAPS_EMBED_KEY` y `GOOGLE_PLACES_KEY`, y sin llaves la tienda funciona igual.
- [ ] Escribir el punto de recojo real en `/admin` → Ajustes → *Recojo* (nombre y dirección tal como en Google Maps).
- [x] Envíos cotizados por ubigeo (distrito INEI): selector departamento → provincia → distrito en el checkout, tarifas por alcance (gana la más específica), peso volumétrico, envío gratis desde un monto, recálculo en el servidor e importación del tarifario por CSV. Probado con tests; falta probarlo de punta a punta con las tarifas reales.
- [ ] Envío por distancia en Lima (Routes): no construido; ver el final de `docs/direcciones-y-envio.md`.
- [ ] Sentry también en el frontend (hay que ajustar la CSP y evitar datos personales).

## Operación continua
- La CI ya corre en cada cambio (`.github/workflows/ci.yml`). Revisar semanalmente los PR de Dependabot y su resultado.
- Probar la restauración de respaldos cada mes.
- Revisar los reportes DMARC: tras 2 a 4 semanas sin correos legítimos que fallen, pasar a `p=quarantine`, y tras otras 2 a 4 semanas, a `p=reject`.
- Rotar `CULQI_SECRET_KEY`, `REVALIDATE_SECRET`, `N8N_WEBHOOK_SECRET` si alguna vez se exponen.
