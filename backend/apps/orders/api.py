import uuid

from django.db.models import Prefetch
from django.shortcuts import get_object_or_404
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.generics import RetrieveAPIView
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.cart.api import get_cart
from apps.core import antispam
from apps.core.api import CsrfProtectedMixin, ScopedThrottleMixin
from apps.core.ip import client_ip
from apps.core.throttling import AnonThrottle
from apps.payments.models import Payment

from .attribution import analytics_id, clean_origin
from .checkout import CheckoutError, create_order_from_cart
from .models import Order, OrderItem, OrderStatusHistory
from .whatsapp import order_whatsapp


class OrderItemSerializer(serializers.ModelSerializer):
    # Datos públicos del catálogo para los eventos de ecommerce (mismo item_id que en la tienda).
    producto_slug = serializers.CharField(source="variante.producto.slug", read_only=True)
    producto_nombre = serializers.CharField(source="variante.producto.nombre", read_only=True)

    class Meta:
        model = OrderItem
        fields = ("nombre_snapshot", "sku_snapshot", "precio_unitario", "cantidad", "producto_slug", "producto_nombre")


def order_items_prefetch():
    return Prefetch("items", queryset=OrderItem.objects.select_related("variante__producto"))


class OrderHistorySerializer(serializers.ModelSerializer):
    class Meta:
        model = OrderStatusHistory
        fields = ("estado_nuevo", "creado_en")


class OrderPaymentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Payment
        fields = ("metodo", "monto", "estado", "es_adelanto", "creado_en")


class OrderSerializer(serializers.ModelSerializer):
    token = serializers.UUIDField(source="public_token", read_only=True)
    numero = serializers.IntegerField(source="id", read_only=True)
    items = OrderItemSerializer(many=True, read_only=True)
    historial = OrderHistorySerializer(many=True, read_only=True)
    pagos = OrderPaymentSerializer(many=True, read_only=True)
    monto_a_cobrar = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)
    por_pagar = serializers.DecimalField(source="amount_due", max_digits=10, decimal_places=2, read_only=True)
    ref_analitica = serializers.SerializerMethodField()

    def get_ref_analitica(self, obj):
        return analytics_id(obj)

    envio = serializers.SerializerMethodField()

    def get_envio(self, obj):
        d = obj.envio_detalle or {}
        return {
            "nombre": d.get("tarifa", ""), "courier": d.get("courier", ""), "plazo_dias": d.get("plazo_dias"),
            "pago_en_destino": bool(d.get("pago_en_destino")),
        }

    class Meta:
        model = Order
        fields = (
            "numero", "token", "estado", "tipo_venta", "subtotal_pen", "descuento_pen", "envio_pen", "total_pen", "adelanto_pen", "saldo_pen",
            "monto_a_cobrar", "por_pagar", "metodo_entrega", "envio", "expira_en", "creado_en", "items", "historial", "pagos",
            "ref_analitica",
        )


class MyOrderViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """Pedidos de la clienta autenticada. El queryset se filtra por propietaria (sin IDOR)."""

    serializer_class = OrderSerializer
    permission_classes = [IsAuthenticated]
    lookup_field = "public_token"
    filter_backends = []

    def get_queryset(self):
        return (
            Order.objects.filter(cliente__user=self.request.user)
            .prefetch_related(order_items_prefetch(), "historial", "pagos")
            .order_by("-creado_en")
        )


class TrackOrderView(RetrieveAPIView):
    """Seguimiento de una invitada: el token UUID del pedido hace de secreto."""

    serializer_class = OrderSerializer
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [AnonThrottle]
    lookup_field = "public_token"
    queryset = Order.objects.select_related("cliente").prefetch_related(order_items_prefetch(), "historial", "pagos")

    def retrieve(self, request, *args, **kwargs):
        # El mensaje de WhatsApp va con el pedido: la página lo usa en sus botones sin otra llamada.
        order = self.get_object()
        return Response({**self.get_serializer(order).data, "whatsapp": order_whatsapp(order)})


class OrderWhatsappView(RetrieveAPIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [AnonThrottle]

    def get(self, request, public_token):
        order = get_object_or_404(Order.objects.prefetch_related("items").select_related("cliente"), public_token=public_token)
        return Response(order_whatsapp(order))


class AddressDataSerializer(serializers.Serializer):
    departamento = serializers.CharField(max_length=60)
    provincia = serializers.CharField(max_length=60)
    distrito = serializers.CharField(max_length=60)
    direccion = serializers.CharField(max_length=255)
    referencia = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
    ubigeo = serializers.RegexField(r"^\d{6}$", required=False, allow_blank=True, default="", error_messages={"invalid": "Elige tu distrito de la lista."})


class OriginField(serializers.Field):
    """UTM y página de llegada: se limpian y recortan, nunca hacen fallar la compra."""

    def to_internal_value(self, data):
        return clean_origin(data)

    def to_representation(self, value):
        return value


class CheckoutSerializer(serializers.Serializer):
    nombre = serializers.CharField(max_length=120)
    telefono = serializers.RegexField(r"^\+?[0-9 ]{7,15}$", max_length=20, error_messages={"invalid": "Ingresa un teléfono válido."})
    email = serializers.EmailField(required=False, allow_blank=True, default="")
    metodo_entrega = serializers.ChoiceField(choices=Order.Entrega.choices)
    tarifa_id = serializers.IntegerField(required=False)
    zona_id = serializers.IntegerField(required=False)  # nombre anterior de tarifa_id; se acepta por compatibilidad
    direccion = AddressDataSerializer(required=False)
    notas = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")
    doc_tipo = serializers.ChoiceField(choices=["DNI", "RUC"], required=False, allow_blank=True, default="")
    doc_numero = serializers.CharField(max_length=15, required=False, allow_blank=True, default="")
    acepta_privacidad = serializers.BooleanField()
    acepta_terminos = serializers.BooleanField()
    acepta_marketing = serializers.BooleanField(required=False, default=False)
    origen = OriginField(required=False, allow_null=True, default=dict)

    def validate_acepta_privacidad(self, value):
        if not value:
            raise serializers.ValidationError("Debes aceptar la política de privacidad.")
        return value

    def validate_acepta_terminos(self, value):
        if not value:
            raise serializers.ValidationError("Debes aceptar los términos y condiciones.")
        return value

    def validate(self, attrs):
        if attrs["metodo_entrega"] != Order.Entrega.RECOJO and not attrs.get("direccion"):
            raise serializers.ValidationError({"direccion": "Indica la dirección de entrega."})
        legacy = attrs.pop("zona_id", None)
        attrs.setdefault("tarifa_id", legacy)
        if attrs["tarifa_id"] is None:
            raise serializers.ValidationError({"tarifa_id": "Elige cómo quieres recibir tu pedido."})
        return attrs


class CheckoutView(CsrfProtectedMixin, ScopedThrottleMixin, APIView):
    permission_classes = [AllowAny]
    throttle_scope = "checkout"

    def post(self, request):
        if antispam.honeypot_filled(request.data):
            antispam.log_honeypot(request)
            # Parece un pedido creado, pero no se crea nada ni se reserva stock.
            return Response({"token": str(uuid.uuid4()), "estado": Order.Estado.PENDIENTE_PAGO}, status=status.HTTP_201_CREATED)
        s = CheckoutSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        if error := antispam.check_turnstile(request):
            return error
        cart = get_cart(request)
        try:
            order = create_order_from_cart(cart, s.validated_data, user=request.user, ip=client_ip(request))
        except CheckoutError as exc:
            return Response({"detail": str(exc), "code": exc.code}, status=exc.status)
        order = Order.objects.prefetch_related(order_items_prefetch(), "historial", "pagos").get(pk=order.pk)
        return Response({**OrderSerializer(order).data, "whatsapp": order_whatsapp(order)}, status=status.HTTP_201_CREATED)
