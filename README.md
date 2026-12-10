# Marle Fashion

Tienda web de importación y venta de ropa y accesorios para mujer y hombre (ropa, ropa interior, bolsos, relojes, fragancias y cuidado personal) de distintas marcas, para un negocio familiar en Lima.
Monorepo con **Django + DRF + PostgreSQL** (backend), **Next.js (App Router) + TypeScript + Tailwind** (frontend), Celery + Redis para tareas, y Docker Compose para desarrollo.

> Tienda independiente de importación, no afiliada a ninguna de las marcas que vende. Las fotos de producto son propias.

## Estado

Lo que falta para abrir al público (dominio, servidor de producción, cuentas externas y datos del negocio) está en [docs/checklist-salida.md](docs/checklist-salida.md). El ensayo en un servidor de prueba (Lightsail 2 GB, con contraseña) corre desde el 8 dic 2026.

| Etapa | Contenido | Estado |
|---|---|---|
| 1. Base | Monorepo, modelos, seed, API base, admin con roles, auth segura, tests | Hecha |
| 2. Vitrina | Catálogo, producto, bolsa, reserva atómica, WhatsApp, Yape/Plin manual, SEO | Hecha |
| 3. Pagos y estados | Culqi (sin validar contra sandbox), webhooks verificados, n8n, encargos con adelanto | Hecha; Culqi en pausa |
| 4. Panel `/admin` en Next.js | Dashboard, alta de producto con cámara, calculadora, tablero de pedidos | Hecha |
| 5. Endurecimiento y salida | 2FA, IP real tras proxy, CSP, respaldos, CI, carga, compose de producción | Hecha |
| Datos reales | Catálogo con fotos propias, logo de la marca, fotos de mesa con fondo quitado | Hecha |
| Ofertas | Oferta «N por S/ X» por producto (aplicada en bolsa, checkout y pedido) | Hecha |
| Medios de pago | Yape, Plin y transferencia (BCP, Interbank) con imagen de referencia y botón de copiar; cuentas editables en el panel | Hecha |
| Producción | Respaldos con copia externa cifrada y aviso, healthchecks, un solo `beat`, Sentry opcional | Hecha; falta crear las cuentas externas |
| Mujer y hombre | Público por producto (mujer, hombre o unisex), secciones `/tienda/mujer` y `/tienda/hombre` | Hecha |
| Catálogo confirmado | Precio, talla y stock de la planilla de la dueña: 41 productos publicados y 1 agotado (8 dic 2026); lo que no estaba en su lista queda en borrador | Hecha |

Documentación: [despliegue](docs/despliegue.md) · [dónde alojar (Lightsail + Cloudflare)](docs/hosting-opciones.md) · [envíos por ubigeo y Google Maps](docs/direcciones-y-envio.md) · [respaldos](docs/respaldos.md) · [checklist de salida](docs/checklist-salida.md) · [cuentas sin correo y acceso con Google](docs/acceso-con-google.md) · [Culqi y n8n](docs/pagos-culqi.md) · [marca](docs/marca.md) · [guía de fotos](docs/guia-fotos.md).

Analítica: [GA4 con aviso de cookies y página «Ventas» del panel](docs/analitica.md) (opcional con `NEXT_PUBLIC_GA_ID`; la página Ventas funciona siempre).

## Levantar el proyecto

Requisitos: Docker Desktop encendido.

```bash
cp .env.example .env        # y edita los valores marcados "cambia"
docker compose up --build
```

Esto arranca Postgres, Redis, el backend (migra y crea los roles solo), el worker y el beat de Celery, y el frontend.

El panel de la administradora está en `/admin` (login con correo, contraseña y código 2FA). Producción: ver [docs/despliegue.md](docs/despliegue.md) y `docker-compose.prod.yml` (imágenes en GHCR que publica la CI y `scripts/deploy.sh`).

| Servicio | URL |
|---|---|
| Frontend | http://localhost:3000 |
| API | http://localhost:8000/api/v1/ |
| Admin de Django | `http://localhost:8000/<ADMIN_URL_PATH>` (valor de `.env`) |

Primer uso:

```bash
docker compose exec backend python manage.py seed_inventory      # carga los productos de seed/inventory.yaml
docker compose exec backend python manage.py createsuperuser     # solo el desarrollador es superusuario
```

Yape, Plin y las cuentas bancarias **no están en el repositorio**: se copian `seed/negocio.example.yaml` a `seed/negocio.local.yaml` (ignorado por git), se llenan los datos reales y se corre:

```bash
docker compose exec backend python manage.py load_business_data
```

También se pueden escribir desde `/admin` → Ajustes.

### Usuarias del admin

La dueña y el staff **no son superusuarios**. Se crean desde el admin (como superusuario) y se les asigna el grupo `Administradora` o `Staff`, con `is_staff` activo. Los grupos los crea `python manage.py setup_roles` (corre solo al iniciar el backend).

| Rol | Puede | No puede |
|---|---|---|
| Administradora | productos, precios y costos, pedidos, pagos, clientas, configuración, tipo de cambio, auditoría | usuarios, grupos, dispositivos 2FA |
| Staff | productos (sin costos ni precios) y pedidos | finanzas, pagos (incluido marcar un pedido como pagado), clientas, configuración, auditoría, borrar productos |
| Superusuario | todo | — |

### 2FA

Con `ADMIN_REQUIRE_2FA=true` (siempre activo en producción) el admin exige un código TOTP, y el login por API de cuentas `is_staff` también. Para activarlo a una usuaria: `python manage.py enroll_2fa correo@ejemplo.com`, y entregarle el QR y los códigos de respaldo (si pierde el celular, `--reset`; ver [docs/despliegue.md](docs/despliegue.md)). En el admin de Django se entra en dos pasos: correo y contraseña, y luego el dispositivo TOTP y el código.

La sesión del panel (cuentas `is_staff`, por la API o por el admin de Django) se cierra a las `STAFF_SESSION_SECONDS` de entrar (12 h por defecto), aunque se siga usando. Las clientas siguen con 14 días.

### Cuentas de clientas

- **Confirmar el correo** (`ACCOUNT_EMAIL_VERIFICATION=true`, por defecto): al registrarse en `/cuenta` no se inicia sesión. Llega un correo con un enlace firmado que vence a las `EMAIL_VERIFICATION_TIMEOUT` (48 h) y abre `/verificar-correo`; confirmar **no** inicia sesión, luego se ingresa con la contraseña. Si intenta ingresar sin confirmar, `/cuenta` se lo dice y ofrece reenviar el enlace (máximo 3 correos por hora a la misma dirección y `THROTTLE_EMAIL_VERIFICATION` por IP; la respuesta es la misma exista o no la cuenta). Restablecer la contraseña desde el correo también lo confirma.
- Las cuentas que ya existían quedaron verificadas (migración `accounts.0003`). El staff (2FA) y la compra como invitada no cambian. El admin de Django muestra y permite marcar *correo verificado*.
- En desarrollo el correo sale en el log del backend (`docker compose logs backend`); en producción hace falta SMTP. Con `ACCOUNT_EMAIL_VERIFICATION=false` (solo entornos sin correo) el registro inicia sesión como antes.
- **Sin SMTP** (con la verificación activa) `/cuenta` no ofrece crear cuenta con contraseña y ofrece comprar sin cuenta; el endpoint de registro responde 403 sin crear nada y al arrancar aparece el aviso `accounts.W001`. Nunca un 503 por falta de correo.
- **«Continuar con Google»** (opcional, `GOOGLE_OAUTH_CLIENT_ID` y `NEXT_PUBLIC_GOOGLE_CLIENT_ID`): botón oficial de Google; Django verifica el ID token y las cuentas del panel nunca entran así. Ver [docs/acceso-con-google.md](docs/acceso-con-google.md).
- **Recuperar contraseña**: el enlace vence a las `PASSWORD_RESET_TIMEOUT` (1 h), sirve una sola vez y el correo dice cuánto dura. Al cambiarla se cierran las demás sesiones de esa clienta (Django invalida las sesiones cuyo hash ya no calza con la contraseña).

## Tests

```bash
docker compose run --rm backend pytest
```

Incluyen permisos por rol, IDOR, auth/CSRF/lockout/rate limit, reservas y descuento de stock, **concurrencia de la última unidad** (requiere PostgreSQL), cálculo de precios, estados de pedido y expiración, y seed.

Sin Docker se puede correr casi todo sobre SQLite (el test de concurrencia se omite):

```bash
cd backend && pip install -r requirements-dev.txt
TEST_DB=sqlite pytest
```

### Dependencias de Python

Los rangos viven en `backend/requirements.in` (producción) y `backend/requirements-dev.in` (tests). `requirements.txt` y `requirements-dev.txt` tienen las versiones exactas con hashes que genera pip-compile, y los tests usan las mismas versiones que producción. Para agregar o subir una, edita el `.in` y corre `sh scripts/compilar-requirements.sh` (o `--upgrade-package nombre`); después `docker compose build backend` y los tests. Dependabot hace lo mismo cada semana.

Auditoría de stock (compara contadores con el libro de movimientos):

```bash
docker compose exec backend python manage.py audit_stock
```

## Arquitectura en una mirada

- **Stock**: `ProductVariant.stock_disponible` (físico) y `stock_reservado`, solo modificables por `apps/inventory/services.py` (bloqueo de fila con `select_for_update`, un `InventoryMovement` por cambio). Reservas con expiración configurable (`StoreSettings.minutos_reserva`); el job de Celery libera y pasa el pedido a `EXPIRADO`.
- **Precios**: `apps/pricing/services.py`, función pura con `Decimal`: `(precio_usd + envío + impuestos) × tipo de cambio + margen`, con la comisión de pasarela incorporada y redondeo comercial hacia arriba.
- **Envíos**: cotización por ubigeo del INEI en `apps/shipping/quote.py` (función pura con `Decimal`: gana la tarifa más específica, peso facturable = máx(real, volumétrico)). El checkout recalcula el costo en el servidor. Los 1 891 distritos se cargan con `load_ubigeo` (corre solo al iniciar el backend). Ver [direcciones y envío](docs/direcciones-y-envio.md).
- **Pedidos**: máquina de estados en `apps/orders/services.py` con historial y eventos al outbox (n8n, fase 3). El cliente consulta por `public_token` (UUID), no por id.
- **Pagos**: interfaz `PaymentProvider` + adaptadores. Hoy solo `manual_yape_plin` (Yape, Plin y transferencia con comprobante y aprobación en el panel). Culqi está **en pausa** desde el 27 nov 2026: su código se conserva, apagado con `CULQI_ENABLED=false` (ver [docs/pagos-culqi.md](docs/pagos-culqi.md)).
- **Sesión**: cookies `HttpOnly`, `SameSite=Lax`, CSRF activo. El frontend habla solo con Next, que reenvía `/api/v1/*` al backend.
- **Autorización**: siempre en Django. Los endpoints privados filtran por propietaria.

## Variables de entorno

Todas están documentadas en [`.env.example`](.env.example). Los secretos solo viven en `.env` (ignorado por git).

## Pendientes de negocio

Reparto de los 5 splash clásicos por fragancia, línea exacta de la crema (`crema-corporal-cucumber`), tallas por confirmar de algunos productos, RUC y pasarela, zonas y costos de envío, y comprar el dominio a nombre de la dueña. El hosting ya está decidido: AWS Lightsail São Paulo de 2 GB con el DNS en Cloudflare (ver [docs/hosting-opciones.md](docs/hosting-opciones.md)). Todo lo del negocio se edita desde el admin; nada está fijo en código.

## Backups

En producción el servicio `backup` respalda cada 24 h la base, las fotos y los comprobantes, con copia cifrada fuera del servidor y aviso si falla: ver [docs/respaldos.md](docs/respaldos.md). En desarrollo, a mano:

```bash
docker compose exec db pg_dump -U $POSTGRES_USER -Fc $POSTGRES_DB > backups/tienda.dump
docker compose exec -T db pg_restore -U $POSTGRES_USER -d $POSTGRES_DB --clean < backups/tienda.dump
```
