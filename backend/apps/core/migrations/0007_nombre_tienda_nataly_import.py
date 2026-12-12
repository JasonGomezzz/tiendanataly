from django.db import migrations, models

ANTERIOR = "Marle Fashion"
NUEVO = "Nataly Import"


def renombrar(apps, schema_editor):
    # Solo cambia el nombre que nadie editó: si la dueña ya puso otro en Ajustes, se respeta.
    apps.get_model("core", "StoreSettings").objects.filter(nombre_tienda=ANTERIOR).update(nombre_tienda=NUEVO)


def deshacer(apps, schema_editor):
    apps.get_model("core", "StoreSettings").objects.filter(nombre_tienda=NUEVO).update(nombre_tienda=ANTERIOR)


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0006_correo_avisos'),
    ]

    operations = [
        migrations.AlterField(
            model_name='storesettings',
            name='nombre_tienda',
            field=models.CharField(default='Nataly Import', max_length=120),
        ),
        migrations.RunPython(renombrar, deshacer),
    ]
