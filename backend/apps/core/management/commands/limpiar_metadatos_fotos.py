from collections import Counter

from django.apps import apps
from django.conf import settings
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand

from apps.core.fields import ImagenSinMetadatosField
from apps.core.imagenes import ImagenInvalida, limpiar_imagen, necesita_limpieza


def campos_de_imagen():
    """Todos los campos ImagenSinMetadatosField del proyecto (fotos de producto, reseñas y comprobantes)."""
    for model in apps.get_models():
        for field in model._meta.concrete_fields:
            if isinstance(field, ImagenSinMetadatosField):
                yield model, field


class Command(BaseCommand):
    help = (
        "Regraba sin metadatos (GPS, celular, fecha, XMP, IPTC, comentarios) las fotos y comprobantes ya guardados, "
        "cada uno en su almacenamiento (disco, carpeta privada o Supabase Storage). Las que ya están limpias no se "
        "tocan, así que se puede repetir. Cada foto limpia se guarda con un nombre nuevo, la base pasa a apuntar a "
        "ella y recién entonces se borra la original. Ver docs/guia-fotos.md."
    )

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Solo cuenta cuántas limpiaría, sin escribir ni borrar nada.")

    def handle(self, *args, **options):
        dry = options["dry_run"]
        lado_max = settings.MAX_IMAGE_SIDE_PX
        stats = Counter()
        for model, field in campos_de_imagen():
            etiqueta = f"{model._meta.label}.{field.name}"
            storage = field.storage
            nombres = model._default_manager.exclude(**{field.attname: ""}).order_by(field.attname)
            # Lista cerrada antes de empezar: el bucle cambia los nombres de esta misma columna.
            for nombre in list(nombres.values_list(field.attname, flat=True).distinct()):
                stats["revisadas"] += 1
                if not storage.exists(nombre):
                    stats["no encontradas"] += 1
                    self.stderr.write(f"NO ENCONTRADA ({etiqueta}): {nombre}")
                    continue
                with storage.open(nombre, "rb") as fh:
                    datos = fh.read()
                try:
                    if not necesita_limpieza(datos, lado_max=lado_max):
                        stats["ya estaban limpias"] += 1
                        continue
                    limpia = limpiar_imagen(datos, lado_max=lado_max)
                except ImagenInvalida:
                    stats["no son imagen válida"] += 1
                    self.stderr.write(f"NO ES IMAGEN VÁLIDA ({etiqueta}): {nombre}")
                    continue
                if dry:
                    stats["por limpiar"] += 1
                    self.stdout.write(f"(simulado) por limpiar: {nombre}")
                    continue
                nuevo = self._reemplazar(model, field, storage, nombre, limpia)
                stats["limpiadas"] += 1
                self.stdout.write(f"limpiada: {nombre} → {nuevo}")
                try:
                    storage.delete(nombre)
                except Exception as exc:  # noqa: BLE001 - la base ya apunta a la limpia; se avisa para borrarla a mano
                    stats["originales sin borrar"] += 1
                    self.stderr.write(f"NO SE PUDO BORRAR LA ORIGINAL ({etiqueta}): {nombre} ({exc.__class__.__name__}). Bórrala a mano.")

        resumen = ", ".join(f"{k}: {v}" for k, v in sorted(stats.items())) or "no hay fotos registradas"
        self.stdout.write(self.style.SUCCESS(f"{'Simulación' if dry else 'Listo'} → {resumen}"))

    @staticmethod
    def _reemplazar(model, field, storage, nombre, limpia):
        """Guarda la limpia con nombre nuevo y apunta la base a ella; el original se borra después, así nunca queda un
        registro sin archivo. Nombre nuevo porque las fotos públicas se cachean como inmutables: una URL no cambia
        de contenido. `update()` no toca `actualizado_en`."""
        registros = model._default_manager.filter(**{field.attname: nombre})
        nuevo = field.generate_filename(registros.first(), f"imagen{limpia.extension}")
        guardado = storage.save(nuevo, ContentFile(limpia.contenido), max_length=field.max_length)
        registros.update(**{field.attname: guardado})
        return guardado
