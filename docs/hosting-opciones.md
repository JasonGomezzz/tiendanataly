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

- Va **a nombre de la dueña**: quien figura como titular es quien controla la tienda.
- `.pe` o `.com.pe` en punto.pe: S/ 110 al año con impuestos (tarifa vista el 8 dic 2026). Se lee como tienda peruana.
- `.com` o `.net` en Cloudflare Registrar: precio de costo, unos US$ 10 a 12 al año, y la renovación cuesta lo mismo. Exige usar el DNS de Cloudflare, que ya es parte del plan.
- Con cualquiera de los dos, el DNS se administra en Cloudflare (plan gratuito).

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
