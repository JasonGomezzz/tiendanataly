# Pagos con Culqi y avisos con n8n

> **EN PAUSA (decisión del 27 nov 2026).** Por ahora la tienda cobra solo con **Yape, Plin y transferencia
> (BCP, Interbank)**: la clienta sube su comprobante y la administradora lo aprueba en `/admin` → Pedidos.
> Culqi se retoma después del lanzamiento. Su código y sus tests se conservan, pero queda apagado y oculto.

## Qué hace la pausa

- `CULQI_ENABLED=false` (valor por defecto): la configuración pública nunca devuelve `payments_provider: "culqi"` ni la
  llave pública, así que la tienda no muestra tarjeta en ningún lado. Los endpoints de Culqi (cobro, orden de pago y
  webhook) responden **404**, como si no existieran. Todo esto aplica **aunque** lleguen `PAYMENTS_PROVIDER=culqi` y llaves.
- La app arranca igual y avisa con dos *system checks* (salen en `python manage.py check` y en el log del backend al
  correr `migrate` al arrancar):
  - `payments.W001`: `PAYMENTS_PROVIDER=culqi` con `CULQI_ENABLED` apagado.
  - `payments.W002`: `CULQI_ENABLED` encendido sin `CULQI_PUBLIC_KEY` y `CULQI_SECRET_KEY`.
- Frontend: los dominios de Culqi solo entran a la CSP si el build se hace con `NEXT_PUBLIC_CARD_PAYMENTS=true`
  (argumento de build en `frontend/Dockerfile.prod` y `docker-compose.prod.yml`; por defecto `false`).
- Los tests de Culqi (`backend/tests/test_culqi_and_preorder.py`) encienden el interruptor y siguen corriendo; los de
  la pausa están en `test_culqi_en_pausa.py`.

¿Por qué un interruptor aparte y no solo `PAYMENTS_PROVIDER`? Porque un `.env.prod` viejo con `PAYMENTS_PROVIDER=culqi`
y llaves de prueba encendería la tarjeta sin querer. Con `CULQI_ENABLED` encenderla es una decisión explícita, y si los
dos valores no cuadran el backend lo avisa al arrancar.

## Cómo reactivarlo (después del lanzamiento)

1. Cuenta de Culqi a nombre de la dueña, aprobada, y los puntos **no verificados** de abajo validados en sandbox.
2. En `.env.prod`: `CULQI_ENABLED=true`, `PAYMENTS_PROVIDER=culqi`, `CULQI_PUBLIC_KEY`, `CULQI_SECRET_KEY` y
   `CULQI_WEBHOOK_SECRET` (y `CULQI_WEBHOOK_BASIC_USER`/`_PASSWORD` si activas autenticación en el webhook).
3. En el mismo `.env.prod`: `NEXT_PUBLIC_CARD_PAYMENTS=true` y **recompilar el frontend**, porque la CSP se fija al compilar:
   `docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --build frontend backend`.
   Los dos interruptores van juntos: sin el del frontend, el navegador bloquea el script de Culqi.
4. `docker compose -f docker-compose.prod.yml --env-file .env.prod exec backend python manage.py check` sin avisos `payments.W00x`, y
   `/api/v1/store-settings/public/` devuelve `"payments_provider": "culqi"`.
5. Registrar el webhook (ver abajo) y probar un cargo, un rechazo y un reintento.
6. Actualizar los textos: en términos, quitar «por ahora no aceptamos pagos con tarjeta» y agregar la tarjeta a los
   medios de pago; en privacidad, decir que el pago con tarjeta lo procesa Culqi y que nunca recibimos ni guardamos los
   datos de la tarjeta. Configurar la comisión real en `/admin` → Ajustes y recalcular precios.

Para volver a pausarlo basta `CULQI_ENABLED=false` (y `NEXT_PUBLIC_CARD_PAYMENTS=false` en el siguiente build).

## Cómo funciona cuando está activo

Culqi se ofrece solo con `CULQI_ENABLED=true`, `PAYMENTS_PROVIDER=culqi` **y** ambas llaves configuradas; si falta
algo, la tienda sigue ofreciendo Yape, Plin y transferencia.

## Qué se verificó en la documentación oficial de Culqi

Fuente: <https://docs.culqi.com> (consultada durante el desarrollo).

- Llaves pública y secreta desde CulqiPanel → Desarrollo → API Keys; llaves de integración (`pk_test_`, `sk_test_`) para pruebas.
- Culqi Checkout entrega un token (`Culqi.token.id`) que el navegador envía al backend; el cargo se crea desde el servidor con ese token en `source_id`.
- Script de Checkout v4: `https://checkout.culqi.com/js/v4`. **La documentación avisa que v4 dejará de estar disponible pronto** y recomienda migrar a *Checkout Custom*. Hay que planificar esa migración (afecta solo `frontend/src/components/CulqiPay.tsx`).
- Órdenes de pago (billeteras, PagoEfectivo, Cuotéalo): se crean con `confirm: false` y **el webhook es obligatorio**, evento `order.status.changed` (pagada o expirada).
- Webhooks se registran en CulqiPanel → Eventos → Webhooks → Añadir. Eventos de cargos, órdenes, devoluciones, etc.
- Tarjetas de prueba (solo ambiente de integración): venta exitosa Visa `4111 1111 1111 1111` 09/30 CVV 123; error de fondos `4000 0400 0000 0008` 03/30 CVV 295; Yape de prueba: celular `900 000 001` con cualquier código de 6 dígitos.

## Qué NO se pudo verificar (confirmar con llaves de sandbox)

La documentación técnica de la API no cargó en el entorno de desarrollo, por lo que estos puntos están implementados según la convención de Culqi pero **sin comprobar**:

1. **URL base** de la API: `CULQI_API_BASE=https://api.culqi.com/v2`.
2. **Unidad del monto**: se envía en **céntimos** (S/ 180.50 → `18050`), también en `Culqi.settings({ amount })`.
3. **Nombres de campos** del cargo (`amount`, `currency_code`, `email`, `source_id`, `description`, `metadata`) y de la orden (`order_number`, `client_details`, `expiration_date`, `confirm`), y el resultado exitoso `outcome.type == "venta_exitosa"`.
4. **Autenticación y formato de los webhooks**: no se encontró cómo se firman. El diseño no depende de eso (ver abajo).
5. Estados de orden (`paid`, `expired`…) y si `data` llega como texto JSON u objeto (se aceptan ambos).

Todo está concentrado en `backend/apps/payments/providers/culqi_client.py`, `culqi.py` y `webhooks.py`. Cómo validarlo:
1. Poner `CULQI_ENABLED=true`, `PAYMENTS_PROVIDER=culqi` y las llaves `sk_test_`/`pk_test_` en `.env`.
2. Hacer un pedido y pagar con la tarjeta de prueba; verificar que el pedido pase a `PAGADO`.
3. Probar tarjeta con error de fondos y confirmar que el pedido queda pendiente.
4. Registrar el webhook (ver abajo) y revisar `Eventos de pago` en el admin.

## Modelo de seguridad

- La clave secreta (`CULQI_SECRET_KEY`) solo existe en el backend; a la API pública solo llega la llave pública.
- El servidor nunca recibe datos de tarjeta (SAQ-A): solo el token. El payload guardado se limpia (sin `source`, tarjetas ni metadatos).
- El **monto lo calcula el servidor** a partir del pedido; el que mande el cliente se ignora.
- **Idempotencia**: cada intento lleva `idempotency_key` (única en base de datos); reintentar no vuelve a cobrar. Los eventos de webhook se guardan una vez (`proveedor + id`), reprocesarlos no duplica nada.
- **Webhook**: URL con secreto `…/api/v1/webhooks/culqi/<CULQI_WEBHOOK_SECRET>/` (y Basic Auth opcional si se activa "autenticación" al registrarlo). Aun así **no se confía en el cuerpo**: se consulta a Culqi el cargo/orden real, se compara monto y moneda, y solo entonces se aprueba. Un evento falso no aprueba nada. Si Culqi no responde, el endpoint contesta 503 y Culqi reintenta.
- Un pago aprobado cuando la reserva ya venció intenta reservar de nuevo; si ya no hay stock queda `requiere_revision` (reembolso manual).

## Registrar el webhook

CulqiPanel → Eventos → Webhooks → Añadir, URL: `https://TU-DOMINIO/api/v1/webhooks/culqi/<CULQI_WEBHOOK_SECRET>/`, eventos `charge.creation.succeeded` y `order.status.changed`.

## Comisiones

Aproximadamente 3.3 % a 4.2 % + IGV según tarjeta y pasarela (confirmar con el contrato). Se configura en el admin → Configuración de la tienda → *Comisión de pasarela*; la calculadora de precio la incorpora (`apps/pricing`).

## Pedidos por encargo

`Product.tipo_venta = por_encargo`: el checkout cobra el **adelanto** (`% de adelanto` en la configuración) y guarda el saldo. El pedido pasa a `PAGADO` con el adelanto. Cuando llega a Lima (`EN_LIMA`) la clienta ve "Falta pagar tu saldo" en su seguimiento y paga el resto (Yape, Plin o transferencia; tarjeta solo cuando Culqi esté activo). No se mezclan productos en stock con productos por encargo en un mismo pedido.

## Avisos por WhatsApp con n8n

Cada cambio importante escribe un evento en la tabla `WebhookOutbox` (patrón outbox, misma transacción) y una tarea de Celery los entrega a `N8N_WEBHOOK_URL` con firma HMAC-SHA256 en el encabezado `X-Signature` (clave `N8N_WEBHOOK_SECRET`), con reintentos.

| Evento | Cuándo | Datos |
|---|---|---|
| `order.created` | se crea un pedido | `pedido`, `token`, `total`, `tipo_venta` |
| `order.status_changed` | cambia el estado | `pedido`, `token`, `anterior`, `nuevo`, `cliente`, `telefono`, `total`, `tipo_venta`, `saldo_pendiente` |
| `payment.proof_uploaded` | la clienta sube un comprobante de Yape, Plin o transferencia | `pedido`, `pago`, `monto` |
| `payment.rejected` | la administradora rechaza un comprobante (para avisar a la clienta por WhatsApp que vuelva a subirlo) | `pedido`, `pago`, `monto`, `motivo` |

Flujo sugerido en n8n: Webhook → verificar HMAC → Switch por `evento` → enviar WhatsApp (Cloud API de Meta o proveedor) con el enlace `https://TU-DOMINIO/pedido/<token>`. Mientras `N8N_WEBHOOK_URL` esté vacío no se envía nada.
