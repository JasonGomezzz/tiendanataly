"""Prepara las fotos propias del negocio para el catálogo.

Qué hace: corrige la rotación EXIF, recorta alrededor del producto (quita barras de capturas
de pantalla y gente de fondo), lleva la imagen a proporción 4:5, mejora luz/color/nitidez y
exporta JPG optimizados a seed/images/<slug>[-N].jpg sin metadatos (ni EXIF con GPS ni comentarios).

Qué NO hace: no descarga fotos de internet ni usa imágenes oficiales de marcas. Una foto
tomada en tienda no se vuelve foto de estudio con un script; para el mejor resultado ver
docs/guia-fotos.md.

Uso:  python tools/prepare_photos.py "C:\\ruta\\a\\productos nataly"

Modo directo, para fotos ya editadas (por ejemplo con IA) y nombradas con el slug del producto:
      python tools/prepare_photos.py --directo ~/Descargas/fotos-listas
  Toma <slug>.jpg, <slug>-2.jpg… (JPG, PNG o WEBP; las HEIC del iPhone, pasarlas antes a JPG con Vista Previa o
  `sips -s format jpeg`), las lleva a 4:5 recortando al centro (o completando los costados con el fondo si el
  producto llega arriba y abajo), las pasa a sRGB, no las agranda (máximo 1600 × 2000, para el zoom), no les
  aplica realce y las guarda sin metadatos en seed/images. Avisa si el slug no está en seed/inventory.yaml.
"""
import io
import re
import sys
from pathlib import Path

from PIL import Image, ImageCms, ImageEnhance, ImageFilter, ImageOps

OUT = Path(__file__).resolve().parent.parent / "seed" / "images"
RATIO = 4 / 5
MAX_W = 1200

# archivo (parte del nombre) -> (slug destino, n.º de foto, caja del producto en fracciones x0,y0,x1,y1)
# Las cajas se ajustaron mirando cada foto; "region" delimita el área válida (sin barras negras).
# Las 3 primeras son fotos de estudio (7 dic 2026): se recortan a 4:5 pero NO se realzan, porque el autocontraste vuelve verdosa la manta crema.
SIN_REALCE = {"crossbodyfront.jpg", "crossbodyfrontblack", "crossbodyrosaback", "alerovictoriasecret"}
PHOTOS = [
    ("crossbodyfront.jpg", "bolso-corazon-rosado", 1, (0.02, 0.25, 0.98, 0.85), None),
    ("crossbodyfrontblack", "bolso-corazon-negro-brillos", 1, (0.02, 0.12, 0.98, 0.96), None),
    ("crossbodyrosaback", "bolso-corazon-rosado", 2, (0.05, 0.2, 0.95, 0.8), None),
    ("alerovictoriasecret", "panalero-rosado-juicy", 1, (0.05, 0.15, 0.98, 0.88), None),
    ("pink-pineapple", "splash-pink-pineapple", 1, (0.18, 0.345, 0.66, 0.72), (0, 0.345, 1, 0.82)),
    ("df62745e", "set-4-splash", 1, (0.02, 0.2, 0.96, 0.7), None),
    ("perfumenataly", "splash-clasica", 1, (0.0, 0.1, 1.0, 0.85), None),
    ("victoriasecretmorado", "splash-midnight-marshmallow", 1, (0.30, 0.20, 0.75, 0.68), None),
    ("perfumenatalydorado", "splash-pina-tropicale", 1, (0.28, 0.15, 0.88, 0.78), None),
    ("9.02.59 PM", "set-reloj-aeropostale-rosado", 1, (0.05, 0.06, 0.98, 0.78), None),
    ("9.03.10 PM", "reloj-bebe-plateado", 1, (0.02, 0.2, 0.98, 0.8), (0, 0.14, 1, 0.86)),
    # foto horizontal: se centra sobre un fondo desenfocado para llegar a 4:5 sin cortar la caja
    ("9.02.48 PM", "set-guess-red", 1, (0.03, 0.14, 0.99, 0.88), None, True),
    # Catálogo de noviembre 2026 (carpeta "Productos nataly", fotos sobre manta blanca).
    # El token lleva ".jpg" porque hay nombres que son prefijo de otros ("10-48-17.jpg" y "10-48-17 2.jpg").
    ("10-48-17 2.jpg", "gorra-new-balance-azul-marino", 1, (0.0, 0.10, 0.95, 0.80), None),
    ("10-48-18 2.jpg", "gorra-new-balance-verde-olivo", 1, (0.0, 0.05, 0.97, 0.80), None),
    ("10-48-18 3.jpg", "gorra-new-balance-negra", 1, (0.03, 0.05, 1.0, 0.85), None),
    ("10-48-18 6.jpg", "gorra-new-balance-gris", 1, (0.0, 0.12, 1.0, 0.88), None),
    ("10-48-17.jpg", "gorra-guess-cuadros", 1, (0.0, 0.08, 0.92, 0.85), None),
    ("10-48-18.jpg", "gorra-nike-club-blanca", 1, (0.05, 0.03, 0.92, 0.97), None),
    ("10-48-20 2.jpg", "polo-michael-kors-negro", 1, (0.0, 0.0, 1.0, 0.93), None),
    ("10-48-20.jpg", "polo-calvin-klein-negro-logo-azul", 1, (0.0, 0.0, 1.0, 0.95), None),
    ("10-48-21 4.jpg", "polo-calvin-klein-camel", 1, (0.03, 0.0, 1.0, 0.95), None),
    ("10-48-22 5.jpg", "polo-calvin-klein-negro-estampado", 1, (0.08, 0.10, 1.0, 1.0), None),
    ("10-48-21 3.jpg", "polo-bugs-bunny-rojo", 1, (0.10, 0.10, 1.0, 1.0), None),
    ("10-48-21 5.jpg", "polo-guess-negro-marmoleado", 1, (0.03, 0.08, 1.0, 1.0), None),
    ("10-48-21 6.jpg", "polo-camisero-tommy-rayas-azul", 1, (0.08, 0.03, 1.0, 1.0), None),
    ("10-48-21 7.jpg", "polo-tommy-hilfiger-negro-letras", 1, (0.0, 0.05, 1.0, 1.0), None),
    ("10-48-23 4.jpg", "polo-armani-exchange-blanco-brillos", 1, (0.0, 0.0, 1.0, 1.0), None),
    ("10-48-21 2.jpg", "polo-guess-henley-negro", 1, (0.08, 0.03, 0.95, 0.95), None),
    ("10-48-21.jpg", "polo-guess-beige-acanalado", 1, (0.05, 0.08, 0.92, 0.95), None),
    ("10-48-23 3.jpg", "polo-calvin-klein-rojo-brillos", 1, (0.05, 0.05, 1.0, 1.0), None),
    ("10-48-23 5.jpg", "polo-tommy-hilfiger-rosado", 1, (0.0, 0.05, 1.0, 1.0), None),
    ("10-48-19 2.jpg", "pack-4-polos-us-polo-oscuros", 1, (0.05, 0.07, 0.97, 1.0), None),
    ("10-48-19.jpg", "pack-4-polos-us-polo-blanco-gris", 1, (0.13, 0.06, 0.92, 0.98), None),
    ("10-48-19 5.jpg", "pack-polos-tommy-cotton-essentials", 1, (0.05, 0.20, 1.0, 0.93), None),
    ("jogger gris de 160 soles", "conjunto-calvin-klein-negro-gris", 1, (0.0, 0.02, 1.0, 0.98), None),
    ("Conjunto plomo claro", "conjunto-calvin-klein-gris-claro", 1, (0.0, 0.0, 1.0, 1.0), None),
    ("10-48-22 3.jpg", "conjunto-juicy-top-short-negro", 1, (0.15, 0.0, 0.92, 1.0), None),
    ("10-48-27 4.jpg", "polera-armani-exchange-crema", 1, (0.0, 0.08, 1.0, 0.92), None),
    ("10-48-27.jpg", "polera-armani-exchange-crema", 2, (0.0, 0.20, 1.0, 0.92), None),
    ("10-48-28 2.jpg", "vestido-guess-tejido-rayas", 1, (0.15, 0.0, 0.92, 1.0), None),
    ("10-48-22 4.jpg", "prenda-juicy-animal-print", 1, (0.0, 0.08, 1.0, 0.98), None),
    ("10-48-20 4.jpg", "pack-3-boxers-nautica", 1, (0.10, 0.10, 0.95, 0.95), None),
    ("10-48-19 3.jpg", "pack-6-medias-us-polo", 1, (0.03, 0.05, 1.0, 0.95), None),
    ("10-48-26.jpg", "pack-tangas-steve-madden", 1, (0.0, 0.17, 1.0, 0.92), None),
    ("10-48-28 3.jpg", "pack-panties-encaje-juicy", 1, (0.10, 0.08, 0.93, 1.0), None),
    ("10-48-22 2.jpg", "sandalias-calvin-klein-negras", 1, (0.08, 0.13, 0.85, 0.92), None),
    ("10-48-24 2.jpg", "pantuflas-juicy-animal-print", 1, (0.0, 0.0, 1.0, 1.0), None, True),
    ("10-48-23.jpg", "set-reloj-aeropostale-plateado", 1, (0.0, 0.0, 1.0, 1.0), None),
    ("10-48-24 5.jpg", "set-reloj-aeropostale-plateado", 2, (0.0, 0.0, 1.0, 1.0), None),
    ("10-48-24 4.jpg", "reloj-steve-madden-dorado", 1, (0.13, 0.0, 0.95, 1.0), None),
    ("10-48-24.jpg", "set-reloj-us-polo-dorado", 1, (0.10, 0.0, 0.95, 1.0), None),
    ("10-48-24 3.jpg", "billetera-guess-negra", 1, (0.10, 0.02, 1.0, 1.0), None, True),
    ("10-48-26 2.jpg", "billetera-steve-madden-blanca", 1, (0.12, 0.0, 0.92, 0.82), None),
    ("10-48-25 2.jpg", "cooler-bag-juicy-negro", 1, (0.0, 0.05, 1.0, 0.92), None),
    ("10-48-25.jpg", "bolso-marron-monograma", 1, (0.0, 0.18, 1.0, 0.95), None),
    ("10-48-26 3.jpg", "bolso-juicy-negro-corazon", 1, (0.05, 0.18, 0.95, 0.98), None),
    ("10-48-26 4.jpg", "bolso-juicy-monograma-hebilla", 1, (0.0, 0.05, 1.0, 1.0), None),
    ("10-48-28.jpg", "bolso-tommy-media-luna-marron", 1, (0.0, 0.05, 0.80, 1.0), None, True),
    ("10-48-29 2.jpg", "bolso-tommy-camara-marron", 1, (0.08, 0.04, 0.95, 1.0), None, True),
    ("10-48-29.jpg", "bolso-tommy-baguette-gamuza", 1, (0.0, 0.0, 1.0, 1.0), None),
    ("10-48-30 2.jpg", "bolso-tommy-baguette-gamuza", 2, (0.0, 0.0, 1.0, 1.0), None),
    ("10-48-30.jpg", "bolso-tommy-baguette-gamuza", 3, (0.0, 0.0, 1.0, 1.0), None),
    ("10-48-18 4.jpg", "serum-facial-24k-niacinamida", 1, (0.32, 0.17, 0.80, 0.90), None),
    ("10-48-18 5.jpg", "aceite-after-shave-truly", 1, (0.28, 0.08, 0.78, 0.95), None),
]


def fit_ratio(box, size, region):
    """Expande la caja (con margen) a proporción 4:5 sin salirse de la región válida."""
    w, h = size
    rx0, ry0, rx1, ry1 = (region or (0, 0, 1, 1))
    rx0, rx1, ry0, ry1 = rx0 * w, rx1 * w, ry0 * h, ry1 * h
    x0, y0, x1, y1 = box[0] * w, box[1] * h, box[2] * w, box[3] * h
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    bw, bh = (x1 - x0) * 1.10, (y1 - y0) * 1.10
    if bw / bh > RATIO:
        bh = bw / RATIO
    else:
        bw = bh * RATIO
    bw = min(bw, rx1 - rx0)
    bh = min(bh, ry1 - ry0)
    if bw / bh > RATIO:
        bw = bh * RATIO
    else:
        bh = bw / RATIO
    left = min(max(cx - bw / 2, rx0), rx1 - bw)
    top = min(max(cy - bh / 2, ry0), ry1 - bh)
    return int(left), int(top), int(left + bw), int(top + bh)


def pad_to_ratio(img):
    """Lleva una foto horizontal a 4:5 sin recortar el producto: la centra y rellena arriba y abajo
    estirando y desenfocando el borde de la propia foto (la manta o la mesa), así el relleno no
    repite el producto."""
    w = min(img.width, MAX_W)
    h = int(w / RATIO)
    fg = img.resize((w, int(img.height * w / img.width)), Image.LANCZOS)
    top = (h - fg.height) // 2
    strip = max(4, fg.height // 25)
    bg = Image.new("RGB", (w, h))
    bg.paste(fg.crop((0, 0, w, strip)).resize((w, top + strip)), (0, 0))
    bottom = top + fg.height - strip
    bg.paste(fg.crop((0, fg.height - strip, w, fg.height)).resize((w, h - bottom)), (0, bottom))
    bg = bg.filter(ImageFilter.GaussianBlur(28))
    bg.paste(fg, (0, top))
    return bg


def enhance(img):
    img = ImageOps.autocontrast(img, cutoff=0.6)
    img = ImageEnhance.Color(img).enhance(1.06)
    img = ImageEnhance.Contrast(img).enhance(1.04)
    img = ImageEnhance.Brightness(img).enhance(1.03)
    return img.filter(ImageFilter.UnsharpMask(radius=1.4, percent=70, threshold=3))


def main(src):
    src = Path(src)
    originales = Path(__file__).resolve().parent.parent / "seed" / "originales"
    files = list(src.glob("*.jp*g")) + list(src.glob("*.jfif")) + list(originales.glob("*.*"))
    OUT.mkdir(parents=True, exist_ok=True)
    for token, slug, n, box, region, *extra in PHOTOS:
        match = [f for f in files if token in f.name and (token != "2.48.42 PM.jpeg" or "(1)" not in f.name)]
        if not match:
            print(f"  falta: {token}")
            continue
        img = ImageOps.exif_transpose(Image.open(match[0])).convert("RGB")
        if extra and extra[0]:
            img = pad_to_ratio(img.crop((int(box[0] * img.width), int(box[1] * img.height), int(box[2] * img.width), int(box[3] * img.height))))
        else:
            img = img.crop(fit_ratio(box, img.size, region))
        if img.width > MAX_W:
            img = img.resize((MAX_W, int(MAX_W / RATIO)), Image.LANCZOS)
        name = f"{slug}.jpg" if n == 1 else f"{slug}-{n}.jpg"
        out = img.copy() if token in SIN_REALCE else enhance(img)
        # El EXIF no se copia si no se pide, pero Pillow sí vuelve a escribir el comentario JPEG de la original.
        out.info.clear()
        out.save(OUT / name, "JPEG", quality=86, optimize=True, progressive=True)
        print(f"  {name}: {img.size[0]}x{img.size[1]}")


# --- Modo directo ---------------------------------------------------------------------------------------
MAX_W_DIRECTO, MAX_H_DIRECTO = 1600, 2000
NOMBRE = re.compile(r"^(?P<slug>[a-z0-9]+(?:-[a-z0-9]+)*?)(?:-(?P<n>[2-9]))?\.(?:jpe?g|png|webp)$")


def a_srgb(img):
    """Convierte al perfil sRGB (las fotos del iPhone vienen en Display P3 y en Android se verían lavadas)."""
    icc = img.info.get("icc_profile")
    img = img.convert("RGB")
    if icc:
        perfil = ImageCms.ImageCmsProfile(io.BytesIO(icc))
        if "srgb" not in (ImageCms.getProfileDescription(perfil) or "").lower():
            img = ImageCms.profileToProfile(img, perfil, ImageCms.createProfile("sRGB"), outputMode="RGB")
    return img


def a_4x5(img):
    """Recorta al centro lo que sobra; si la foto es mucho más angosta que 4:5 (el producto llega arriba y abajo),
    completa los costados alargando el borde del fondo y desenfocándolo, sin tocar el producto."""
    w, h = img.size
    if abs(w / h - RATIO) < 0.003:
        return img
    if w / h > RATIO:
        nw = round(h * RATIO)
        return img.crop(((w - nw) // 2, 0, (w - nw) // 2 + nw, h))
    if w / h >= 0.66:  # hasta 2:3 se recorta arriba y abajo
        nh = round(w / RATIO)
        return img.crop((0, (h - nh) // 2, w, (h - nh) // 2 + nh))
    nw = round(h * RATIO)
    izq = (nw - w) // 2
    der = nw - w - izq
    lienzo = Image.new("RGB", (nw, h))
    lienzo.paste(img.crop((0, 0, 4, h)).resize((izq, h)).filter(ImageFilter.GaussianBlur(14)), (0, 0))
    lienzo.paste(img.crop((w - 4, 0, w, h)).resize((der, h)).filter(ImageFilter.GaussianBlur(14)), (izq + w, 0))
    lienzo.paste(img, (izq, 0))
    return lienzo


def directo(src):
    raiz = Path(__file__).resolve().parent.parent
    conocidos = set(re.findall(r"^  - slug: (\S+)$", (raiz / "seed" / "inventory.yaml").read_text(encoding="utf-8"), re.M))
    OUT.mkdir(parents=True, exist_ok=True)
    for f in sorted(Path(src).iterdir()):
        if f.name.startswith("."):
            continue
        m = NOMBRE.match(f.name.lower())
        if not m:
            print(f"  se salta {f.name}: el nombre debe ser <slug>.jpg o <slug>-2.jpg … -9.jpg")
            continue
        slug = m["slug"]
        if slug not in conocidos:
            print(f"  ojo {f.name}: «{slug}» no está en seed/inventory.yaml")
        img = a_4x5(a_srgb(ImageOps.exif_transpose(Image.open(f))))
        if img.width > MAX_W_DIRECTO:
            img = img.resize((MAX_W_DIRECTO, MAX_H_DIRECTO), Image.LANCZOS).filter(ImageFilter.UnsharpMask(radius=0.8, percent=40, threshold=2))
        img.info.clear()
        nombre = f"{slug}.jpg" if not m["n"] else f"{slug}-{m['n']}.jpg"
        img.save(OUT / nombre, "JPEG", quality=86, optimize=True, progressive=True)
        aviso = "  (chica para el zoom: ideal 1600 × 2000)" if img.width < 1080 else ""
        print(f"  {nombre}: {img.width}x{img.height}, {(OUT / nombre).stat().st_size // 1024} KB{aviso}")


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--directo":
        directo(sys.argv[2])
    elif len(sys.argv) == 2:
        main(sys.argv[1])
    else:
        sys.exit(__doc__)
