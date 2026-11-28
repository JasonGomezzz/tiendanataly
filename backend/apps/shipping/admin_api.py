"""Tarifas de envío en el panel /admin (Next.js). Solo la Administradora: permisos de Django `shipping.*_shippingrate`."""
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response

from apps.core.audit import log_action
from apps.core.models import AuditLog
from apps.core.staff_api import StaffView, audit
from apps.orders.models import Order

from .models import ShippingRate
from .rates_admin import CsvImportError, RateSerializer, export_csv, import_rates, used_ids


class RateListView(StaffView):
    perm_map = {"GET": ["shipping.view_shippingrate"], "POST": ["shipping.add_shippingrate"]}

    def get(self, request):
        rates = ShippingRate.objects.all()
        return Response(RateSerializer(rates, many=True, context={"usadas": used_ids()}).data)

    def post(self, request):
        s = RateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        rate = s.save()
        audit(request, AuditLog.Accion.CREAR, rate)
        return Response(RateSerializer(rate).data, status=status.HTTP_201_CREATED)


class RateDetailView(StaffView):
    perm_map = {"PATCH": ["shipping.change_shippingrate"], "DELETE": ["shipping.delete_shippingrate"]}

    def patch(self, request, pk):
        rate = get_object_or_404(ShippingRate, pk=pk)
        s = RateSerializer(rate, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        s.save()
        audit(request, AuditLog.Accion.EDITAR, rate, campos=sorted(s.validated_data.keys()))
        return Response(RateSerializer(rate).data)

    def delete(self, request, pk):
        rate = get_object_or_404(ShippingRate, pk=pk)
        if Order.objects.filter(zona_envio=rate).exists():
            return Response(
                {"detail": "Esta tarifa ya se usó en pedidos: desactívala en lugar de borrarla para no perder el historial."},
                status=status.HTTP_409_CONFLICT,
            )
        audit(request, AuditLog.Accion.ELIMINAR, rate)
        rate.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class RateExportView(StaffView):
    perm_map = {"GET": ["shipping.view_shippingrate"]}

    def get(self, request):
        response = HttpResponse(export_csv(ShippingRate.objects.all()), content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="tarifas-envio-{timezone.localdate().isoformat()}.csv"'
        return response


class RateImportView(StaffView):
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    perm_map = {"POST": ["shipping.add_shippingrate", "shipping.change_shippingrate"]}

    def post(self, request):
        upload = request.FILES.get("archivo")
        if upload is None:
            return Response({"detail": "Elige el archivo CSV con las tarifas."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            result = import_rates(upload.read())
        except CsvImportError as exc:
            return Response(
                {"detail": f"No se importó nada. Corrige {'este error' if len(exc.errors) == 1 else 'estos errores'} y vuelve a subir el archivo.", "errores": exc.errors[:100]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        log_action(request, AuditLog.Accion.ACCION, modelo=ShippingRate._meta.label, cambios={"accion": "importar_tarifas", **result})
        return Response(result)
