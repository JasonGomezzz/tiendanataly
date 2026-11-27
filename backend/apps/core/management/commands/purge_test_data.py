from django.core.management.base import BaseCommand, CommandError

from apps.core.purge import PurgeError, purge_test_data
from apps.inventory.services import audit_stock


class Command(BaseCommand):
    help = (
        "Borra los datos de prueba antes de abrir la tienda: pedidos, pagos y comprobantes (con sus archivos), "
        "clientas, consentimientos, carritos, reclamaciones y eventos salientes. No toca productos, stock físico, "
        "usuarios staff ni ajustes. Úsalo una sola vez, antes del lanzamiento."
    )

    def add_arguments(self, parser):
        mode = parser.add_mutually_exclusive_group(required=True)
        mode.add_argument("--dry-run", action="store_true", help="Solo cuenta lo que se borraría; no cambia nada.")
        mode.add_argument("--confirm", action="store_true", help="Borra de verdad, en una sola transacción.")

    def handle(self, *args, **options):
        dry_run = options["dry_run"]
        try:
            report = purge_test_data(dry_run=dry_run)
        except PurgeError as exc:
            raise CommandError(str(exc)) from exc

        title = "Se borraría (--dry-run: no se borró nada):" if dry_run else "Se borró:"
        self.stdout.write(title)
        width = max(len(name) for name in report.counts)
        for name, count in report.counts.items():
            self.stdout.write(f"  {name.ljust(width)}  {count}")

        verb = "Se liberarían" if dry_run else "Se liberaron"
        self.stdout.write(f"{verb} {report.reservas_activas} reservas activas ({report.unidades_reservadas} unidades) con su movimiento en el libro.")
        if report.vendidas_por_sku:
            self.stdout.write(self.style.WARNING(
                "Unidades que pedidos de prueba ya descontaron del stock físico (NO se devuelven solas; si no se entregaron, "
                "haz un ajuste con motivo en /admin → Productos):"
            ))
            for sku, units in report.vendidas_por_sku.items():
                self.stdout.write(f"  {sku}: {units}")
        for name in report.archivos_no_borrados:
            self.stderr.write(f"No se pudo borrar el archivo {name}: bórralo a mano de media/.")
        self.stdout.write("No se tocan: productos, stock físico, usuarios staff, ajustes, cuentas bancarias, zonas de envío ni auditoría.")

        problems = audit_stock()
        if problems:
            for problem in problems:
                self.stderr.write(problem)
            message = "El stock no cuadra con el libro de movimientos: corrígelo antes de limpiar."
            if dry_run:
                self.stderr.write(self.style.WARNING(message))
                return
            raise CommandError(message)
        if dry_run:
            self.stdout.write(self.style.SUCCESS("Para borrar de verdad: python manage.py purge_test_data --confirm"))
        else:
            self.stdout.write(self.style.SUCCESS("Listo. audit_stock: stock consistente con los movimientos."))
