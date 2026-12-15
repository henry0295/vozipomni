"""
Diagnóstico de Asterisk para Ajustes > "Probar conexión AMI".
"""
import re
import time

from rest_framework.response import Response
from rest_framework.views import APIView

from core.permissions import IsAdminUser

from .asterisk_ami import AsteriskAMI


def _cli(ami, command, timeout=5):
    ami._send_command(f"Action: Command\r\nCommand: {command}\r\n\r\n")
    return AsteriskAMI._strip_ami_output_prefix(ami._read_command_response(timeout=timeout))


class AmiTestView(APIView):
    """Conecta a AMI y devuelve versión, tiempo activo, endpoints y registros de troncales."""
    permission_classes = [IsAdminUser]

    def post(self, request):
        ami = AsteriskAMI()
        started = time.monotonic()
        if not ami.connect():
            return Response({
                'ok': False,
                'host': f'{ami.ami_host}:{ami.ami_port}',
                'user': ami.ami_user,
                'detail': 'No se pudo conectar o autenticar en AMI. Revise ASTERISK_AMI_USER/PASSWORD '
                          'en .env y que el contenedor de Asterisk esté en ejecución.',
            }, status=502)
        latency_ms = int((time.monotonic() - started) * 1000)
        try:
            version = _cli(ami, 'core show version').strip().splitlines()
            uptime = _cli(ami, 'core show uptime seconds')
            regs = _cli(ami, 'pjsip show registrations')
            channels = _cli(ami, 'core show channels count')
        finally:
            ami.disconnect()

        up = re.search(r'System uptime:\s*(\d+)', uptime)
        active = re.search(r'(\d+)\s+active call', channels)
        registrations = []
        for line in regs.splitlines():
            m = re.match(r'\s*(\S+)/\S+\s+\S+\s+(Registered|Unregistered|Rejected|Failed|Stopped)', line)
            if m:
                registrations.append({'name': m.group(1), 'status': m.group(2)})
        return Response({
            'ok': True,
            'host': f'{ami.ami_host}:{ami.ami_port}',
            'latency_ms': latency_ms,
            'version': next((v for v in version if v.startswith('Asterisk')), version[0] if version else ''),
            'uptime_seconds': int(up.group(1)) if up else None,
            'active_calls': int(active.group(1)) if active else None,
            'registrations': registrations,
        })
