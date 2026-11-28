"""Las cuentas que ya existían antes de pedir la verificación del correo quedan verificadas.

Así nadie que ya compraba con su cuenta se queda afuera al activar ACCOUNT_EMAIL_VERIFICATION. Solo las
cuentas creadas desde ahora en el registro de la tienda confirman su correo con el enlace.
"""
from django.db import migrations


def marcar_verificadas(apps, schema_editor):
    User = apps.get_model("accounts", "User")
    User.objects.filter(email_verificado=False).update(email_verificado=True)


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0002_user_email_verificado'),
    ]

    operations = [
        # Al revertir no hay nada que deshacer: la columna se borra con la migración anterior.
        migrations.RunPython(marcar_verificadas, migrations.RunPython.noop),
    ]
