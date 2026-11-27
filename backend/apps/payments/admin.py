from django.contrib import admin, messages
from django.utils.html import format_html

from apps.core.admin_mixins import AuditedAdminMixin
from apps.core.audit import log_action
from apps.core.models import AuditLog

from . import services
from .comprobantes import comprobante_url
from .models import BankAccount, Payment, PaymentEvent


@admin.register(Payment)
class PaymentAdmin(AuditedAdminMixin, admin.ModelAdmin):
    list_display = ("id", "creado_en", "pedido", "proveedor", "metodo", "monto", "estado", "ver_comprobante")
    list_filter = ("estado", "proveedor", "metodo")
    search_fields = ("pedido__id", "external_id", "idempotency_key")
    actions = ["aprobar", "rechazar"]
    readonly_fields = [f.name for f in Payment._meta.fields if f.name not in ("nota", "comprobante")] + ["ver_comprobante"]
    exclude = ("comprobante",)

    @admin.display(description="comprobante")
    def ver_comprobante(self, obj):
        # Vista protegida (revisa permisos y 2FA); el archivo no tiene URL pública.
        url = comprobante_url(obj)
        if not url:
            return "—"
        return format_html(
            '<a href="{0}" target="_blank" rel="noopener noreferrer"><img src="{0}" style="height:80px;width:80px;object-fit:cover;border-radius:4px" alt="Comprobante"></a>',
            url,
        )

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.action(description="Aprobar pagos seleccionados", permissions=["change"])
    def aprobar(self, request, queryset):
        for payment in queryset:
            try:
                services.approve_payment(payment, user=request.user)
            except services.PaymentError as exc:
                self.message_user(request, f"Pago {payment.pk}: {exc}", messages.ERROR)
                continue
            log_action(request, AuditLog.Accion.ACCION, payment, cambios={"accion": "aprobar_pago"})
            self.message_user(request, f"Pago {payment.pk} aprobado.", messages.SUCCESS)

    @admin.action(description="Rechazar pagos seleccionados", permissions=["change"])
    def rechazar(self, request, queryset):
        for payment in queryset:
            try:
                services.reject_payment(payment, user=request.user, nota="Rechazado desde el admin")
            except services.PaymentError as exc:
                self.message_user(request, f"Pago {payment.pk}: {exc}", messages.ERROR)
                continue
            log_action(request, AuditLog.Accion.ACCION, payment, cambios={"accion": "rechazar_pago"})


@admin.register(PaymentEvent)
class PaymentEventAdmin(admin.ModelAdmin):
    list_display = ("recibido_en", "proveedor", "tipo", "event_id", "procesado")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(BankAccount)
class BankAccountAdmin(AuditedAdminMixin, admin.ModelAdmin):
    list_display = ("banco", "etiqueta", "numero", "cci", "titular", "activa", "orden")
    list_filter = ("banco", "activa")
