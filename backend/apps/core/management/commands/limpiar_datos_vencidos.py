from django.core.exceptions import ImproperlyConfigured
from django.core.management.base import BaseCommand, CommandError

from apps.core import retencion


class Command(BaseCommand):
    help = (
        "Borra o anonimiza los datos personales que ya no hacen falta (Ley 29733): carritos sin actividad, sesiones "
        "vencidas, eventos salientes y de pago antiguos, archivos de comprobantes rechazados y datos de pedidos "
        "expirados o cancelados sin pago. Corre sola cada día con Celery beat; plazos en RETENCION_*."
    )

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Solo cuenta lo que se borraría o anonimizaría; no cambia nada.")

    def handle(self, *args, **options):
        dry_run = options["dry_run"]
        try:
            resultado = retencion.limpiar_datos_vencidos(dry_run=dry_run)
            plazos = retencion.plazos()
        except ImproperlyConfigured as exc:
            raise CommandError(str(exc)) from exc

        self.stdout.write("Se borraría o anonimizaría (--dry-run: no se cambió nada):" if dry_run else "Se borró o anonimizó:")
        width = max(len(nombre) for nombre in retencion.REGLAS.values())
        for clave, nombre in retencion.REGLAS.items():
            self.stdout.write(f"  {nombre.ljust(width)}  {resultado.conteos[clave]}")
        for pk in resultado.comprobantes_con_error:
            self.stderr.write(f"No se pudo borrar el archivo del comprobante del pago {pk}: se reintenta en la próxima limpieza.")

        self.stdout.write(
            "Plazos (días): carritos {carritos_dias}, eventos salientes {outbox_dias}, eventos de pago {eventos_pago_dias}, "
            "comprobantes rechazados {comprobantes_rechazados_dias}, pedidos sin pago {pedidos_sin_pago_dias}.".format(**plazos)
        )
        self.stdout.write(
            "No se tocan: pedidos pagados, comprobantes aprobados ni pagos en revisión (respaldo contable; "
            "su plazo lo define el contador)."
        )
        if dry_run:
            self.stdout.write(self.style.SUCCESS("Para aplicarlo ahora: python manage.py limpiar_datos_vencidos"))
        else:
            self.stdout.write(self.style.SUCCESS("Listo."))
