from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    """Encuesta de satisfacción (CSAT) por cola y sus respuestas."""

    dependencies = [
        ('queues', '0003_queuemember_agent_not_null'),
        ('agents', '0001_initial'),
        ('telephony', '0020_ivr_menu_message'),
    ]

    operations = [
        migrations.AddField(model_name='queue', name='csat_enabled',
                            field=models.BooleanField(default=False, verbose_name='Encuesta CSAT')),
        migrations.AddField(model_name='queue', name='csat_prompt',
                            field=models.CharField(blank=True, max_length=200, verbose_name='Audio de la encuesta',
                                                   help_text='Ej: custom/encuesta ("califique la atención de 1 a 5")')),
        migrations.AddField(model_name='queue', name='csat_thanks',
                            field=models.CharField(blank=True, max_length=200, verbose_name='Audio de agradecimiento')),
        migrations.CreateModel(
            name='CSATResponse',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('unique_id', models.CharField(db_index=True, max_length=64, verbose_name='Uniqueid Asterisk')),
                ('caller', models.CharField(blank=True, max_length=40, verbose_name='Número del cliente')),
                ('score', models.PositiveSmallIntegerField(verbose_name='Calificación')),
                ('channel', models.CharField(default='voice', max_length=20, verbose_name='Canal')),
                ('created_at', models.DateTimeField(auto_now_add=True, db_index=True)),
                ('agent', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                            related_name='csat_responses', to='agents.agent')),
                ('call', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                           related_name='csat_responses', to='telephony.call')),
                ('queue', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                            related_name='csat_responses', to='queues.queue')),
            ],
            options={'db_table': 'csat_responses', 'ordering': ['-created_at'],
                     'verbose_name': 'Respuesta CSAT', 'verbose_name_plural': 'Respuestas CSAT'},
        ),
    ]
