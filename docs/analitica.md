# Analítica: Google Analytics 4, cookies y página «Ventas»

Hay dos fuentes de datos y conviene no mezclarlas:

| | Página **Ventas** del panel (`/admin/ventas`) | **Google Analytics 4** |
|---|---|---|
| Qué mide | Pedidos reales de nuestra base: ingresos, de dónde compran, productos, canales, conversión | Visitas, páginas, embudo de compra |
| Quién cuenta | Todos los pedidos | Solo las visitantes que **aceptan** la analítica |
| Necesita cuentas externas | No | Sí (propiedad GA4) |
| Es la fuente de verdad del dinero | **Sí** | No (cifras siempre menores) |

Sin `NEXT_PUBLIC_GA_ID` la tienda no carga nada de Google, no muestra el aviso de cookies y la página Ventas funciona igual.

## 1. Lo que ya está construido

- **Aviso de cookies propio** (`frontend/src/components/ConsentBanner.tsx`): Aceptar, Rechazar y Configurar con el mismo peso. No es modal; mientras no se responde, todo queda denegado. No aparece solo en `/checkout` ni en `/pedido/…` (para no tapar el botón de pagar) ni en `/admin`. Se reabre desde **«Preferencias de cookies»** en el pie de página. Mientras está abierto reserva su alto al final de la página y publica `--consent-offset` (CSS) para que otros botones flotantes puedan subir.
- **Cookie de la elección** `mf_consent` (propia, 6 meses, valor tipo `v1.a1.20261127`, sin datos personales). Al cambiar la versión `v1` se vuelve a preguntar.
- **Consent Mode v2 en modo básico** (`frontend/src/lib/analytics.ts`): se fija `ad_storage`, `ad_user_data`, `ad_personalization` y `analytics_storage` en `denied` antes de cualquier otra orden, y **gtag.js no se descarga** hasta que la visitante acepta. Al aceptar solo se concede `analytics_storage`; las señales de anuncios quedan siempre denegadas. Al retirar el consentimiento se apaga gtag (`ga-disable-<ID>`) y se borran las cookies `_ga`.
  - Por qué básico y no avanzado: en modo avanzado gtag envía «pings sin cookies» a Google aunque la persona no acepte. La regla del proyecto es no mandar nada a terceros sin permiso; a cambio, GA4 no modela las conversiones de quien rechaza (para eso está la página Ventas).
- **Configuración de GA4 por código**: `send_page_view: false` (las vistas las mandamos con la URL limpia), Google Signals y personalización de anuncios desactivadas, cookies `_ga` de 13 meses.
- **URLs sin datos personales**: a GA4 solo llega la ruta, con `/pedido/<token>` convertido en `/pedido/[token]`, y solo estos parámetros: `utm_*`, `categoria`, `marca`, `ordering`, `ultimas`, `disponible`, `precio_min`, `precio_max`. Nunca `q` (buscador), tokens de pedido ni de contraseña. Si la visita viene de otra web, solo su dominio.
- **CSP**: los dominios de Google (`*.googletagmanager.com`, `*.google-analytics.com`, `*.analytics.google.com`) entran a la CSP de `frontend/next.config.ts` solo si `NEXT_PUBLIC_GA_ID` existe al compilar.

### Eventos de ecommerce (moneda PEN)

| Evento | Dónde | Notas |
|---|---|---|
| `page_view` | Cada página de la tienda (también al navegar sin recargar) | URL limpia |
| `view_item_list` | `/tienda` | Nombre de lista: «Tienda», «Categoría …», «Marca …» o «Búsqueda» (sin el texto buscado) |
| `view_item` | `/producto/[slug]` | |
| `add_to_cart` | Al añadir a la bolsa | Con la variante (`item_variant`) |
| `begin_checkout` | Al entrar al checkout con productos | Una vez por visita a la página |
| `add_shipping_info` | Al crear el pedido | `shipping_tier` = método (`delivery_lima`, `recojo`, `courier_provincia`), nunca la dirección |
| `add_payment_info` | En `/pedido/[token]`, al elegir Yape, Plin o transferencia | `payment_type`: `yape`, `plin`, `transferencia` (o `tarjeta` si algún día vuelve Culqi) |
| `purchase` | En `/pedido/[token]`, cuando el pedido **ya está pagado** | Una sola vez por pedido |

`item_id` es el slug del producto en todos los eventos, para que GA4 junte vistas, bolsa y compras del mismo producto.

### Decisión: `purchase` va cuando el pago está aprobado, no al crear el pedido

Con Yape, Plin y transferencia el pedido nace «pendiente de pago» y muchos vencen sin pagarse. Si `purchase` se enviara al crear el pedido, GA4 mostraría ingresos que nunca entraron. Por eso se envía cuando la clienta ve su seguimiento (`/pedido/[token]`) y el pedido ya está en *pagado* o un estado posterior. El seguimiento se refresca solo cada 30 s mientras espera la verificación, y el aviso por WhatsApp lleva al mismo enlace, así que normalmente lo ve.

Consecuencia aceptada: si la clienta nunca vuelve a abrir su seguimiento después de la aprobación, esa compra no llega a GA4. La página Ventas sí la cuenta. En un encargo, el valor es el total del pedido (no solo el adelanto), igual que en Ventas.

No se usa el Measurement Protocol (envío desde el servidor): obligaría a guardar el identificador de GA4 junto a los datos de la clienta y a manejar otra llave secreta.

### Decisión: `transaction_id` opaco

El token público del pedido no se manda a Google: con él se ve el pedido y el mensaje de WhatsApp incluye el nombre de la clienta. Tampoco el número correlativo. El backend calcula `ref_analitica` = HMAC‑SHA256 del token con la `SECRET_KEY` (20 caracteres hex, `apps/orders/attribution.py`) y lo entrega en el seguimiento del pedido. No se puede revertir ni calcular desde fuera, y es estable, así que sirve para deduplicar. Si algún día se rota `DJANGO_SECRET_KEY`, los pedidos antiguos tendrían otro id en GA4 (no afecta nada más).

«Una sola vez por pedido»: el navegador guarda los ids ya enviados (`mf_ga_compras`, solo con consentimiento, máximo 20) y GA4 además deduplica por `transaction_id`.

### Decisión: el origen (UTM) es propio y no depende del aviso de cookies

Al entrar a la tienda se guarda en `sessionStorage` (`mf_origen`) `utm_source`, `utm_medium`, `utm_campaign` y la página de llegada (solo la ruta, sin consulta ni tokens). Si el enlace no trae UTM pero la visita viene de otra web, se usa su dominio como fuente (`instagram`, `facebook`, `tiktok`, `google`…) con medio `social`, `organic` o `referral`, como hace GA4. Un enlace nuevo con UTM en la misma visita reemplaza al anterior (último toque de la visita).

Por qué no pide consentimiento:

- No es una cookie: no viaja en cada petición y se borra al cerrar la pestaña.
- No se comparte con terceros ni sirve para seguir a nadie entre sitios; describe el enlace, no a la persona.
- Solo llega a nuestro servidor dentro del pedido, cuando la clienta acepta la política de privacidad para comprar, y la política lo explica (sección «Cookies y analítica»).

El backend vuelve a validar todo (`clean_origin`): pasa a minúsculas, quita caracteres de control, recorta (100 caracteres por UTM, 200 la página) y descarta lo que no sea una ruta propia. Un origen inválido nunca impide comprar. Limitación: si alguien llega por Instagram y compra otro día entrando directo, el pedido figura como «Directo»; GA4 (con consentimiento) sí ve esa atribución entre visitas.

## 2. Crear la propiedad GA4 (a nombre de la dueña)

1. Con la cuenta de Google de la tienda (de la dueña, no la del desarrollador) entra a <https://analytics.google.com> → **Administrar** → **Crear** → **Propiedad**.
2. Nombre «Marle Fashion», zona horaria **(GMT-05:00) Lima**, moneda **Sol peruano (PEN)**.
3. Crea un **flujo de datos web** con el dominio definitivo. Copia el **ID de medición** (`G-…`).
4. En el flujo, **Medición mejorada** (rueda dentada):
   - **Desactiva «Cambios de página basados en eventos del historial del navegador».** Es obligatorio: las vistas las mandamos nosotras con la URL limpia; si queda activo, GA4 leería la URL real de `/pedido/<token>`.
   - Desactiva **«Búsqueda en el sitio»** (leería lo escrito en el buscador) e **«Interacciones con formularios»**.
   - Desplazamientos, clics salientes y descargas pueden quedar activos.
5. En el flujo → **Redactar datos**: activa la redacción de correos y de los parámetros `token`, `uid`, `q`, `telefono`, `email` (segunda capa por si algo se escapa).
6. **Administrar → Recopilación de datos**: deja **Google Signals desactivado** y desactiva la recopilación granular de ubicación y dispositivo.
7. **Administrar → Retención de datos**: 2 meses (los informes estándar no se pierden; solo afecta a las exploraciones).
8. No vincules Google Ads mientras no haya campañas pagadas (habría que revisar el consentimiento de anuncios).
9. En `.env.prod`: `NEXT_PUBLIC_GA_ID=G-…` y reconstruye el frontend: `docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --build frontend` (el ID y la CSP se fijan al compilar).
10. `purchase` ya viene marcado como evento clave en GA4.

### Verificar que el consentimiento funciona

1. Ventana de incógnito → abre la tienda → DevTools → **Red**, filtra por `google`. Debe aparecer el aviso y **ninguna** petición a Google.
2. **Rechazar**: sigue sin peticiones; la cookie `mf_consent` vale `v1.a0.…`.
3. **Preferencias de cookies** → marca Analítica → **Guardar**: aparece `gtag/js` y peticiones `collect` a `*.google-analytics.com`; nacen las cookies `_ga`.
4. Navega a un producto y a `/pedido/…`: en las peticiones `collect` el parámetro `dl` debe decir `/pedido/[token]`, nunca el token.
5. Vuelve a **Rechazar**: desaparecen `_ga` y no salen más peticiones.
6. En GA4 → **Informes → Tiempo real** se ven las visitas de prueba. También sirve <https://tagassistant.google.com>.
7. Un pedido de prueba: créalo, apruébalo en el panel y vuelve a su enlace: en Tiempo real aparece `purchase` una sola vez aunque recargues.

## 3. Vincular Google Search Console

1. <https://search.google.com/search-console> con la misma cuenta → **Agregar propiedad** → tipo **Dominio** → agrega el registro TXT en el DNS del dominio (en el registrador; el dominio debe estar a nombre de la dueña).
2. **Sitemaps** → envía `https://tu-dominio.pe/sitemap.xml`.
3. En GA4 → **Administrar → Vinculaciones de productos → Search Console** → vincula la propiedad y el flujo web. Los informes aparecen en GA4 → *Informes → Search Console* (puede que haya que publicarlos desde la Biblioteca).

## 4. Enlaces con UTM (para que «Pedidos por canal» diga algo)

Usa siempre minúsculas y los mismos nombres. Ejemplos:

| Dónde | Enlace |
|---|---|
| Bio de Instagram | `https://tu-dominio.pe/?utm_source=instagram&utm_medium=social&utm_campaign=bio` |
| Historia de Instagram de una campaña | `https://tu-dominio.pe/tienda?utm_source=instagram&utm_medium=social&utm_campaign=black-friday` |
| Estados de WhatsApp | `https://tu-dominio.pe/?utm_source=whatsapp&utm_medium=social&utm_campaign=estados` |
| TikTok | `https://tu-dominio.pe/?utm_source=tiktok&utm_medium=social&utm_campaign=bio` |
| Anuncio pagado (si algún día) | `utm_medium=cpc` |

Herramienta para armarlos: <https://ga-dev-tools.google/campaign-url-builder/>.

## 5. Qué mirar cada semana (15 minutos)

**Panel → Ventas** (últimos 7 y 30 días; es la fuente de verdad):

1. **Ingresos, pedidos pagados y ticket promedio** contra la semana anterior.
2. **De pedido creado a pagado**: si suben los «Esperando pago» o «Expirados», escribe a esas clientas por WhatsApp; si la conversión baja, revisa que los datos de Yape/Plin y cuentas estén bien.
3. **Distritos y departamentos**: dónde se concentran los envíos (sirve para fijar tarifas y pensar en el punto de recojo).
4. **Productos más vendidos**: qué reponer y qué foto o precio revisar en lo que no se mueve.
5. **Canales y campañas**: qué red trae pedidos pagados, no solo visitas.

**GA4** (solo visitantes que aceptaron):

1. *Informes → Adquisición → Adquisición de tráfico*: sesiones por canal.
2. *Informes → Monetización → Compras de comercio electrónico*: productos vistos vs. añadidos a la bolsa (un producto muy visto y poco añadido suele ser precio o foto).
3. *Explorar → Exploración de embudo* con `view_item → add_to_cart → begin_checkout → add_shipping_info → add_payment_info → purchase`: en qué paso se van.
4. *Informes → Tecnología*: celular vs. computadora (casi todo debería ser celular).

**Search Console**: *Rendimiento* (búsquedas con las que aparece la tienda, clics y CTR), *Indexación de páginas* (errores) y *Métricas web principales*.

## 6. Pendientes

- Crear la propiedad GA4 y Search Console con las cuentas de la dueña (dependen del dominio).
- Revisar el texto de cookies de la política de privacidad junto con el resto de textos legales.
- Si se agregan píxeles de anuncios (Meta, Google Ads), hay que sumar una categoría «Publicidad» al aviso, subir la versión de `mf_consent` a `v2` y actualizar la CSP y la política.
- Cuando el pedido tenga ubigeo (fase de envíos), la página Ventas puede agrupar por código INEI en vez de por texto.
