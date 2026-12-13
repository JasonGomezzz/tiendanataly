# Dónde alojar la tienda

**Decisión (8 dic 2026): AWS Lightsail São Paulo de 2 GB, con todo dentro, y el DNS del dominio en Cloudflare (gratis).** Guía paso a paso en [despliegue.md](despliegue.md), sección 8.

## Qué necesita la tienda

| Parte | Qué necesita |
|---|---|
| Frontend (Next.js) | Node siempre encendido, ISR y optimizador de imágenes |
| Backend (Django) | Proceso permanente con Python, PostgreSQL, Redis, **worker y beat de Celery** (expiran reservas de stock, limpieza diaria de datos, eventos), disco para fotos y comprobantes |
| Todo junto | Docker y Docker Compose (`docker-compose.prod.yml`), Caddy en los puertos 80 y 443 |

Por eso hace falta un **servidor propio (VPS) con acceso root y Docker**. Un hosting compartido o un servicio solo para frontend no alcanza: el backend no tendría dónde correr.

## Opciones revisadas (diciembre 2026)

| Opción | ¿Corre la tienda? | Comentario |
|---|---|---|
| **AWS Lightsail 2 GB São Paulo** | **Sí** | US$ 12 al mes (más IGV), precio fijo con tope mensual, región más cercana a Lima, sin contrato. **Elegida.** |
| AWS Lightsail 4 GB São Paulo | Sí | US$ 24 al mes. Mismos 2 vCPU que el de 2 GB; solo hace falta si la tienda crece o si se compila en el servidor. |
| SmarterASP.NET | **No** | Hosting compartido en **Windows (IIS)** para ASP.NET, PHP y Node.js. No ofrece Python/Django, Docker, Celery, Redis ni acceso root, y sus centros de datos están en EE. UU. y Europa. Sirve para proyectos .NET, no para esta pila. |
| GoDaddy (hosting compartido) | **No** | cPanel pensado para PHP y WordPress. |
| GoDaddy VPS | Sí | Acceso root, pero el precio bajo es de promoción con contrato largo y la renovación sube mucho; sin región en Sudamérica. |
| Hostinger VPS (KVM 2, São Paulo) | Sí | Más RAM por menos dinero, pero el precio bajo exige pagar 24 meses por adelantado y la renovación sube. Alternativa válida si se quiere pagar por adelantado. |
| Cloudflare Pages / Workers | **No** | Para sitios estáticos y funciones; no ejecutan Django con Celery y PostgreSQL. Cloudflare sí se usa, pero **delante** del servidor (DNS, y si se quiere proxy y caché): ver [despliegue.md](despliegue.md), «Cloudflare delante». |
| Vercel | Solo el frontend | El plan gratuito (Hobby) es solo para uso no comercial; Pro cuesta US$ 20 al mes **más** el servidor del backend. Ver abajo. |
| Render, Railway | Parcial | Habría que separar servicios; la base gratuita de Render caduca a los 30 días. Sin ventaja para esta pila. |

Precios de referencia vistos en diciembre 2026; confírmalos en la página del proveedor antes de comprar.

## Base de datos y archivos

**Dentro del servidor** (PostgreSQL del compose, fotos y comprobantes en volúmenes de Docker), con respaldo diario cifrado **fuera** del servidor ([respaldos.md](respaldos.md)). 60 GB de disco sobran para el catálogo.

La copia externa de los respaldos va a **Cloudflare R2**, cifrada (10 GB al mes gratis; revisa el plan vigente).

Supabase (PostgreSQL administrado y almacenamiento de archivos) **quedó descartado el 8 dic 2026**: el plan gratuito no sirve para una tienda (se pausa tras una semana con poca actividad y no trae respaldos automáticos) y el Pro (US$ 25 al mes) costaría más que el servidor. Si la tienda crece, el código acepta una base PostgreSQL gestionada (`DATABASE_URL`) y un almacenamiento S3 compatible (`MEDIA_STORAGE=s3`).

## Dominio

**Decisión: `natalyimport.com`.** La extensión `.com` se decidió el 9 dic 2026 y la dueña eligió el nombre el 11 dic 2026. La marca de la tienda es Naty’s (12 dic 2026, ver [marca.md](marca.md)); el dominio se queda en `natalyimport.com`. Ese día estaba libre: el registro oficial de `.com` (Verisign) respondía «No match». Cualquiera puede comprarlo antes, así que conviene no esperar.

- Va en la cuenta de Cloudflare **del desarrollador** y a su nombre, porque él mantiene la tienda; la dueña paga el dominio (decisión del 12 dic 2026). Quien figura como titular y quien entra a esa cuenta controla la tienda: si algún día la dueña quiere el control, se le pasa el dominio a una cuenta suya. Conviene dejarlo por escrito en el acuerdo con ella (quién es titular, quién paga la renovación y que se le pasa si lo pide).
- Se compra en **Cloudflare Registrar**, a precio de costo: unos US$ 10 a 12 al año, y la renovación cuesta lo mismo (otros registradores suben el precio al renovar). Se paga con tarjeta; no sale de los créditos de AWS, que solo pagan servicios de AWS.
- Cloudflare Registrar exige usar el DNS de Cloudflare, que ya es parte del plan y es gratis.
- Descartado: `.pe` o `.com.pe` en punto.pe (S/ 110 al año con impuestos; Cloudflare Registrar no los vende).

### Al comprarlo (y revisarlo una vez al año)

1. **2FA en la cuenta de Cloudflare del desarrollador** (*My Profile* → *Authentication*), con una app de códigos o una llave de seguridad. Los códigos de respaldo se guardan **fuera** del celular (impresos o en un gestor de contraseñas): si pierde el celular sin ellos, nadie puede entrar a la cuenta. Quien entra a esa cuenta puede cambiar el DNS y mandar la tienda a otro servidor.
2. **Que la dueña pueda ver el dominio sin depender de nadie (opcional):** *Manage Account* → *Members* → invitar su correo con el rol **Administrator Read Only**: ve el dominio, su vencimiento y el DNS, pero no puede cambiar nada. El desarrollador sigue como único **Super Administrator**, el rol que maneja miembros y pagos. Nunca se comparte la clave de la cuenta.
3. **Correo de verificación de ICANN:** después de la compra llega un correo para confirmar los datos del titular. Si no se confirma en 15 días, el dominio se suspende y la tienda deja de abrir.
4. **Datos del titular ocultos (WHOIS):** Cloudflare los oculta gratis y por defecto. Para comprobarlo, busca el dominio en <https://lookup.icann.org>: no debe salir el nombre, el teléfono ni el correo del titular.
5. **Bloqueo contra transferencias (*registrar lock*):** viene activado; se deja así. Solo se quita para mudar el dominio a otro registrador.
6. **Renovación automática:** la documentación de Cloudflare no es clara sobre si viene prendida, así que se revisa a mano en la página del dominio (*Domain Registration*) y se deja **activada**, con una tarjeta vigente del titular (la dueña le devuelve el monto cada año). Si el dominio vence, la tienda deja de abrir y, pasado el plazo de gracia, otra persona puede comprar el nombre.

## ¿La tienda tiene HTTPS (candado y cifrado)?

Sí, siempre y gratis, con cualquiera de los dos modos de Cloudflare ([despliegue.md](despliegue.md), «Cloudflare delante»):

- **Nube gris** (con la que se lanza): Caddy saca el certificado en el servidor (Let's Encrypt) y lo renueva solo. El cifrado va del navegador de la clienta hasta el servidor; Cloudflare no ve el tráfico.
- **Nube naranja** (opcional): hay dos tramos cifrados, navegador → Cloudflare (certificado de Cloudflare) y Cloudflare → servidor (el de Caddy), con SSL/TLS en **Full (strict)**, nunca *Flexible*. En el medio Cloudflare descifra el tráfico para poder filtrar bots y guardar copias, y lo vuelve a cifrar.
- En los dos casos `http://` pasa a `https://` y Caddy agrega HSTS: el navegador recuerda durante un año que la tienda solo abre por HTTPS.

## Si algún día se quiere Vercel para el frontend

Solo conviene si se quiere el CDN de Vercel o sus despliegues automáticos. Implica:

1. **Plan de pago.** El plan gratuito (Hobby) de Vercel es solo para uso personal y no comercial; una tienda que cobra no cumple. El plan Pro cuesta US$ 20 al mes (precio publicado en [vercel.com/pricing](https://vercel.com/pricing); condiciones en [vercel.com/docs/plans](https://vercel.com/docs/plans)). Ese costo se suma al del servidor del backend.
2. **Backend aparte**, con la misma pila (Django + PostgreSQL + Redis + worker + beat) en el servidor. Es el 100 % de la complejidad operativa actual, más Vercel.
3. **Configuración que hay que revisar** (no está probada en Vercel):
   - `API_INTERNAL_URL` debe apuntar a la URL pública del backend; las reescrituras de `/api/v1` y `/media` del frontend la usan, y así las cookies de sesión siguen siendo del mismo sitio.
   - Django llama a `/api/revalidate` en `FRONTEND_URL` con el secreto `REVALIDATE_SECRET`: `FRONTEND_URL` debe ser el dominio público del frontend en Vercel, con el mismo secreto en ambos lados.
   - `CORS_ALLOWED_ORIGINS`, `CSRF_TRUSTED_ORIGINS` y `DJANGO_ALLOWED_HOSTS` del backend deben incluir el dominio del frontend y el del backend.
   - Las fotos se siguen sirviendo desde el backend; el optimizador de imágenes de Vercel tiene su propia cuota.
   - La IP real de las visitantes en el SSR (`INTERNAL_API_SECRET`) está pensada para Next y Django en la misma red interna: habría que revisarla.
