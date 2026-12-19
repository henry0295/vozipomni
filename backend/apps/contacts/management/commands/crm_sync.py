"""
Copia al CRM integrado todos los contactos existentes (carga inicial).

    docker compose -f docker-compose.prod.yml exec backend python manage.py crm_sync
"""
import time

from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = 'Encola la copia de todos los contactos al CRM integrado'

    def add_arguments(self, parser):
        parser.add_argument('--batch', type=int, default=50, help='Contactos por lote (el CRM admite ~60/min)')

    def handle(self, *args, **opts):
        from apps.contacts import crm
        from apps.contacts.models import Contact
        if not crm.enabled():
            self.stderr.write('El CRM no está activado (deploy.sh --with-crm).')
            return
        ids = list(Contact.objects.exclude(first_name='Anonimizado').values_list('pk', flat=True))
        batch = max(1, opts['batch'])
        for n, start in enumerate(range(0, len(ids), batch)):
            for pk in ids[start:start + batch]:
                # Un lote por minuto para no superar el límite del CRM
                crm.sync_contact.apply_async((pk,), countdown=n * 60)
        self.stdout.write(f'{len(ids)} contactos encolados (~{(len(ids) // batch) + 1} min)')
        time.sleep(0)
