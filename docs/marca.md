# Marca: Naty’s

- **Nombre:** Naty’s, con apóstrofo tipográfico (’). Lo eligió la dueña el 12 dic 2026; antes la tienda se llamó Marle Fashion. El dominio es `natalyimport.com`.
- **Lema:** Tu estilo, nuestra inspiración ♡
- **Logo (provisional):** círculo con doble aro rosa palo sobre fondo rosado muy claro. Percha negra con corazón rosa, monograma serif «N» con cinta rosa, «NATY’S» en Cormorant Garamond con tracking amplio, una línea con un corazón rosa y el lema en cursiva. Es el mismo estilo del logo anterior, hecho con las fuentes de la tienda. La dueña aprobó el diseño; falta que confirme la versión con «Naty’s».
- **Paleta:** negro `#1c1410`, rosa palo `#cc8a84`, fondo `#fbeee9` (tokens `ink`, `rose`, `blush` en `frontend/src/app/globals.css`).

## Archivos del logo

| Archivo | Tamaño | Qué muestra | Dónde se usa |
|---|---|---|---|
| `frontend/public/brand/logo.png` | 1254 × 1254 | logo completo | imagen por defecto al compartir enlaces (Open Graph); los productos usan su propia foto |
| `frontend/public/brand/monograma-640.png` | 640 × 640 | aros, percha y «N» | cabecera, pie de página y panel, junto al nombre en texto |
| `frontend/src/app/icon.png` | 96 × 96 | monograma | ícono de la pestaña del navegador |
| `frontend/src/app/apple-icon.png` | 180 × 180 | monograma | ícono al guardar la tienda en la pantalla de inicio del celular |

En la cabecera, el pie y el panel va el monograma y no el logo completo: el nombre ya aparece en texto al lado y, a ese tamaño, las letras chicas del logo completo no se leen.

**Para cambiar el logo** (por ejemplo, cuando la dueña tenga uno definitivo): reemplaza esos cuatro archivos con los mismos nombres y tamaños, cuadrados y con el fondo incluido, y vuelve a compilar la tienda. No hace falta tocar código. Después del despliegue, borra la caché de imágenes de Next: el volumen `next_images` guarda cada imagen convertida hasta 30 días y sobrevive a los despliegues, así que sin esto la cabecera seguiría mostrando el monograma viejo.

```bash
$P exec frontend sh -c 'rm -rf /app/.next/cache/images/*'
$P exec backend python manage.py calentar_fotos     # vuelve a convertir las fotos de productos de antemano
```
