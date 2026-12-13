# Direcciones y envío: tarifas por ubigeo y Google Maps

Dos piezas independientes:

1. **Tarifas de envío por ubigeo** (construido, falta cargar las tarifas reales): la clienta elige departamento, provincia y distrito, y la tienda le muestra las opciones de envío con costo y plazo. El costo lo calcula siempre el servidor.
2. **Google Maps** (construido, falta activarlo con llaves): mapa del punto de recojo y sugerencias de dirección.

## 1. Envíos cotizados por ubigeo

En Perú se cotiza por **distrito**, no por código postal: casi nadie sabe su código postal y los couriers (Shalom, Olva y similares) publican sus tarifas por destino. Cada distrito tiene un **ubigeo** del INEI de 6 dígitos: 2 de departamento + 2 de provincia + 2 de distrito. Ejemplos: `15` Lima (departamento), `1501` Lima (provincia, es decir, Lima Metropolitana), `150122` Miraflores, `0701` Callao, `04` Arequipa.

### Qué ve la clienta

| Paso del checkout | Qué pasa |
|---|---|
| Elige «Envío a tu dirección» o un punto de recojo | El recojo se ofrece siempre (si hay una tarifa de recojo activa) y usa el punto de recojo de Ajustes con su mapa, como antes. |
| Elige departamento → provincia → distrito | Tres listas con búsqueda (sin importar tildes), manejables con teclado. Si usa las sugerencias de Google y el lugar coincide sin dudas con un distrito, las listas se llenan solas. |
| Ve las opciones de envío | Método, courier, costo y plazo en días hábiles («Llega en aprox. 3 días hábiles»), la más barata primero. Si una tarifa tiene «envío gratis desde», se le avisa. |
| Su distrito no tiene tarifa | Mensaje claro: «Todavía no tenemos envío a … Puedes elegir recojo o escribirnos por WhatsApp para coordinar», con el enlace a WhatsApp. |

El pedido guarda el **ubigeo**, la dirección con los nombres oficiales del distrito y una copia de la tarifa usada (nombre, courier, plazo, peso facturable). Si después se cambia la tarifa, el pedido conserva lo que se cobró.

### Cómo se elige la tarifa

Cada tarifa tiene un **alcance**: un prefijo de ubigeo de 2, 4 o 6 dígitos, o vacío para todo el Perú.

1. **Gana la más específica**: distrito > provincia > departamento > todo el Perú. Si hay una tarifa para Lima Metropolitana (`1501`, S/ 10) y otra para Miraflores (`150122`, S/ 8), Miraflores paga S/ 8 y San Borja paga S/ 10.
2. Se compara **por método y courier**: Shalom y Olva para Arequipa (`04`) aparecen las dos y la clienta elige.
3. **Entre métodos también gana el más específico**: con delivery para `1501` y courier para todo el Perú, a una clienta de Miraflores solo se le ofrece el delivery; a una de Huaral (`1506`), el courier. Para ofrecer ambos en un lugar, se crean con el mismo alcance.
4. Si hay dos tarifas activas iguales (mismo alcance, método y courier), el panel no deja guardar la segunda.

### Cuánto cuesta un envío

- **Peso facturable** de cada producto = el mayor entre su peso real y su peso volumétrico (`largo × ancho × alto ÷ divisor`, en cm). El divisor se configura en `/admin` → Ajustes → *Envíos* (5000 por defecto, el que usan casi todos los couriers). Se suma por unidad: si van varias cosas en una caja, es una cota alta.
- Si una variante no tiene peso cargado se usa el **peso por defecto** de Ajustes (500 g de inicio) y el pedido queda marcado «peso estimado» en el panel. El peso y las medidas se cargan en `/admin` → Productos → *Medidas* de cada variante (producto ya empacado).
- **Costo** = costo base (incluye hasta X kg) + cada kg adicional **o fracción** × costo por kg adicional. Ejemplo: base S/ 12 hasta 1 kg y S/ 4 por kg adicional; 3,6 kg facturables → S/ 12 + 3 × S/ 4 = S/ 24.
- **Envío gratis desde S/ N** (opcional por tarifa): se compara con el total de productos ya con las ofertas aplicadas.
- **Pago en destino** (opcional por tarifa, para un courier como Shalom): la tienda no cobra el envío y la clienta lo paga al recoger en la agencia. En la tienda se ve «Pagas al recoger», no «Gratis», y el mensaje de WhatsApp del pedido lo dice.
- El navegador nunca manda un costo: el checkout vuelve a cotizar en el servidor con las tarifas vigentes y rechaza una tarifa que no corresponde al distrito.

### Cargar el tarifario del courier (Shalom, Olva u otro)

En `/admin` → **Envíos** (solo la Administradora; el Staff no ve ni edita tarifas):

1. **Descargar CSV** baja todas las tarifas actuales. Ábrelo en Excel o Google Sheets.
2. Agrega una fila por destino del tarifario del courier. Columnas:

| Columna | Qué va | Ejemplo |
|---|---|---|
| `id` | Déjalo como está para editar esa tarifa; vacío para una nueva | `12` |
| `alcance` | Ubigeo de 2, 4 o 6 dígitos; vacío = todo el Perú. Si Excel le quita el cero inicial (`4` en vez de `04`), la tienda lo recupera | `04` |
| `lugar` | Solo informativo (se ignora al subir) | `Arequipa` |
| `metodo` | `delivery_lima`, `courier_provincia` o `recojo` (también vale `delivery` o `courier`) | `courier_provincia` |
| `courier` | Nombre del courier | `Shalom` |
| `nombre` | Lo que ve la clienta | `Shalom (recojo en agencia)` |
| `costo_base` | En soles; acepta `12.50` o `12,50` | `12.50` |
| `incluye_kg` | Kilos que cubre el costo base | `1` |
| `costo_kg_adicional` | Soles por cada kg adicional o fracción | `3.50` |
| `plazo_dias` | Días hábiles (opcional) | `3` |
| `gratis_desde` | Monto de compra para envío gratis (opcional) | `250` |
| `activa` | `si` o `no` | `si` |
| `instrucciones` | Texto opcional para la clienta | `Recoges con tu DNI en la agencia` |

3. **Subir CSV**. Sin `id`, una fila actualiza la tarifa con el mismo alcance, método y courier (o el mismo nombre si es recojo); si no existe, la crea. Si **una sola fila** tiene un error, **no se guarda nada** y el panel lista cada error con su número de fila («Fila 4, costo_base: …»). Acepta separador coma o punto y coma, y archivos guardados como «CSV UTF-8» o el CSV común de Excel.
4. Para dejar de ofrecer una tarifa, ponle `activa = no` (o desactívala en el panel). Una tarifa que ya se usó en pedidos no se puede borrar, solo desactivar, para no perder el historial.

Sugerencia para empezar: una tarifa de delivery para `1501` (y otra para `0701` si reparte en el Callao), una por departamento para cada courier (`01` a `25`) y, si el courier cobra distinto en ciudades principales, una por provincia o distrito que la reemplace.

### Ubigeos: de dónde salen y cómo se actualizan

- Archivo `seed/ubigeo.csv`: 25 departamentos (incluye Callao), 196 provincias y 1 891 distritos, códigos INEI únicos de 6 dígitos, nombres con tildes.
- **Fuente:** `databases/ubigeo_inei_2025.csv` del proyecto `ubigeos_peru` de MichaelSuarez0 en GitHub (licencia MIT, commit `3e2ed18` del 28 oct 2025), armado con el *Directorio Nacional de Gobiernos Regionales, Municipalidades Provinciales, Distritales y de Centros Poblados 2025* del INEI. Se descargó solo el CSV.
- `tools/prepare_ubigeo.py` lo convierte, corrige a mano 14 nombres (una provincia mal puesta en el origen, dos tildes y artículos en minúscula como «Magdalena del Mar») y se detiene si los conteos o los códigos no cuadran. El comando para descargar la fuente está en su docstring.
- `python manage.py load_ubigeo` carga la tabla. Es idempotente y **corre solo al iniciar el backend** (en `docker compose` de desarrollo y de producción). Si el INEI crea distritos nuevos, se actualiza el CSV y se reinicia el backend.
- **Código postal:** no se usa para cotizar. No encontramos un dataset público y confiable de códigos postales → ubigeo; los couriers cotizan por distrito.

### Pendientes del negocio (los da la dueña)

- [ ] **Tarifas reales**: delivery en Lima (por zona o distrito) y el tarifario del courier a provincias (Shalom, Olva u otro). Hoy hay tarifas de ejemplo migradas de las zonas anteriores: *Delivery en Lima* S/ 10 para `1501`, *Envío a provincias* S/ 20 para todo el Perú y *Recojo* gratis. Ninguna cobra por peso adicional hasta que se carguen las reales.
  13 dic 2026: la dueña envía con un motorizado de InDrive desde El Agustino y cobra según la distancia; a provincias, por Shalom, cobra lo que cobra Shalom; no hay recojo. Propuesta: delivery por zonas de distritos (ella ajusta los montos), Shalom con pago en destino y el recojo desactivado.
- [ ] ¿Reparte también en el Callao? Si sí, crear su tarifa con alcance `0701`.
- [ ] Peso y medidas de cada producto empacado (o al menos ajustar el peso por defecto en Ajustes).
- [ ] Divisor volumétrico del courier elegido (5000 por defecto).

## 2. Google Maps: qué hace, cuánto cuesta y cómo se activa

Resumen para quien decide: la clienta verá **un mapa del punto de recojo** y, al escribir su dirección de delivery, **sugerencias de Google** que le completan departamento, provincia y distrito. Todo está construido y probado con un Google simulado; **se enciende con dos llaves de Google** y, sin ellas, la tienda funciona igual (enlace a Google Maps y dirección escrita a mano).

**Presupuesto previsto: S/ 39 al mes (unos US$ 10).** Se ponen como tope de gasto en Google Cloud, más un tope propio de llamadas por día en la tienda. Google exige registrar una **tarjeta** aunque el uso quede dentro del nivel gratuito.

### Qué verá la clienta

| Dónde | Qué ve | Costo |
|---|---|---|
| Checkout, al elegir «Recojo en punto de encuentro», y en la página de su pedido | Nombre y dirección del punto de recojo, mapa de Google incrustado y enlace «Abrir en Google Maps» | El mapa incrustado no tiene costo; el enlace tampoco y no necesita llave |
| Checkout, campo «Dirección» (delivery y provincias) | Sugerencias mientras escribe; al elegir una se llenan la dirección y, si el lugar coincide sin dudas con un distrito, las listas de departamento, provincia y distrito. Todo se puede corregir a mano | Se cobra por sesión de búsqueda; ver «Costos y topes» |
| Costo de envío según la distancia en Lima | **No construido** (ver al final); hoy se cobra por tarifa del distrito (parte 1) | — |

### Cómo está construido (y por qué)

- **La llave secreta nunca llega al navegador.** Las sugerencias pasan por nuestro servidor (`/api/v1/places/autocomplete/` y `/places/detail/`); el navegador no carga ningún script de Google. Solo el mapa incrustado usa una llave pública, que se restringe por dominio.
- **Cobro por sesión.** Cada dirección que la clienta escribe usa una sesión (un código único) en todas las sugerencias y en la consulta final del lugar elegido. Así Google cobra la sesión completa y no cada tecla; sin sesión se cobra cada letra, que es el error caro de esta función.
- **Tope propio por día** (`GOOGLE_PLACES_DAILY_LIMIT`, 300 por defecto, sugerencias y detalle por separado). Al llegar al tope el buscador deja de sugerir y la clienta escribe a mano; el pedido sigue. El tope y la tarifa por minuto (`THROTTLE_PLACES`) acotan el gasto aunque alguien abuse.
- **No se guardan resultados de Google** (sus términos limitan guardarlos); solo se cuentan las llamadas del día.
- **Se pide solo Perú y en español**, y solo los campos necesarios del lugar (dirección, componentes y coordenadas).
- **Si Google falla**, el campo queda como uno normal. La política de privacidad ya explica que Google procesa lo que se escribe al usar las sugerencias.
- El mapa incrustado se permite en la política de seguridad del sitio (`frame-src https://www.google.com`).

### Costos y topes

- **Presupuesto:** en Google Cloud → *Facturación → Presupuestos y alertas*, crea uno de **S/ 39** (o su equivalente en dólares) con avisos al 50 %, 90 % y 100 %. **Un presupuesto avisa, no corta el gasto.** Para cortarlo, además:
  - fija una **cuota diaria** en cada API (*APIs y servicios → Cuotas*), y
  - deja `GOOGLE_PLACES_DAILY_LIMIT` en la tienda (300 por día como máximo: unas 9 000 sugerencias al mes).
- **Cuánto cuesta cada cosa** debe consultarse en la calculadora de precios de Google Maps Platform el día que se active, porque cambia. Referencia que se manejó al diseñar esto: el mapa incrustado es gratis; el autocompletado con sesión no cobra las pulsaciones si la sesión termina en una consulta de detalle; una ruta de Routes cuesta alrededor de US$ 0,005 y hay un nivel gratuito mensual. **Si el gasto proyectado supera S/ 39, baja `GOOGLE_PLACES_DAILY_LIMIT`.**
- Las sesiones que no terminan en una consulta de detalle (la clienta escribe y no elige nada) se cobran como solicitudes sueltas; el tope diario las acota.

### Qué hace falta (lo hace el dueño del negocio)

1. **Google Cloud:** crear un proyecto en console.cloud.google.com, activar la facturación y registrar la tarjeta.
2. **Activar dos APIs:** *Maps Embed API* y *Places API (New)*.
3. **Crear dos llaves** (*APIs y servicios → Credenciales*):
   - **Pública**, para el mapa: restricción de aplicación = *Sitios web (referentes HTTP)* con `https://TU-DOMINIO/*`; restricción de API = solo *Maps Embed API*. Va en `GOOGLE_MAPS_EMBED_KEY`.
   - **Secreta**, para las sugerencias: restricción de aplicación = *Direcciones IP* con la IP del VPS; restricción de API = solo *Places API (New)*. Va en `GOOGLE_PLACES_KEY`.
4. **Presupuesto y cuotas** como se explica arriba.
5. **En el servidor:** poner las dos llaves y `GOOGLE_PLACES_DAILY_LIMIT` en `.env.prod` y reiniciar el backend (`docker compose ... up -d backend`).
6. **En el panel** (`/admin` → Ajustes → *Recojo*): escribir el nombre y la dirección del punto de recojo, tal como se buscaría en Google Maps (por ejemplo «Parque Kennedy, Miraflores, Lima»). Mientras no haya dirección, no se muestra mapa.

### Lista de verificación al activar (no se probó con una llave real de Google)

El formato de las respuestas de Google se tomó de su documentación y se probó contra un simulador local, no contra Google. Al activar:

- [ ] En el checkout, escribir una dirección real de Lima: aparecen sugerencias y, al elegir una, se eligen solos el departamento, la provincia y el distrito correctos (si no, revisar `resolve` y `ALIAS_DISTRITO` en `apps/shipping/ubigeo.py`).
- [ ] Probar una dirección de provincia (por ejemplo Arequipa o Cusco) y revisar que departamento y provincia salgan bien; si no, ajustar `parse_place` en `apps/shipping/places.py`.
- [ ] Mirar en Google Cloud → *APIs y servicios → Métricas* que las llamadas de autocompletado y de detalle sean parecidas (señal de que las sesiones se cierran bien).
- [ ] Probar el tope: bajar `GOOGLE_PLACES_DAILY_LIMIT` a 3 y comprobar que, pasado el tope, el campo deja de sugerir y el pedido se puede hacer.
- [ ] Abrir el mapa en el celular y confirmar que carga y que el enlace abre la aplicación de Google Maps.

### Lo que queda para después (no construido)

- **Costo de envío por distancia en Lima** con Routes: se llamaría desde el servidor con caché de coordenadas (lo único que Google permite guardar, hasta 30 días), tope diario y respaldo en la tarifa por ubigeo del distrito. Necesita las tarifas por tramo de kilómetros.
- Los **envíos a provincia** (Olva, Shalom y similares) no usan Google Maps: ya se cobran por la tarifa del courier por destino y peso (parte 1).
