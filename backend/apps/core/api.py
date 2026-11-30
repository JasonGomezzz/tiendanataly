from django.conf import settings
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle, ScopedRateThrottle, UserRateThrottle
from rest_framework.views import APIView

from .models import StoreSettings


class CsrfProtectedMixin:
    """DRF solo exige CSRF a usuarios ya autenticados. Las vistas de login/registro la exigen
    siempre para evitar 'login CSRF' (que alguien meta a la víctima en otra cuenta)."""

    @method_decorator(csrf_protect)
    def dispatch(self, *args, **kwargs):
        return super().dispatch(*args, **kwargs)


class ScopedThrottleMixin:
    throttle_classes = [AnonRateThrottle, UserRateThrottle, ScopedRateThrottle]


class PublicStoreSettingsSerializer(serializers.ModelSerializer):
    payments_provider = serializers.SerializerMethodField()
    culqi_public_key = serializers.SerializerMethodField()
    cuentas = serializers.SerializerMethodField()
    mapa_embed_key = serializers.SerializerMethodField()
    direcciones_google = serializers.SerializerMethodField()
    retencion = serializers.SerializerMethodField()
    registro_con_correo = serializers.SerializerMethodField()
    acceso_google = serializers.SerializerMethodField()

    def get_acceso_google(self, obj):
        # «Continuar con Google»: la tienda muestra el botón solo si esto es true y además tiene su client id.
        return bool(settings.GOOGLE_OAUTH_CLIENT_ID)

    def get_registro_con_correo(self, obj):
        # false con la verificación de correo activa y sin correo configurado: la tienda oculta el formulario de registro.
        from apps.accounts.emails import registro_con_correo_disponible

        return registro_con_correo_disponible()

    def get_retencion(self, obj):
        # Plazos de conservación (días) para la página de privacidad: así nunca dice otra cosa que la limpieza.
        from .retencion import plazos

        return plazos()

    def get_mapa_embed_key(self, obj):
        return settings.GOOGLE_MAPS_EMBED_KEY if obj.punto_recojo_direccion else ""

    def get_direcciones_google(self, obj):
        return bool(settings.GOOGLE_PLACES_KEY)

    def get_cuentas(self, obj):
        from apps.payments.models import BankAccount

        return list(BankAccount.objects.filter(activa=True).values("id", "banco", "etiqueta", "numero", "cci", "titular"))

    def get_payments_provider(self, obj):
        # Culqi solo se ofrece con el interruptor CULQI_ENABLED, PAYMENTS_PROVIDER=culqi Y llaves configuradas.
        from apps.payments.providers import card_payments_enabled

        return "culqi" if card_payments_enabled() else "manual_yape_plin"

    def get_culqi_public_key(self, obj):
        return settings.CULQI_PUBLIC_KEY if self.get_payments_provider(obj) == "culqi" else ""

    class Meta:
        model = StoreSettings
        fields = (
            "nombre_tienda", "whatsapp", "aviso_legal", "costo_envio_default", "pct_adelanto",
            "minutos_reserva", "yape_numero", "yape_titular", "plin_numero", "plin_titular", "payments_provider", "culqi_public_key", "cuentas",
            "punto_recojo_nombre", "punto_recojo_direccion", "mapa_embed_key", "direcciones_google", "retencion",
            "registro_con_correo", "acceso_google",
        )


class PublicStoreSettingsView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        return Response(PublicStoreSettingsSerializer(StoreSettings.load()).data)
