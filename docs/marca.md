# Marca: Nataly Import

- **Nombre:** Nataly Import (dominio `natalyimport.com`). Hasta el 12 dic 2026 la tienda se llamó Marle Fashion.
- **Lema:** Tu estilo, nuestra inspiración ♡
- **Logo (provisional):** círculo con doble aro rosa palo sobre fondo rosado muy claro. Percha negra con corazón rosa, monograma serif «NI» con cinta rosa, «NATALY» en Cormorant Garamond con tracking amplio, «IMPORT» en Jost pequeño entre dos líneas y el lema en cursiva. Mismo estilo que el logo anterior de Marle Fashion, hecho con las fuentes de la tienda mientras la dueña no tenga uno propio.
- **Paleta:** negro `#1c1410`, rosa palo `#cc8a84`, fondo `#fbeee9` (tokens `ink`, `rose`, `blush` en `frontend/src/app/globals.css`).

## Archivos del logo

| Archivo | Tamaño | Qué muestra | Dónde se usa |
|---|---|---|---|
| `frontend/public/brand/logo.png` | 1254 × 1254 | logo completo | imagen por defecto al compartir enlaces (Open Graph); los productos usan su propia foto |
| `frontend/public/brand/monograma-640.png` | 640 × 640 | aros, percha y «NI» | cabecera, pie de página y panel, junto al nombre en texto |
| `frontend/src/app/icon.png` | 96 × 96 | monograma | ícono de la pestaña del navegador |
| `frontend/src/app/apple-icon.png` | 180 × 180 | monograma | ícono al guardar la tienda en la pantalla de inicio del celular |

En la cabecera, el pie y el panel va el monograma y no el logo completo: el nombre ya aparece en texto al lado y, a ese tamaño, las letras chicas del logo completo no se leen.

**Para cambiar el logo** (por ejemplo, cuando la dueña tenga uno definitivo): reemplaza esos cuatro archivos con los mismos nombres y tamaños, cuadrados y con el fondo incluido, y vuelve a compilar la tienda. No hace falta tocar código.
