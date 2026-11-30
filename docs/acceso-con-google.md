# Cuentas sin correo y «Continuar con Google»

Dos cosas que van juntas: registrarse nunca falla porque falte el correo SMTP, y las clientas pueden crear su cuenta o entrar con Google. Las dos son opcionales: sin configurar nada, la tienda vende igual (la compra como invitada no cambia).

## 1. Registro cuando no hay correo

Con `ACCOUNT_EMAIL_VERIFICATION=true` (por defecto) una cuenta nueva solo sirve después de abrir el enlace que llega por correo. Si el correo no está configurado, nadie podría terminar el registro, así que:

- **«Correo configurado»** = backend SMTP con `EMAIL_HOST` (producción). En desarrollo la consola cuenta como configurado (el correo sale en `docker compose logs backend`).
- Al arrancar (`migrate`, `runserver`, `manage.py check`) aparece el aviso **`accounts.W001`** si la verificación está activa y no hay correo. Es un aviso: la tienda arranca igual.
- `GET /api/v1/store-settings/public/` devuelve `registro_con_correo: false`, y `/cuenta` oculta el formulario de registro: deja el ingreso con contraseña, un recuadro para **comprar sin cuenta** y, si está activo, el botón de Google.
- Si igual llega un `POST /api/v1/auth/register/`, responde **403** con `registro_no_disponible: true` y un mensaje claro, sin crear cuenta, perfil ni consentimientos. Nunca 503 por esta causa.
- Si el correo sí está configurado pero falla justo al enviar, el registro se deshace (no queda una cuenta a medias) y `/cuenta` lo explica sin códigos de error, ofreciendo comprar sin cuenta.

Cuando configures SMTP (`docs/despliegue.md`, «Correo con el dominio propio») el registro vuelve solo, sin tocar nada más.

## 2. «Continuar con Google»: cómo funciona

1. `/cuenta` pide a Django un **nonce** (`GET /api/v1/auth/google/nonce/`), que queda en la sesión de ese navegador.
2. Se carga **Google Identity Services** (solo en `/cuenta`) con el botón oficial en ventana emergente. Sin One Tap ni ingreso automático.
3. La clienta elige su cuenta; el navegador recibe un **ID token** (JWT firmado por Google) y lo manda una vez a `POST /api/v1/auth/google/`. No se guarda en `localStorage` ni en cookies.
4. Django lo verifica todo (`apps/accounts/google.py`) con la librería oficial `google-auth`: **firma** con los certificados públicos de Google (en caché el tiempo que Google indica), **`aud`** = nuestro client id, **`iss`** de Google, **`exp`/`iat`**, **`email_verified`** y el **nonce** de la sesión. No se cree ningún dato del navegador sin verificar.
5. Con el token válido:
   - **Cuenta del panel (`is_staff` o superusuario): nunca entra con Google.** Sigue con contraseña y 2FA. Responde el mismo error genérico que un token malo, deja una línea en el log y un registro en *Auditoría*.
   - **Cuenta ya unida a esa cuenta de Google** (campo `google_sub`): entra, aunque haya cambiado su correo en Google.
   - **Clienta existente con ese correo**: entra, se une a su cuenta de Google y su correo queda verificado, **si Google es dueño del correo** (Gmail o Google Workspace). Si no (por ejemplo, una cuenta de Google creada con un Hotmail), responde 409 y le pide ingresar con su contraseña: ese correo pudo cambiar de dueño después de que Google lo verificó.
   - **No existe**: antes de crearla se exigen las casillas de **privacidad y términos** (como en el registro; novedades es opcional) y se guardan los consentimientos con la IP. Se crea la cuenta sin contraseña utilizable, con `email_verificado=True`, el nombre de Google y su perfil de clienta (el celular se pide al comprar). Si algún día quiere una contraseña, la elige con «¿Olvidaste tu contraseña?» (necesita SMTP).
6. `login()` regenera la sesión y el token CSRF; el nonce se borra, así que el mismo token no vuelve a servir.

Protecciones: CSRF como el resto de la API, límite por IP `THROTTLE_GOOGLE_LOGIN` (10/min por defecto), nonce por sesión, certificados de Google con tiempo límite de 5 s (si Google no responde: 503 con «No pudimos conectar con Google…», sin crear nada) y, si llega un token con una llave desconocida, se vuelven a pedir los certificados como máximo una vez por minuto. Eliminar la cuenta borra también `google_sub`.

Qué recibimos de Google: nombre, correo, si está verificado y el identificador de la cuenta (`sub`). Para qué: crear la cuenta o entrar, y reconocerla la próxima vez. A Google no le mandamos nada nuestro (solo descargamos sus certificados públicos). Está explicado en `/privacidad` («Servicios de terceros»).

## 3. Crear el cliente OAuth en Google Cloud

Hazlo con la cuenta de Google de la dueña (no con una cuenta personal tuya). No cuesta nada.

1. Entra a <https://console.cloud.google.com/>, crea un proyecto (por ejemplo «Marle Fashion») y ábrelo.
2. **Google Auth Platform** (antes «APIs y servicios → Pantalla de consentimiento de OAuth»):
   - *Branding*: nombre de la app «Marle Fashion», correo de asistencia de la tienda, **dominio autorizado** `tu-dominio.pe`, enlace a la política de privacidad `https://tu-dominio.pe/privacidad` y a los términos `https://tu-dominio.pe/terminos`. El logo es opcional; si lo subes, Google puede pedir verificar la marca antes de mostrarlo.
   - *Audience*: tipo **Externo** y **publica la app** («En producción»). En modo «Prueba» solo entran los usuarios de prueba que agregues.
   - *Data access*: no agregues permisos. El botón solo usa `openid`, `email` y `profile`, que no requieren verificación.
3. *Clients* (antes «Credenciales») → **Crear cliente** → tipo **Aplicación web**:
   - **Orígenes de JavaScript autorizados**: `https://tu-dominio.pe` (y `https://staging.tu-dominio.pe` si usas el mismo cliente en staging). Para probar en tu Mac: `http://localhost` **y** `http://localhost:3000` (Google pide los dos).
   - **URIs de redireccionamiento autorizados**: ninguno (la ventana emergente no los usa).
   - Recomendado: un cliente para producción y otro para staging/local, así el de producción solo acepta el dominio real.
4. Copia el **ID de cliente** (termina en `.apps.googleusercontent.com`). Es público. El **secreto del cliente no se usa en ninguna parte**: no lo copies a `.env.prod` ni al frontend.
5. En `.env.prod`, el mismo ID en las dos variables:
   ```bash
   GOOGLE_OAUTH_CLIENT_ID=1234567890-abc.apps.googleusercontent.com
   NEXT_PUBLIC_GOOGLE_CLIENT_ID=1234567890-abc.apps.googleusercontent.com
   ```
   La del frontend se fija **al compilar** (también la CSP): `docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --build`.

## 4. Comprobar que quedó bien

- `$P exec backend python manage.py check`: sin `accounts.W002` (aparece si el ID no termina en `.apps.googleusercontent.com`, por ejemplo si se pegó el secreto).
- `curl -s https://tu-dominio.pe/api/v1/store-settings/public/` → `"acceso_google": true`.
- `curl -sI https://tu-dominio.pe/cuenta | grep -i content-security-policy` → incluye `https://accounts.google.com/gsi/client` en `script-src` y `https://accounts.google.com/gsi/` en `frame-src` y `connect-src`.
- En `/cuenta`, con una cuenta de Gmail de prueba: «Continuar con Google» → la ventana de Google → si es nueva, marcar las casillas → queda dentro con su nombre. Cerrar sesión y volver a entrar con Google: entra sin pedir casillas.
- Con el correo de una cuenta del panel: debe responder el error genérico y quedar el registro en `/admin` → *Auditoría*.
- Si alguna vez se agrega `Cross-Origin-Opener-Policy`, debe ser `same-origin-allow-popups` (con `same-origin` la ventana de Google no puede responder). No bloquees `identity-credentials-get` en `Permissions-Policy` (Chrome usa FedCM para este botón).

## 5. Apagarlo

Deja vacías `GOOGLE_OAUTH_CLIENT_ID` y `NEXT_PUBLIC_GOOGLE_CLIENT_ID` y vuelve a compilar. El botón desaparece, sus endpoints responden 404 y la CSP deja de permitir Google. Las clientas que se crearon con Google pueden entrar eligiendo una contraseña con «¿Olvidaste tu contraseña?» (requiere SMTP).
