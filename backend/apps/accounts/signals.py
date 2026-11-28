from datetime import timedelta

from django.conf import settings
from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver


@receiver(user_logged_in, dispatch_uid="accounts.sesion_corta_del_panel")
def sesion_corta_del_panel(sender, request, user, **kwargs):
    """Las cuentas del panel (is_staff) no quedan abiertas 14 días como las de clientas.

    Corre en cualquier login: la API (/admin de la tienda) y el admin de Django. El vencimiento es fijo
    (STAFF_SESSION_SECONDS después de entrar), no se alarga con el uso: un celular o una laptop olvidados
    con el panel abierto quedan cerrados al terminar la jornada.
    """
    session = getattr(request, "session", None)
    if session is None or not getattr(user, "is_staff", False):
        return
    session.set_expiry(timedelta(seconds=settings.STAFF_SESSION_SECONDS))
