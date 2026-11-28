"""Entrega de comprobantes de pago: nunca por URL pública, siempre después de revisar permisos en Django.

- Disco local: Django lee el archivo de la carpeta privada y lo entrega.
- Bucket privado (Supabase Storage por S3): Django redirige a una URL firmada que vence en
  COMPROBANTES_URL_EXPIRA segundos. Se genera en cada pedido, solo para quien pasó la vista protegida.
"""
import mimetypes
from pathlib import PurePosixPath

from django.conf import settings
from django.http import FileResponse, Http404, HttpResponseRedirect
from django.urls import reverse


def comprobante_url(payment):
    """Ruta protegida del panel para ver el comprobante (o None si el pago no tiene)."""
    if not payment.comprobante:
        return None
    return reverse("admin-payment-comprobante", kwargs={"pk": payment.pk})


def comprobante_response(payment):
    field = payment.comprobante
    if not field:
        raise Http404("Este pago no tiene comprobante.")
    storage, name = field.storage, field.name
    if getattr(storage, "querystring_auth", False):
        response = HttpResponseRedirect(storage.url(name, expire=settings.COMPROBANTES_URL_EXPIRA))
    else:
        if not storage.exists(name):
            raise Http404("No se encontró el archivo del comprobante.")
        ext = PurePosixPath(name).suffix.lower()
        response = FileResponse(
            storage.open(name, "rb"),
            content_type=mimetypes.types_map.get(ext, "application/octet-stream"),
            filename=f"comprobante-{payment.pk}{ext}",
        )
    # Datos personales: que ningún caché (navegador, proxy) se quede con una copia ni con la URL firmada.
    response["Cache-Control"] = "private, no-store"
    response["Referrer-Policy"] = "no-referrer"
    return response
