from decimal import Decimal

from django.http import Http404
from django.utils.cache import patch_cache_control
from rest_framework import serializers, status, viewsets
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.catalog.models import Product, ProductVariant
from apps.core.api import ScopedThrottleMixin
from apps.pricing.promos import cart_discount

from . import ubigeo as ubigeos
from .models import ShippingRate
from .services import option_payload, quote_for

MAX_LINES = 50
MAX_QTY = 10
SELLABLE = (Product.Estado.PUBLICADO, Product.Estado.AGOTADO)


class ShippingRateSerializer(serializers.ModelSerializer):
    class Meta:
        model = ShippingRate
        fields = ("id", "nombre", "metodo", "costo", "courier", "instrucciones", "alcance", "plazo_dias")


class ShippingRateViewSet(viewsets.ReadOnlyModelViewSet):
    """Listado público de tarifas activas (lo usaba el checkout anterior). El checkout ahora cotiza por ubigeo."""

    queryset = ShippingRate.objects.filter(activa=True)
    serializer_class = ShippingRateSerializer
    permission_classes = [AllowAny]
    pagination_class = None
    filter_backends = []


ShippingZoneViewSet = ShippingRateViewSet  # nombre anterior


class QuoteItemSerializer(serializers.Serializer):
    variante_id = serializers.IntegerField(min_value=1)
    cantidad = serializers.IntegerField(min_value=1, max_value=MAX_QTY)


class QuoteRequestSerializer(serializers.Serializer):
    ubigeo = serializers.RegexField(r"^\d{6}$", required=False, allow_blank=True, default="", error_messages={"invalid": "El ubigeo tiene 6 dígitos."})
    items = QuoteItemSerializer(many=True, max_length=MAX_LINES)


class ShippingQuoteView(ScopedThrottleMixin, APIView):
    """Opciones de entrega para un distrito y los productos de la bolsa: método, courier, costo y plazo.

    Solo calcula: el checkout vuelve a cotizar en el servidor al crear el pedido.
    """

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = "shipping_quote"

    def post(self, request):
        s = QuoteRequestSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        code = s.validated_data["ubigeo"]
        loaded = ubigeos.loaded()
        place = ubigeos.get(code) if code else None
        if code and loaded and place is None:
            return Response({"ubigeo": "No encontramos ese distrito."}, status=status.HTTP_400_BAD_REQUEST)

        qty = {}
        for item in s.validated_data["items"]:
            qty[item["variante_id"]] = min(qty.get(item["variante_id"], 0) + item["cantidad"], MAX_QTY)
        variants = ProductVariant.objects.select_related("producto").filter(pk__in=qty, activo=True, producto__estado__in=SELLABLE)
        lines = [(v, qty[v.pk]) for v in variants if v.producto.precio_venta_pen]
        subtotal = sum((v.producto.precio_venta_pen * n for v, n in lines), Decimal("0"))
        descuento, _ = cart_discount([(v.producto, n, v.producto.precio_venta_pen) for v, n in lines])

        # Sin distrito solo hay recojo, salvo que la tabla de ubigeos no esté cargada (entonces valen las tarifas generales).
        include_delivery = bool(code) or not loaded
        result = quote_for(code, lines, subtotal - descuento, include_delivery=include_delivery)
        envio_disponible = ShippingRate.objects.filter(activa=True).exclude(metodo=ShippingRate.Metodo.RECOJO).exists()

        mensaje = ""
        if not include_delivery:
            mensaje = "Elige tu distrito para ver el costo y el plazo del envío."
        elif not result.envios:
            lugar = f"{place['distrito']} ({place['provincia']}, {place['departamento']})" if place else "tu distrito"
            mensaje = (
                f"Todavía no tenemos envío a {lugar}. Puedes elegir recojo o escribirnos por WhatsApp para coordinar."
                if result.recojos else f"Todavía no tenemos envío a {lugar}. Escríbenos por WhatsApp para coordinar la entrega."
            )
        return Response({
            "destino": place,
            "opciones": [option_payload(o) for o in result.opciones],
            "envio_disponible": envio_disponible,
            "peso_kg": str(result.peso_kg),
            "peso_estimado": result.peso_estimado,
            "mensaje": mensaje,
        })


class UbigeoBase(APIView):
    """Listas para el selector en cascada. Cambian muy poco: caché en el servidor y en el navegador (1 día)."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        if response.status_code == 200:
            patch_cache_control(response, public=True, max_age=60 * 60 * 24)
        return response


class DepartamentosView(UbigeoBase):
    def get(self, request):
        return Response(ubigeos.departamentos())


class ProvinciasView(UbigeoBase):
    def get(self, request, dep):
        rows = ubigeos.provincias(dep)
        if not rows:
            raise Http404
        return Response(rows)


class DistritosView(UbigeoBase):
    def get(self, request, prov):
        rows = ubigeos.distritos(prov)
        if not rows:
            raise Http404
        return Response(rows)


class UbigeoDetailView(UbigeoBase):
    def get(self, request, codigo):
        place = ubigeos.get(codigo)
        if place is None:
            raise Http404
        return Response(place)
