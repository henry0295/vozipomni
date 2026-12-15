"""
Envía una alerta operativa (Ajustes > Alertas) desde scripts del servidor.

    python manage.py send_alert --key backup-critical --level critical \
        --title "Respaldo fallido" --message "..."
"""
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = 'Envía una alerta por correo/webhook según Ajustes > Alertas'

    def add_arguments(self, parser):
        parser.add_argument('--key', required=True)
        parser.add_argument('--title', required=True)
        parser.add_argument('--message', default='')
        parser.add_argument('--level', default='warning', choices=['critical', 'warning', 'resolved'])
        parser.add_argument('--cooldown', type=int, default=3600)

    def handle(self, *args, **opts):
        from core.alerts import alert
        sent = alert(opts['key'], opts['title'], opts['message'], level=opts['level'], cooldown=opts['cooldown'])
        self.stdout.write('enviada' if sent else 'no enviada (sin destinatarios o repetida)')
