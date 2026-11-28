"""Vistas de pagos para el panel /admin que no caben en apps/core/staff_api.py."""
from django.shortcuts import get_object_or_404

from apps.core.staff_api import StaffView

from .comprobantes import comprobante_response
from .models import Payment


class PaymentProofView(StaffView):
    """Comprobante de un pago. Mismo permiso que ver pagos en el panel: Administradora y superusuario, con 2FA.

    Staff (sin `payments.view_payment`), clientas y visitantes reciben 403.
    """

    perm_map = {"GET": ["payments.view_payment"]}

    def get(self, request, pk):
        return comprobante_response(get_object_or_404(Payment, pk=pk))
