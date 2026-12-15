from django.db import migrations, models


class Migration(migrations.Migration):
    """Resumen con IA de la transcripción de la llamada."""

    dependencies = [
        ('recordings', '0003_evaluationtemplate_update_recordingevaluation'),
    ]

    operations = [
        migrations.AddField(
            model_name='recording',
            name='summary',
            field=models.JSONField(blank=True, default=dict, verbose_name='Resumen IA'),
        ),
    ]
