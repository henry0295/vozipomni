from django.db import migrations, models
import django.db.models.deletion

import apps.messaging.models
import core.fields


class Migration(migrations.Migration):
    """Canal SMS (Twilio, Infobip o HTTP genérico)."""

    dependencies = [
        ('messaging', '0004_omnichannel_features'),
        ('campaigns', '0001_initial'),
        ('telephony', '0020_ivr_menu_message'),
    ]

    operations = [
        migrations.CreateModel(
            name='SmsAccount',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('auto_assign', models.BooleanField(default=True)),
                ('max_chats_per_agent', models.PositiveIntegerField(default=5)),
                ('welcome_message', models.TextField(blank=True, default='')),
                ('after_hours_message', models.TextField(blank=True, default='')),
                ('is_active', models.BooleanField(default=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('name', models.CharField(max_length=100)),
                ('provider_type', models.CharField(choices=[('twilio', 'Twilio'), ('infobip', 'Infobip'), ('generic', 'HTTP genérico')], default='generic', max_length=20)),
                ('sender', models.CharField(blank=True, default='', help_text='Número o remitente alfanumérico', max_length=40)),
                ('default_country_code', models.CharField(default='57', max_length=4)),
                ('account_id', models.CharField(blank=True, default='', help_text='Twilio: Account SID', max_length=200)),
                ('api_key', core.fields.EncryptedCharField(blank=True, default='', help_text='Twilio: Auth Token · Infobip: API key', max_length=500)),
                ('base_url', models.CharField(blank=True, default='', help_text='Infobip: URL base · Genérico: URL de envío', max_length=500)),
                ('http_method', models.CharField(default='POST', max_length=10)),
                ('http_content_type', models.CharField(default='json', max_length=10)),
                ('http_headers', models.TextField(blank=True, default='', help_text='Una por línea: Authorization: Bearer {{api_key}}')),
                ('http_body_template', models.TextField(blank=True, default='')),
                ('http_id_path', models.CharField(blank=True, default='', help_text='Ruta del id en la respuesta (ej. data.id)', max_length=100)),
                ('inbound_from_field', models.CharField(blank=True, default='from', max_length=50)),
                ('inbound_text_field', models.CharField(blank=True, default='text', max_length=50)),
                ('inbound_id_field', models.CharField(blank=True, default='id', max_length=50)),
                ('webhook_key', models.CharField(default=apps.messaging.models._generate_sms_key, max_length=64, unique=True)),
                ('channel', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='sms_account', to='messaging.channel')),
                ('default_campaign', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='campaigns.campaign', verbose_name='Campaña por defecto')),
                ('time_condition', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='telephony.timecondition', verbose_name='Horario de atención')),
            ],
            options={'verbose_name': 'Cuenta SMS', 'verbose_name_plural': 'Cuentas SMS', 'db_table': 'messaging_sms_accounts', 'ordering': ['name']},
        ),
    ]
