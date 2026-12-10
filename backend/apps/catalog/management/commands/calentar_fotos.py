from collections import defaultdict

from django.core.management.base import BaseCommand

from apps.catalog.models import Product, ProductImage
from apps.integrations import fotos
from apps.integrations.tasks import calentar_fotos

VISIBLES = (Product.Estado.PUBLICADO, Product.Estado.AGOTADO)


class Command(BaseCommand):
    help = (
        "Deja convertidas en la caché de Next las fotos de los productos que se ven en la tienda, en todos los anchos "
        "y formatos que pide (apps/integrations/fotos.py). Lo que ya estaba listo se salta casi sin costo."
    )

    def add_arguments(self, parser):
        parser.add_argument("--todas", action="store_true", help="Incluye los productos en borrador.")
        parser.add_argument(
            "--en-cola", action="store_true",
            help="Se lo deja al worker, una tarea por producto, y termina al instante (lo usa scripts/deploy.sh).",
        )

    def handle(self, *args, **options):
        imagenes = ProductImage.objects.select_related("producto").order_by("producto_id", "orden", "id")
        if not options["todas"]:
            imagenes = imagenes.filter(producto__estado__in=VISIBLES)
        por_producto = defaultdict(list)
        for img in imagenes:
            if img.imagen:
                por_producto[img.producto_id].append(img.imagen.url)
        total_fotos = sum(len(rutas) for rutas in por_producto.values())

        if options["en_cola"]:
            for rutas in por_producto.values():
                calentar_fotos.delay(rutas)
            self.stdout.write(self.style.SUCCESS(f"Fotos en cola para el worker: {total_fotos} (productos: {len(por_producto)})."))
            return

        versiones = fallas = 0
        segundos = 0.0
        for n, rutas in enumerate(por_producto.values(), start=1):
            r = fotos.calentar(rutas)
            versiones += r["versiones"]
            fallas += r["fallas"]
            segundos += r["segundos"]
            self.stdout.write(f"  {n}/{len(por_producto)} productos · {r['segundos']} s")
        resumen = f"Fotos: {total_fotos} · versiones listas: {versiones} · fallas: {fallas} · {segundos:.0f} s"
        self.stdout.write(self.style.WARNING(resumen) if fallas else self.style.SUCCESS(resumen))
