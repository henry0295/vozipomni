from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    """Enrutamiento por habilidades: grupos de agentes asignados a colas con prioridad."""

    dependencies = [
        ('queues', '0004_csat'),
        ('agents', '0004_agentgroup_agentbreakreason_updates'),
    ]

    operations = [
        migrations.CreateModel(
            name='QueueSkill',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('penalty', models.PositiveSmallIntegerField(default=0, verbose_name='Prioridad (0 = primero)')),
                ('group', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='queue_skills',
                                            to='agents.agentgroup')),
                ('queue', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='skills',
                                            to='queues.queue')),
            ],
            options={'db_table': 'queue_skills', 'ordering': ['penalty', 'group__name'],
                     'verbose_name': 'Habilidad de cola', 'verbose_name_plural': 'Habilidades de cola',
                     'unique_together': {('queue', 'group')}},
        ),
    ]
