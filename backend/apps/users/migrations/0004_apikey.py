from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    """Claves de API para integraciones (CRM)."""

    dependencies = [
        ('users', '0003_systemsettings'),
    ]

    operations = [
        migrations.CreateModel(
            name='ApiKey',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(max_length=100, verbose_name='Nombre / sistema')),
                ('prefix', models.CharField(max_length=16, unique=True)),
                ('key_hash', models.CharField(max_length=64, unique=True)),
                ('scope', models.CharField(choices=[('read', 'Solo lectura'), ('write', 'Lectura y escritura')],
                                           default='read', max_length=10)),
                ('allowed_ips', models.TextField(blank=True, help_text='IPs o redes separadas por coma (vacío = cualquiera)')),
                ('expires_at', models.DateTimeField(blank=True, null=True)),
                ('is_active', models.BooleanField(default=True)),
                ('last_used_at', models.DateTimeField(blank=True, null=True)),
                ('last_used_ip', models.GenericIPAddressField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('created_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                                 related_name='created_api_keys', to=settings.AUTH_USER_MODEL)),
                ('user', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='api_keys',
                                           to=settings.AUTH_USER_MODEL, verbose_name='Actúa como')),
            ],
            options={'db_table': 'api_keys', 'ordering': ['-created_at'],
                     'verbose_name': 'Clave de API', 'verbose_name_plural': 'Claves de API'},
        ),
    ]
