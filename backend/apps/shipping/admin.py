from django.contrib import admin

from apps.core.admin_mixins import AuditedAdminMixin

from .models import ShippingRate, Ubigeo


@admin.register(ShippingRate)
class ShippingRateAdmin(AuditedAdminMixin, admin.ModelAdmin):
    list_display = ("nombre", "metodo", "alcance", "courier", "costo", "peso_base_kg", "costo_kg_adicional", "plazo_dias", "envio_gratis_desde", "pago_en_destino", "activa", "orden")
    list_filter = ("metodo", "activa", "courier")
    search_fields = ("nombre", "alcance", "courier")


@admin.register(Ubigeo)
class UbigeoAdmin(admin.ModelAdmin):
    """Solo lectura: la tabla se carga con `python manage.py load_ubigeo`."""

    list_display = ("codigo", "departamento", "provincia", "distrito")
    search_fields = ("codigo", "distrito", "provincia", "departamento")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
