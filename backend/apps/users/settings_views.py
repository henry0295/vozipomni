"""
API de Ajustes del sistema: /api/system/settings/ y /api/system/alerts/test/
"""
import re

from django.conf import settings as dj_settings
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.permissions import IsAdminUser

from .system_settings import SystemSettings

_EMAIL_RE = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')


class _AlertsSerializer(serializers.Serializer):
    enabled = serializers.BooleanField(required=False)
    emails = serializers.ListField(child=serializers.CharField(max_length=254), required=False, max_length=20)
    webhook_url = serializers.CharField(required=False, allow_blank=True, max_length=500)
    disk_min_free_percent = serializers.IntegerField(required=False, min_value=0, max_value=90)
    trunk_unregistered = serializers.BooleanField(required=False)

    def validate_emails(self, value):
        cleaned = [e.strip() for e in value if e and e.strip()]
        bad = [e for e in cleaned if not _EMAIL_RE.match(e)]
        if bad:
            raise serializers.ValidationError(f'Correo inválido: {", ".join(bad)}')
        return cleaned

    def validate_webhook_url(self, value):
        value = value.strip()
        if value and not value.startswith(('https://', 'http://')):
            raise serializers.ValidationError('El webhook debe empezar por https://')
        return value


class _NotificationsSerializer(serializers.Serializer):
    calls = serializers.BooleanField(required=False)
    agents = serializers.BooleanField(required=False)
    queue = serializers.BooleanField(required=False)
    sound = serializers.BooleanField(required=False)


class SystemSettingsSerializer(serializers.Serializer):
    company_name = serializers.CharField(required=False, max_length=120)
    timezone = serializers.CharField(required=False, max_length=60)
    language = serializers.ChoiceField(choices=['es', 'en'], required=False)
    notifications = _NotificationsSerializer(required=False)
    alerts = _AlertsSerializer(required=False)

    def validate_timezone(self, value):
        import zoneinfo
        if value not in zoneinfo.available_timezones():
            raise serializers.ValidationError('Zona horaria desconocida')
        return value


def _asterisk_info():
    """Datos de conexión AMI (solo lectura: vienen del .env del servidor)."""
    return {
        'ami_host': getattr(dj_settings, 'ASTERISK_HOST', ''),
        'ami_port': getattr(dj_settings, 'ASTERISK_AMI_PORT', 5038),
        'ami_user': getattr(dj_settings, 'ASTERISK_AMI_USER', ''),
        'ami_password_set': bool(getattr(dj_settings, 'ASTERISK_AMI_PASSWORD', '')),
        'smtp_configured': bool(getattr(dj_settings, 'EMAIL_HOST', '')),
    }


class SystemSettingsView(APIView):
    """GET: cualquier usuario autenticado (nombre de empresa, notificaciones). PUT: administradores."""

    def get_permissions(self):
        if self.request.method == 'GET':
            return [IsAuthenticated()]
        return [IsAdminUser()]

    def get(self, request):
        data = SystemSettings.load()
        user = request.user
        is_admin = getattr(user, 'is_superuser', False) or getattr(user, 'role', '') == 'admin'
        if not is_admin:
            data = {k: v for k, v in data.items() if k != 'alerts'}
        return Response({**data, 'asterisk': _asterisk_info() if is_admin else None})

    def put(self, request):
        ser = SystemSettingsSerializer(data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        data = SystemSettings.save_data(ser.validated_data)
        return Response({**data, 'asterisk': _asterisk_info()})

    patch = put


class AlertTestView(APIView):
    permission_classes = [IsAdminUser]

    def post(self, request):
        from core.alerts import send_test
        ok, detail = send_test()
        return Response({'ok': ok, 'detail': detail}, status=200 if ok else 400)
