"""Genera seed/ubigeo.csv (ubigeo INEI de los 1 891 distritos del Perú) desde un CSV público.

Fuente (descargar SOLO el CSV, no se ejecuta nada de ese repositorio):
    curl -sSL -o /tmp/ubigeo_inei_2025.csv \\
      https://raw.githubusercontent.com/MichaelSuarez0/ubigeos_peru/3e2ed18eb246dd9a81b129352be6a3b6b8a96ea0/databases/ubigeo_inei_2025.csv
    (sha256 ff535566fbf211a52fef8c81100121bba737cee6e054560dbb1cbd99a4ec54bb)

- Archivo `databases/ubigeo_inei_2025.csv` del proyecto `ubigeos_peru` (MichaelSuarez0, licencia MIT),
  commit 3e2ed18 del 28 oct 2025.
- Ese archivo se armó con el «Directorio Nacional de Gobiernos Regionales, Municipalidades Provinciales,
  Distritales y de Centros Poblados 2025» del INEI (gob.pe/institucion/inei), es decir, con los códigos
  de ubigeo del INEI (no los de RENIEC).

Qué hace: se queda con código, departamento, provincia y distrito; corrige los pocos nombres que el
archivo trae mal (lista CORRECCIONES, revisada a mano) y verifica 25 departamentos, 196 provincias,
códigos únicos de 6 dígitos y nombres coherentes por prefijo. Si algo no cuadra, se detiene.

Uso:  python3 -I tools/prepare_ubigeo.py /tmp/ubigeo_inei_2025.csv
"""
import csv
import re
import sys
from collections import defaultdict
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "seed" / "ubigeo.csv"

# código -> (campo, nombre correcto)
CORRECCIONES = {
    # El archivo de origen puso el distrito como provincia: Ninabamba es distrito de la provincia Santa Cruz (Cajamarca).
    ("061306", "provincia"): "Santa Cruz",
    # Tildes que faltan en el origen.
    ("150135", "distrito"): "San Martín de Porres",
    ("100602", "distrito"): "Daniel Alomía Robles",
    # Artículos en minúscula dentro del nombre, como los escribe el INEI.
    ("060612", "distrito"): "Santo Domingo de la Capilla",
    ("070103", "distrito"): "Carmen de la Legua Reynoso",
    ("110109", "distrito"): "San José de los Molinos",
    ("110114", "distrito"): "Yauca del Rosario",
    ("150120", "distrito"): "Magdalena del Mar",
    ("150143", "distrito"): "Villa María del Triunfo",
    ("150731", "distrito"): "Santo Domingo de los Olleros",
    ("200303", "distrito"): "El Carmen de la Frontera",
    ("200802", "distrito"): "Bellavista de la Unión",
    ("230102", "distrito"): "Alto de la Alianza",
    ("240106", "distrito"): "San Juan de la Virgen",
}

EXPECTED = {"departamentos": 25, "provincias": 196, "distritos": 1891}


def main(source):
    with open(source, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f, delimiter=";"))

    out = []
    for r in rows:
        code = r["ubigeo"].strip()
        row = {"ubigeo": code, **{k: " ".join(r[k].split()) for k in ("departamento", "provincia", "distrito")}}
        for (fix_code, field), value in CORRECCIONES.items():
            if fix_code == code:
                row[field] = value
        out.append(row)
    out.sort(key=lambda r: r["ubigeo"])

    codes = [r["ubigeo"] for r in out]
    problems = []
    if any(not re.fullmatch(r"\d{6}", c) for c in codes):
        problems.append("hay códigos que no tienen 6 dígitos")
    if len(set(codes)) != len(codes):
        problems.append("hay códigos repetidos")
    for size, field in ((2, "departamento"), (4, "provincia")):
        names = defaultdict(set)
        for r in out:
            names[r["ubigeo"][:size]].add(r[field])
        mixed = {k: v for k, v in names.items() if len(v) > 1}
        if mixed:
            problems.append(f"{field} con más de un nombre: {mixed}")
    counts = {
        "departamentos": len({c[:2] for c in codes}),
        "provincias": len({c[:4] for c in codes}),
        "distritos": len(codes),
    }
    if counts != EXPECTED:
        problems.append(f"conteos distintos a los esperados: {counts}")
    for r in out:
        for field in ("departamento", "provincia", "distrito"):
            if r[field].isupper() or not r[field]:
                problems.append(f"{r['ubigeo']}: {field} «{r[field]}» sin mayúsculas/minúsculas")
    if problems:
        sys.exit("No se generó el archivo:\n- " + "\n- ".join(problems))

    with open(OUT, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["ubigeo", "departamento", "provincia", "distrito"], lineterminator="\n")
        writer.writeheader()
        writer.writerows(out)
    print(f"{OUT}: {counts['departamentos']} departamentos, {counts['provincias']} provincias, {counts['distritos']} distritos.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
