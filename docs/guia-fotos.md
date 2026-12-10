# Guía rápida para fotos de producto

Las fotos tomadas dentro de la tienda (gente al fondo, luz mixta, mano sosteniendo el producto) se ven "caseras" aunque se recorten. Con 10 minutos de preparación se consigue una foto de catálogo usando solo un celular.

## Montaje (sin gastar)
1. **Fondo liso y claro**: una cartulina blanca o beige apoyada en la pared y extendida sobre la mesa (que no se vea la unión).
2. **Luz de ventana**, de lado, sin sol directo. Sin flash y sin focos amarillos encendidos.
3. **Celular fijo**: sobre una pila de libros o un trípode barato, a la altura del producto, con la cámara limpia.

## Qué fotos tomar por producto
1. Frente completo, centrado, con espacio alrededor (la tienda recorta en proporción 4:5).
2. Detalle del herraje / textura / etiqueta de la fragancia.
3. De costado o por dentro (bolsos y mochilas).
4. Producto en uso (opcional), con fondo ordenado.

## Reglas
- Una foto = un producto. Si hay varios colores, una foto por color.
- Orientación vertical.
- No usar capturas de pantalla ni historias de otras cuentas: se ven los bordes del teléfono y son contenido ajeno.
- No usar fotos oficiales de marcas ni de otras tiendas: tienen derechos de autor, y la tienda declara que es independiente.

## Cómo subirlas
Admin → Productos → elegir el producto → sección *Imágenes* → subir. La primera (orden 0) es la principal. Se aceptan JPG, PNG y WEBP de hasta 5 MB. Al guardarse, la tienda les quita la ubicación y los demás datos ocultos (ver la sección siguiente).

## Por qué las fotos se guardan sin metadatos
Cada foto del celular lleva datos que no se ven: el **GPS del lugar donde se tomó** (si la tomas en casa, la dirección de tu casa), el modelo del teléfono, la fecha y la hora, y a veces el nombre del dueño, una miniatura de la foto sin recortar o, en las «fotos en movimiento», un video pegado al final. Las fotos de producto y de reseñas son **públicas**: cualquiera que las descarga puede leer esos datos con un visor común. Los comprobantes son privados, pero los manda la clienta desde su celular y tampoco hace falta guardar dónde estaba.

Por eso la tienda **regraba toda imagen antes de guardarla** (fotos del panel `/admin`, del admin de Django, de reseñas y comprobantes; en disco o en Supabase Storage):

- la endereza según la orientación de la cámara, para que no quede echada;
- quita EXIF (GPS, celular, fecha), XMP, IPTC, comentarios, miniaturas y todo lo pegado después de la imagen;
- pasa los colores a sRGB (lo que usan los navegadores) y no guarda perfiles de color;
- mantiene el formato (JPG, PNG o WEBP), con calidad alta (JPG al 90 %), y achica las más grandes a 2560 px por el lado mayor (`MAX_IMAGE_SIDE_PX`); nunca las agranda.

No tienes que hacer nada distinto al subirlas. Igual conviene apagar la ubicación en la cámara del celular: otras apps o páginas donde subas tus fotos quizá no la quiten.

Las fotos y comprobantes subidos **antes** de este cambio se limpian una vez en el servidor (`$P` es el de `docs/despliegue.md`):

```bash
$P exec backend python manage.py limpiar_metadatos_fotos --dry-run   # solo cuenta cuántas limpiaría
$P exec backend python manage.py limpiar_metadatos_fotos             # las limpia
```

Cada foto limpia se guarda con un nombre nuevo, la base pasa a apuntar a ella y luego se borra la original (las URL de las fotos se cachean como permanentes, así que no se reescribe la misma URL). Las páginas de la tienda toman la URL nueva solas en unos minutos; un enlace a la foto vieja compartido antes deja de abrir. Se puede repetir sin miedo: lo que ya está limpio no se toca. Los scripts de `tools/` tampoco copian metadatos de las fotos originales.

## Quitar el fondo (solo fotos propias de productos solos)
`python tools/cutout_photos.py "<carpeta>"` (requiere `pip install rembg onnxruntime`) recorta el producto y lo deja sobre un fondo liso de catálogo. Sirve para cajas y bolsos sobre una mesa o sofá; **no** para fotos donde una mano sostiene el producto. Se corre después de `prepare_photos.py`.

## Mejora automática de las fotos que ya existen
`python tools/prepare_photos.py "<carpeta con las fotos originales>"` recorta, corrige luz/color/nitidez y deja los archivos listos en `seed/images/`. No inventa fondos nuevos: mejora lo que hay.

## Fotos ya editadas (con IA o en otra app)
Si las fotos ya vienen retocadas y solo falta dejarlas listas para la tienda:

1. Nombra cada archivo con el slug del producto: `<slug>.jpg` es la principal y `<slug>-2.jpg` … `<slug>-9.jpg` las siguientes. Los slugs están en `seed/inventory.yaml`.
2. Si alguna es HEIC (iPhone), pásala antes a JPG: en la Mac, `sips -s format jpeg foto.heic --out foto.jpg`.
3. Corre `python tools/prepare_photos.py --directo "<carpeta>"`.

El modo directo:
- lleva cada foto a 4:5 recortando al centro; si el producto llega arriba y abajo, completa los costados con el fondo desenfocado;
- pasa los colores a sRGB;
- la achica a 1600 × 2000 como máximo, sin agrandarla;
- no le aplica realce;
- la guarda en JPG al 86 %, sin metadatos, en `seed/images/`.

Te avisa si un nombre no coincide con un producto y si una foto queda chica para el zoom (menos de 1080 px de ancho).

Con IA (por ejemplo, Google Flow), exporta en vertical 4:5 y en la resolución más alta que ofrezca. Revisa las etiquetas y logos de cada foto: la IA suele deformar letras chicas, y una etiqueta mal escrita hace dudar de que el producto sea original.
