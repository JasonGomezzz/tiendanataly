# Pruebas

Qué se prueba, cómo correrlo y qué falta todavía.

## Lo que corre solo en cada PR (CI)

| Qué | Cómo correrlo en local |
|---|---|
| **Backend: unas 650 pruebas** de pytest. Cubren catálogo y precios, stock y reservas (con dos compras a la vez en PostgreSQL), checkout, pagos y comprobantes, permisos de Administradora y Staff, admin con 2FA, cuentas y correos, fotos sin metadatos, envíos por ubigeo, retención de datos y libro de reclamaciones | `docker compose run --rm backend pytest` |
| Migraciones al día | `docker compose run --rm backend python manage.py makemigrations --check --dry-run` |
| Frontend: tipos (TypeScript) y compilación de producción | `cd frontend && npm run lint && npm run build` |
| Dependencias con fallas conocidas | `pip-audit` y `npm audit` (los corre la CI) |
| Secretos en el repo | gitleaks (lo corre la CI) |
| Caddy: IP real con y sin Cloudflare, cabeceras internas borradas | `sh scripts/probar-caddy.sh` |

## A mano, antes de salir (`docs/checklist-salida.md`)

- **Lighthouse en móvil**, en el ensayo y en producción: la meta es que la foto principal cargue (LCP) en menos de 2,5 s y que el CLS quede bajo 0,1.
- **Una compra de punta a punta:** carrito, checkout, captura del pago, aprobación en el panel, stock que baja y comprobante que no se ve desde fuera.
- **El visor de fotos y el carrusel**, en un celular real.

## Prueba de carga

`scripts/prueba-carga.py` simula varias clientas navegando a la vez: inicio, tienda, una ficha, su foto principal y la API de esa ficha. Usa solo la biblioteca estándar de Python y solo pide páginas con GET: no crea pedidos, cuentas ni carritos.

```bash
python3 scripts/prueba-carga.py https://tu-dominio.com --clientas 10 --segundos 60
PRUEBA_AUTH=usuario:clave python3 scripts/prueba-carga.py https://ensayo...   # sitio con contraseña
```

Muestra los pedidos por segundo y los tiempos p50, p95 y p99 de cada tipo de página. El p95 es lo que tarda el 95 % de los pedidos.

Cómo leerlo:
- **Un 429** es el límite anti-abuso de la tienda. Desde una sola IP aparece mucho antes que con clientas reales, cada una con su propia IP, así que no es una falla.
- **Un 5xx o «sin respuesta»** sí es un problema: el script termina con código 1.
- **Usa poca carga:** prueba primero con 5 o 10 clientas y súbelas de a poco. El servidor de 2 GB también atiende a las clientas de verdad.
- **Mira la memoria y el CPU** desde el servidor mientras corre: `docker stats --no-stream`.

Resultados en el ensayo (10 dic 2026, desde Lima, con la contraseña del ensayo):

| Clientas a la vez | Pedidos por segundo | p95 inicio | p95 tienda | p95 ficha | p95 foto | Errores 5xx |
|---|---|---|---|---|---|---|
| 10 durante 60 s | 81 | 0,15 s | 0,25 s | 0,28 s | 0,16 s | 0 |
| 30 durante 60 s | 146 | 0,30 s | 0,75 s | 0,24 s | 0,47 s | 0 |

- Cada clienta virtual pide la página siguiente apenas recibe la anterior. Por eso 30 de ellas equivalen a cientos de personas reales, que se quedan mirando cada página.
- La mitad de cada tiempo (unos 0,09 s) es la distancia de Lima a São Paulo.
- Con 30, el contenedor de Next llegó a 118 % de CPU (de 200 %) y el backend a 56 %. Quedaron 555 MB de memoria libres y todos los contenedores siguieron sanos.
- La API respondió 429 a casi todo: es el límite anti-abuso por IP, como se explica arriba.
- Las fotos ya estaban convertidas de antemano (`calentar_fotos`: 88 fotos y 880 versiones en 6 minutos la primera vez, 1 s las siguientes).
- **Ojo con el CPU:** Lightsail da CPU «a ráfagas». Una carga así durante horas gastaría el crédito de ráfaga y el servidor bajaría de velocidad. En la consola de Lightsail se ve en *Métricas → CPU*.

## Lo que falta

- **Pruebas de interfaz automáticas** (Playwright): comprar como invitada, subir la captura, el visor de fotos y crear una cuenta, en un navegador de verdad. Hoy el frontend solo se revisa con TypeScript y la compilación, y estos recorridos se prueban a mano. Agregarlas implica instalar Playwright y sus navegadores en la CI.
