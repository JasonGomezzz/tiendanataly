import logging

from django.conf import settings
from django.contrib.auth import authenticate, get_user_model, login, logout
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ValidationError as DjangoValidationError
from django.contrib.auth.password_validation import validate_password
from django.db import IntegrityError, transaction
from django.http import Http404
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from django.views.decorators.csrf import ensure_csrf_cookie
from axes.handlers.proxy import AxesProxyHandler
from django_otp import devices_for_user, login as otp_login
from rest_framework import status, viewsets
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core import antispam
from apps.core.api import CsrfProtectedMixin, ScopedThrottleMixin
from apps.core.audit import log_action
from apps.core.ip import client_ip
from apps.core.models import AuditLog

from . import emails, google, verification
from .models import Consent, Customer
from .serializers import (
    AddressSerializer,
    CustomerSerializer,
    EmailVerificationResendSerializer,
    EmailVerifySerializer,
    GoogleLoginSerializer,
    LoginSerializer,
    PasswordResetConfirmSerializer,
    PasswordResetRequestSerializer,
    RegisterSerializer,
)

User = get_user_model()
logger = logging.getLogger(__name__)


def _reset_sent():
    vence = emails.duracion(settings.PASSWORD_RESET_TIMEOUT)
    return f"Si el correo tiene una cuenta, te enviamos un enlace para elegir una nueva contraseña. Vence en {vence}."


def _verificacion_pendiente(email):
    """Respuesta del registro mientras la clienta no confirma su correo (también la del honeypot)."""
    vence = emails.duracion(settings.EMAIL_VERIFICATION_TIMEOUT)
    return {
        "verificacion_pendiente": True,
        "email": str(email or "").strip().lower()[:254],
        "detail": f"Te enviamos un enlace para confirmar tu correo (vence en {vence}). Ábrelo y luego ingresa con tu contraseña.",
    }


REGISTRO_NO_DISPONIBLE = (
    "Por ahora no se pueden crear cuentas con correo y contraseña. Puedes comprar sin cuenta: "
    "al terminar te damos un enlace para seguir tu pedido."
)


def _reenvio_enviado():
    vence = emails.duracion(settings.EMAIL_VERIFICATION_TIMEOUT)
    return f"Si hay una cuenta por confirmar con ese correo, te enviamos un enlace nuevo. Vence en {vence}."


def _client_ip(request):
    return client_ip(request)


@method_decorator(ensure_csrf_cookie, name="dispatch")
class CsrfView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        return Response({"csrfToken": get_token(request)})


class SessionView(APIView):
    """¿Hay una sesión iniciada? Responde 200 también para visitantes, para que el navegador no registre
    un error 403 en cada página que solo quiere saber si hay una cuenta (cuenta, checkout, panel)."""

    permission_classes = [AllowAny]

    def get(self, request):
        user = request.user
        logged = bool(user and user.is_authenticated)
        return Response({"authenticated": logged, "is_staff": bool(logged and user.is_staff)})


class RegisterView(CsrfProtectedMixin, ScopedThrottleMixin, APIView):
    permission_classes = [AllowAny]
    throttle_scope = "register"

    @transaction.atomic
    def post(self, request):
        if not emails.registro_con_correo_disponible():
            # Verificación activa sin correo configurado: nadie recibiría el enlace. No se crea nada y se dice claro
            # (la tienda ya oculta el formulario: lo informa store-settings/public como registro_con_correo).
            return Response({"detail": REGISTRO_NO_DISPONIBLE, "registro_no_disponible": True}, status=status.HTTP_403_FORBIDDEN)
        if antispam.honeypot_filled(request.data):
            antispam.log_honeypot(request)
            # Parece una cuenta creada, pero no se crea ni se inicia sesión.
            if settings.ACCOUNT_EMAIL_VERIFICATION:
                return Response(_verificacion_pendiente(request.data.get("email")), status=status.HTTP_201_CREATED)
            return Response({"id": None, "nombre": "", "telefono": "", "email": "", "doc_tipo": "", "doc_numero": ""}, status=status.HTTP_201_CREATED)
        s = RegisterSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        if error := antispam.check_turnstile(request):
            return error
        d = s.validated_data
        user = User.objects.create_user(username=d["email"], email=d["email"], password=d["password"], first_name=d["nombre"], telefono=d["telefono"])
        customer = Customer.objects.create(user=user, nombre=d["nombre"], telefono=d["telefono"], email=d["email"])
        ip = _client_ip(request)
        Consent.objects.create(customer=customer, tipo=Consent.Tipo.PRIVACIDAD, ip=ip)
        Consent.objects.create(customer=customer, tipo=Consent.Tipo.TERMINOS, ip=ip)
        if d["acepta_marketing"]:
            Consent.objects.create(customer=customer, tipo=Consent.Tipo.MARKETING, ip=ip)
        if settings.ACCOUNT_EMAIL_VERIFICATION:
            # Sin sesión hasta que confirme el correo con el enlace (apps/accounts/verification.py).
            if not emails.enviar_verificacion(user):
                transaction.set_rollback(True)  # sin correo no queda una cuenta a medias: puede volver a intentarlo
                return Response(
                    {"detail": "No pudimos enviarte el correo de confirmación. Inténtalo de nuevo en unos minutos."},
                    status=status.HTTP_503_SERVICE_UNAVAILABLE,
                )
            return Response(_verificacion_pendiente(user.email), status=status.HTTP_201_CREATED)
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        return Response(CustomerSerializer(customer).data, status=status.HTTP_201_CREATED)


# --- Continuar con Google (opcional; apps/accounts/google.py y docs/acceso-con-google.md) -----------------

GOOGLE_ERROR = "No pudimos ingresar con tu cuenta de Google. Inténtalo de nuevo o ingresa con tu correo y contraseña."


class GoogleEnabledMixin:
    """Sin GOOGLE_OAUTH_CLIENT_ID los endpoints de Google responden 404, igual que una ruta que no existe.
    Va primero en la herencia para decidir antes que CSRF y throttling."""

    def dispatch(self, request, *args, **kwargs):
        if not google.activo():
            raise Http404
        return super().dispatch(request, *args, **kwargs)


class GoogleNonceView(GoogleEnabledMixin, APIView):
    """Nonce de este navegador para Google Identity Services: el ID token solo sirve en la sesión que lo pidió."""

    permission_classes = [AllowAny]

    def get(self, request):
        return Response({"nonce": google.nonce_de_la_sesion(request.session)}, headers={"Cache-Control": "no-store"})


class GoogleLoginView(GoogleEnabledMixin, CsrfProtectedMixin, ScopedThrottleMixin, APIView):
    """Ingresa (o crea la cuenta) con el ID token de Google, verificado aquí. Nunca para cuentas del panel."""

    permission_classes = [AllowAny]
    throttle_scope = "google_login"

    def post(self, request):
        s = GoogleLoginSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        try:
            claims = google.verificar_id_token(d["credential"], request.session.get(google.SESSION_NONCE))
        except google.GoogleNoDisponible:
            return Response({"detail": "No pudimos conectar con Google. Inténtalo de nuevo en unos minutos."}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        except google.CorreoNoVerificado:
            return Response({"detail": "Tu cuenta de Google no tiene el correo confirmado. Confírmalo en Google o compra sin cuenta."}, status=status.HTTP_400_BAD_REQUEST)
        except google.TokenInvalido as exc:
            logger.info("Acceso con Google rechazado: %s.", exc)  # solo el motivo: nunca el token ni el correo
            return Response({"detail": GOOGLE_ERROR}, status=status.HTTP_400_BAD_REQUEST)

        email = str(claims["email"]).strip().lower()
        sub = str(claims["sub"])
        # Primero la cuenta ya unida a esta cuenta de Google; si no hay, la que tenga su correo.
        user = User.objects.filter(google_sub=sub).first() or User.objects.filter(email__iexact=email).first()

        if user is not None and (user.is_staff or user.is_superuser):
            # El panel entra solo con contraseña y 2FA: respuesta genérica (no revela que es una cuenta del panel) y registro.
            logger.warning("Intento de ingresar con Google a una cuenta del panel (usuario %s): rechazado.", user.pk)
            log_action(request, AuditLog.Accion.ACCION, user, cambios={"evento": "Ingreso con Google rechazado: las cuentas del panel entran con contraseña y 2FA"})
            return Response({"detail": GOOGLE_ERROR}, status=status.HTTP_400_BAD_REQUEST)
        if user is not None and not user.is_active:
            logger.info("Acceso con Google a una cuenta desactivada (usuario %s): rechazado.", user.pk)
            return Response({"detail": GOOGLE_ERROR}, status=status.HTTP_400_BAD_REQUEST)
        if user is not None and user.google_sub != sub:
            if user.google_sub:
                logger.info("La cuenta %s ya está unida a otra cuenta de Google: rechazado.", user.pk)
                return Response({"detail": GOOGLE_ERROR}, status=status.HTTP_400_BAD_REQUEST)
            if not google.google_es_dueno_del_correo(claims):
                # Google no responde por ese correo (no es Gmail ni Workspace): la cuenta de la tienda no se entrega
                # solo con Google; se entra con la contraseña o se recupera por correo.
                return Response(
                    {"detail": "Ya tienes una cuenta con ese correo. Ingresa con tu contraseña o, si no la recuerdas, usa «¿Olvidaste tu contraseña?».", "usar_contrasena": True},
                    status=status.HTTP_409_CONFLICT,
                )

        nueva = user is None
        if nueva:
            if not (d["acepta_privacidad"] and d["acepta_terminos"]):
                # Igual que en el registro: sin las dos casillas no se crea nada. La tienda las pide y reenvía el mismo token.
                return Response(
                    {
                        "detail": "Para crear tu cuenta, acepta la política de privacidad y los términos y condiciones.",
                        "requiere_consentimiento": True, "email": email, "nombre": google.nombre(claims),
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )
            try:
                user, customer = self._crear_cuenta(request, claims, email, sub, d["acepta_marketing"])
            except IntegrityError:  # otra petición creó la misma cuenta a la vez
                return Response({"detail": GOOGLE_ERROR}, status=status.HTTP_400_BAD_REQUEST)
        else:
            campos = []
            if not user.google_sub:
                user.google_sub = sub
                campos.append("google_sub")
            if not user.email_verificado and user.email.lower() == email:  # Google ya confirmó que ese correo es suyo
                user.email_verificado = True
                campos.append("email_verificado")
            if campos:
                user.save(update_fields=campos)
            customer, _ = Customer.objects.get_or_create(
                user=user, defaults={"nombre": user.get_full_name() or google.nombre(claims), "telefono": user.telefono, "email": user.email},
            )

        # login() cambia la llave de la sesión (y el token CSRF): una sesión fijada antes no queda abierta.
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        request.session.pop(google.SESSION_NONCE, None)  # el mismo token no vuelve a servir
        return Response(
            {"id": user.pk, "email": user.email, "nombre": customer.nombre, "is_staff": False, "cuenta_nueva": nueva},
            status=status.HTTP_201_CREATED if nueva else status.HTTP_200_OK,
        )

    @staticmethod
    def _crear_cuenta(request, claims, email, sub, acepta_marketing):
        nombre = google.nombre(claims)
        with transaction.atomic():
            # Sin contraseña utilizable: entra con Google (o elige una con «¿Olvidaste tu contraseña?», que llega a su correo).
            user = User.objects.create_user(
                username=email, email=email, password=None, first_name=nombre[:150], email_verificado=True, google_sub=sub,
            )
            customer = Customer.objects.create(user=user, nombre=nombre, telefono="", email=email)
            ip = _client_ip(request)
            Consent.objects.create(customer=customer, tipo=Consent.Tipo.PRIVACIDAD, ip=ip)
            Consent.objects.create(customer=customer, tipo=Consent.Tipo.TERMINOS, ip=ip)
            if acepta_marketing:
                Consent.objects.create(customer=customer, tipo=Consent.Tipo.MARKETING, ip=ip)
        return user, customer


class LoginView(CsrfProtectedMixin, ScopedThrottleMixin, APIView):
    permission_classes = [AllowAny]
    throttle_scope = "login"

    def post(self, request):
        s = LoginSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        username = d["email"].strip().lower()
        http_request = request._request  # django-axes trabaja con el HttpRequest, no con el Request de DRF
        if not AxesProxyHandler.is_allowed(http_request, {"username": username}):
            return Response({"detail": "Demasiados intentos. Inténtalo más tarde."}, status=status.HTTP_429_TOO_MANY_REQUESTS)
        user = authenticate(http_request, username=username, password=d["password"])
        if user is None or not user.is_active:
            return Response({"detail": "Credenciales inválidas."}, status=status.HTTP_400_BAD_REQUEST)
        if not user.is_staff and settings.ACCOUNT_EMAIL_VERIFICATION and not user.email_verificado:
            # Solo se dice con la contraseña correcta: no revela qué correos tienen cuenta.
            return Response(
                {"detail": "Antes de ingresar, confirma tu correo con el enlace que te enviamos al crear tu cuenta.", "email_no_verificado": True},
                status=status.HTTP_403_FORBIDDEN,
            )

        device = None
        if user.is_staff:  # 2FA obligatorio para Admin y Staff también por la API
            devices = list(devices_for_user(user, confirmed=True))
            if not devices:
                return Response({"detail": "Tu cuenta requiere 2FA y aún no está configurado. Contacta al desarrollador."}, status=status.HTTP_403_FORBIDDEN)
            token = (d.get("otp_token") or "").strip()
            if not token:
                return Response({"detail": "Ingresa el código de tu app de autenticación.", "otp_required": True}, status=status.HTTP_401_UNAUTHORIZED)
            device = next((dev for dev in devices if dev.verify_token(token)), None)
            if device is None:
                return Response({"detail": "Código incorrecto.", "otp_required": True}, status=status.HTTP_400_BAD_REQUEST)

        login(request, user)
        if device is not None:
            otp_login(request, device)
        customer = getattr(user, "customer", None)
        return Response({"id": user.pk, "email": user.email, "nombre": customer.nombre if customer else user.get_username(), "is_staff": user.is_staff})


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        logout(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    def _customer(self, request):
        customer, _ = Customer.objects.get_or_create(
            user=request.user,
            defaults={"nombre": request.user.get_full_name() or request.user.get_username(), "telefono": request.user.telefono, "email": request.user.email},
        )
        return customer

    def get(self, request):
        return Response(CustomerSerializer(self._customer(request)).data)

    def patch(self, request):
        customer = self._customer(request)
        s = CustomerSerializer(customer, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        s.save()
        return Response(s.data)

    @transaction.atomic
    def delete(self, request):
        """Derecho a eliminar datos personales (Ley 29733): anonimiza y cierra la sesión."""
        self._customer(request).anonymize()
        logout(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class AddressViewSet(viewsets.ModelViewSet):
    serializer_class = AddressSerializer
    permission_classes = [IsAuthenticated]
    filter_backends = []
    pagination_class = None

    def _customer(self):
        customer, _ = Customer.objects.get_or_create(
            user=self.request.user,
            defaults={"nombre": self.request.user.get_username(), "telefono": self.request.user.telefono, "email": self.request.user.email},
        )
        return customer

    def get_queryset(self):
        # Siempre filtrado por la dueña: otra clienta recibe 404 al pedir una dirección ajena.
        return self._customer().addresses.all()

    def perform_create(self, serializer):
        serializer.save(customer=self._customer())


class PasswordResetRequestView(CsrfProtectedMixin, ScopedThrottleMixin, APIView):
    permission_classes = [AllowAny]
    throttle_scope = "password_reset"

    def post(self, request):
        if antispam.honeypot_filled(request.data):
            antispam.log_honeypot(request)
            return Response({"detail": _reset_sent()})  # la respuesta de siempre, sin enviar correo
        s = PasswordResetRequestSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        if error := antispam.check_turnstile(request):
            return error
        user = User.objects.filter(email__iexact=s.validated_data["email"], is_active=True, is_staff=False).first()
        if user:
            # El enlace vence a las PASSWORD_RESET_TIMEOUT y sirve una sola vez: el token depende del hash de la
            # contraseña y del último ingreso, así que deja de valer apenas se usa.
            uid = urlsafe_base64_encode(force_bytes(user.pk))
            emails.enviar_restablecer_contrasena(user, uid, default_token_generator.make_token(user))
        # Misma respuesta exista o no la cuenta, y aunque falle el correo (no revela qué correos están registrados).
        return Response({"detail": _reset_sent()})


class PasswordResetConfirmView(CsrfProtectedMixin, ScopedThrottleMixin, APIView):
    permission_classes = [AllowAny]
    throttle_scope = "password_reset"

    def post(self, request):
        s = PasswordResetConfirmSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        try:
            user = User.objects.get(pk=force_str(urlsafe_base64_decode(d["uid"])), is_staff=False)
        except (User.DoesNotExist, ValueError, TypeError, OverflowError):
            user = None
        if user is None or not default_token_generator.check_token(user, d["token"]):
            return Response({"detail": "El enlace no es válido o venció."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            validate_password(d["password"], user)
        except DjangoValidationError as exc:
            return Response({"password": list(exc.messages)}, status=status.HTTP_400_BAD_REQUEST)
        # Con la contraseña nueva cambia el hash de sesión de la usuaria: Django cierra sus demás sesiones abiertas
        # (en otro celular o computadora) en su siguiente petición. Lo cubre test_sesiones_y_correo.py.
        user.set_password(d["password"])
        # El enlace llegó a su correo: eso también lo confirma (si se registró y nunca abrió el de verificación).
        user.email_verificado = True
        user.save()
        return Response({"detail": "Listo, tu contraseña se actualizó. Cerramos tu sesión en los demás dispositivos."})


class EmailVerifyView(CsrfProtectedMixin, APIView):
    """Confirma el correo con el enlace firmado. No inicia sesión (ver apps/accounts/verification.py).

    La página /verificar-correo de la tienda lo llama con POST: así los programas que abren los enlaces
    de un correo para revisarlos (antivirus, vistas previas) no lo confirman por su cuenta.
    """

    permission_classes = [AllowAny]

    def post(self, request):
        s = EmailVerifySerializer(data=request.data)
        s.is_valid(raise_exception=True)
        try:
            user = verification.leer_token(s.validated_data["token"])
        except verification.EnlaceVencido:
            return Response({"detail": "El enlace venció. Pide uno nuevo con tu correo.", "vencido": True}, status=status.HTTP_400_BAD_REQUEST)
        except verification.EnlaceInvalido:
            return Response({"detail": "El enlace no es válido. Revisa que esté completo o pide uno nuevo."}, status=status.HTTP_400_BAD_REQUEST)
        if not user.email_verificado:
            user.email_verificado = True
            user.save(update_fields=["email_verificado"])
        return Response({"detail": "¡Listo! Tu correo quedó confirmado. Ya puedes ingresar con tu contraseña."})


class EmailVerificationResendView(CsrfProtectedMixin, ScopedThrottleMixin, APIView):
    """Reenvía el enlace de confirmación. Misma respuesta exista o no la cuenta, y con límite por IP y por correo."""

    permission_classes = [AllowAny]
    throttle_scope = "email_verification"

    def post(self, request):
        s = EmailVerificationResendSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        email = s.validated_data["email"].strip().lower()
        if settings.ACCOUNT_EMAIL_VERIFICATION and verification.reenvio_permitido(email):
            user = User.objects.filter(email__iexact=email, is_active=True, is_staff=False, email_verificado=False).first()
            if user:
                emails.enviar_verificacion(user)
        return Response({"detail": _reenvio_enviado()})
