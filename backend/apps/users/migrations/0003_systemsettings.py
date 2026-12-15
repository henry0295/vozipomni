from django.db import migrations, models


class Migration(migrations.Migration):
    """Configuración general del sistema (Ajustes: empresa, notificaciones, alertas)."""

    dependencies = [
        ('users', '0002_alter_user_manager'),
    ]

    operations = [
        migrations.CreateModel(
            name='SystemSettings',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('data', models.JSONField(blank=True, default=dict)),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
            options={
                'db_table': 'system_settings',
                'verbose_name': 'Configuración del sistema',
            },
        ),
    ]
