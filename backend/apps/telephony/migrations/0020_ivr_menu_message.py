from django.db import migrations, models


class Migration(migrations.Migration):
    """Audio del menú del IVR (antes se reproducía siempre main-menu, que no existe)."""

    dependencies = [
        ('telephony', '0019_callbackrequest_contact'),
    ]

    operations = [
        migrations.AddField(
            model_name='ivr',
            name='menu_message',
            field=models.CharField(
                blank=True, max_length=500, verbose_name='Audio del menú',
                help_text='Audio con las opciones ("marque 1 para..."). Se repite en cada reintento y se puede interrumpir marcando.',
            ),
        ),
    ]
