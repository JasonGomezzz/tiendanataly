"""Carga o actualiza la tabla de ubigeos (distritos del Perú con su código INEI) desde seed/ubigeo.csv.

Fuente del CSV:
- `databases/ubigeo_inei_2025.csv` del proyecto `ubigeos_peru` (github.com/MichaelSuarez0/ubigeos_peru,
  licencia MIT, commit 3e2ed18 del 28 oct 2025), armado con el «Directorio Nacional de Gobiernos Regionales,
  Municipalidades Provinciales, Distritales y de Centros Poblados 2025» del INEI.
- tools/prepare_ubigeo.py lo convierte a seed/ubigeo.csv, corrige unos pocos nombres y verifica
  25 departamentos (incluye Callao), 196 provincias y 1 891 distritos con códigos únicos de 6 dígitos.

Es idempotente: crea lo que falta, actualiza nombres cambiados y quita códigos que ya no están en el archivo.
Corre solo al iniciar el backend (docker compose), así que normalmente no hace falta llamarlo a mano.
"""
import csv
import re
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.shipping import ubigeo as ubigeos
from apps.shipping.models import Ubigeo

FIELDS = ("departamento", "provincia", "distrito")


class Command(BaseCommand):
    help = "Carga los ubigeos (departamento, provincia y distrito del INEI) desde seed/ubigeo.csv. Idempotente."

    def add_arguments(self, parser):
        parser.add_argument("--file", help="Por defecto: seed/ubigeo.csv")

    def _path(self, option):
        candidates = [Path(option)] if option else [settings.SEED_DIR / "ubigeo.csv", settings.BASE_DIR.parent / "seed" / "ubigeo.csv"]
        path = next((c for c in candidates if c.exists()), None)
        if path is None:
            raise CommandError("No encontré ubigeo.csv. Usa --file con la ruta del archivo.")
        return path

    def _read(self, path):
        with path.open(encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            if not {"ubigeo", *FIELDS} <= set(reader.fieldnames or []):
                raise CommandError("El archivo debe tener las columnas ubigeo, departamento, provincia y distrito.")
            rows = {}
            for n, row in enumerate(reader, start=2):
                code = (row["ubigeo"] or "").strip()
                names = {k: " ".join((row[k] or "").split()) for k in FIELDS}
                if not re.fullmatch(r"\d{6}", code) or not all(names.values()):
                    raise CommandError(f"Fila {n}: ubigeo de 6 dígitos y nombres completos son obligatorios.")
                if code in rows:
                    raise CommandError(f"Fila {n}: el ubigeo {code} está repetido.")
                rows[code] = names
        if not rows:
            raise CommandError("El archivo no tiene ubigeos.")
        return rows

    @transaction.atomic
    def handle(self, *args, **options):
        rows = self._read(self._path(options["file"]))
        current = {u.codigo: u for u in Ubigeo.objects.all()}
        new = [Ubigeo(codigo=code, **names) for code, names in rows.items() if code not in current]
        changed = []
        for code, names in rows.items():
            obj = current.get(code)
            if obj is not None and any(getattr(obj, k) != v for k, v in names.items()):
                for k, v in names.items():
                    setattr(obj, k, v)
                changed.append(obj)
        gone = [code for code in current if code not in rows]

        Ubigeo.objects.bulk_create(new, batch_size=500)
        Ubigeo.objects.bulk_update(changed, list(FIELDS), batch_size=500)
        Ubigeo.objects.filter(codigo__in=gone).delete()
        if new or changed or gone:
            # Se invalida la caché ahora (este proceso) y otra vez al confirmar (por si otro proceso la llenó entretanto).
            ubigeos.bump_version()
            transaction.on_commit(ubigeos.bump_version)

        deps = len({c[:2] for c in rows})
        provs = len({c[:4] for c in rows})
        self.stdout.write(
            f"Ubigeos: {len(rows)} distritos, {provs} provincias, {deps} departamentos "
            f"({len(new)} nuevos, {len(changed)} actualizados, {len(gone)} quitados)."
        )
