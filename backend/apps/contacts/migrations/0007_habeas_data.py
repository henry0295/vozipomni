from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    """Habeas Data: autorizaciones del titular y trazabilidad de solicitudes."""

    dependencies = [
        ('contacts', '0006_contact_whatsapp_opt_in'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='ConsentRecord',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('identifier', models.CharField(db_index=True, max_length=120, verbose_name='Teléfono o correo')),
                ('purpose', models.CharField(choices=[
                    ('data_processing', 'Tratamiento de datos personales'), ('contact', 'Contacto comercial (llamadas)'),
                    ('whatsapp', 'Mensajes por WhatsApp'), ('email', 'Correo electrónico'),
                    ('recording', 'Grabación de llamadas'), ('marketing', 'Publicidad y mercadeo')], max_length=30)),
                ('granted', models.BooleanField(default=True, verbose_name='Otorgada')),
                ('source', models.CharField(choices=[
                    ('call', 'Llamada'), ('whatsapp', 'WhatsApp'), ('web', 'Web'), ('email', 'Correo'),
                    ('import', 'Importación'), ('agent', 'Registrado por asesor'), ('other', 'Otro')],
                    default='agent', max_length=20)),
                ('evidence', models.TextField(blank=True, verbose_name='Evidencia (texto, id de grabación, URL)')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('contact', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                              related_name='consents', to='contacts.contact')),
                ('created_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                                 to=settings.AUTH_USER_MODEL)),
            ],
            options={'db_table': 'habeas_consents', 'ordering': ['-created_at'],
                     'verbose_name': 'Autorización de datos', 'verbose_name_plural': 'Autorizaciones de datos'},
        ),
        migrations.CreateModel(
            name='DataSubjectRequest',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('request_type', models.CharField(choices=[('access', 'Consulta'), ('export', 'Exportación'),
                                                           ('erase', 'Supresión')], max_length=10)),
                ('identifier', models.CharField(db_index=True, max_length=120)),
                ('reason', models.TextField(blank=True, verbose_name='Motivo / radicado')),
                ('summary', models.JSONField(blank=True, default=dict)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('performed_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                                   to=settings.AUTH_USER_MODEL)),
            ],
            options={'db_table': 'habeas_requests', 'ordering': ['-created_at'],
                     'verbose_name': 'Solicitud de titular', 'verbose_name_plural': 'Solicitudes de titulares'},
        ),
    ]
