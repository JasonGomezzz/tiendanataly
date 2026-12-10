from collections import Counter
from pathlib import Path, PurePosixPath

from django.apps import apps
from django.conf import settings
from django.core.files import File
from django.core.management.base import BaseCommand, CommandError

# Todos los archivos subidos de la tienda: (modelo, campo).
FILE_FIELDS = [
    ("catalog.ProductImage", "imagen"),
    ("catalog.Review", "foto"),
    ("payments.Payment", "comprobante"),
]


class Command(BaseCommand):
    help = (
        "Copia las fotos y comprobantes que figuran en la base desde carpetas locales al almacenamiento "
        "configurado: un almacenamiento S3 compatible (MEDIA_STORAGE=s3) o, con disco local, la carpeta privada de "
        "comprobantes. No borra nada salvo que se pida --borrar-comprobantes-publicos. Ver docs/despliegue.md, sección 4."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--origen", action="append", required=True,
            help="Carpeta donde están hoy los archivos (se puede repetir): /app/media y /app/private_media.",
        )
        parser.add_argument("--dry-run", action="store_true", help="Solo muestra qué haría, sin copiar ni borrar.")
        parser.add_argument(
            "--borrar-comprobantes-publicos", action="store_true",
            help="Después de copiar cada comprobante a su destino privado, borra la copia que quedó en MEDIA_ROOT (carpeta pública).",
        )

    def handle(self, *args, **options):
        origins = [Path(o) for o in options["origen"]]
        for origin in origins:
            if not origin.is_dir():
                raise CommandError(f"No existe la carpeta de origen {origin}.")
        dry, borrar = options["dry_run"], options["borrar_comprobantes_publicos"]
        public_root = Path(settings.MEDIA_ROOT).resolve()
        stats = Counter()

        for label, field_name in FILE_FIELDS:
            model = apps.get_model(label)
            storage = model._meta.get_field(field_name).storage
            names = model.objects.exclude(**{field_name: ""}).values_list(field_name, flat=True).distinct()
            for name in names.iterator():
                source = self._find(origins, name)
                if storage.exists(name):
                    stats["ya estaban en destino"] += 1
                elif source is None:
                    stats["no encontrados"] += 1
                    self.stderr.write(f"NO ENCONTRADO ({label}.{field_name}): {name}")
                    continue
                else:
                    if not dry:
                        with source.open("rb") as fh:
                            saved = storage.save(name, File(fh, name=PurePosixPath(name).name))
                        if saved != name:
                            raise CommandError(f"El destino guardó {name} como {saved}: revisa el almacenamiento antes de seguir.")
                    stats["copiados"] += 1
                    self.stdout.write(f"{'(simulado) ' if dry else ''}copiado: {name}")

                # Un comprobante que quedó en la carpeta pública (versiones anteriores) se borra solo si ya está en su destino.
                if (
                    borrar and field_name == "comprobante" and source is not None
                    and source.resolve().is_relative_to(public_root) and not self._is_destination(storage, name, source)
                    and (dry or storage.exists(name))
                ):
                    if not dry:
                        source.unlink()
                    stats["comprobantes públicos borrados"] += 1

        resumen = ", ".join(f"{k}: {v}" for k, v in sorted(stats.items())) or "no hay archivos registrados"
        self.stdout.write(self.style.SUCCESS(f"{'Simulación' if dry else 'Listo'} → {resumen}"))
        if stats["no encontrados"]:
            self.stdout.write(self.style.WARNING("Hay archivos en la base que no están en las carpetas de origen (ver arriba)."))

    @staticmethod
    def _is_destination(storage, name, source):
        """True si el origen ES el archivo del destino (disco mal configurado): nunca se borra la única copia."""
        try:
            return Path(storage.path(name)).resolve() == source
        except NotImplementedError:  # S3: no hay ruta local
            return False

    @staticmethod
    def _find(origins, name):
        for origin in origins:
            root = origin.resolve()
            candidate = (root / name).resolve()
            if candidate.is_relative_to(root) and candidate.is_file():
                return candidate
        return None
