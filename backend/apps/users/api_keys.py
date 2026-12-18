"""
Claves de API para integraciones (CRM, ERP, scripts).

Uso:   curl -H "X-API-Key: vzk_ab12cd34_<secreto>" https://<servidor>/api/contacts/
       (también se acepta  Authorization: Api-Key vzk_...)

- La clave actúa con los permisos del usuario asociado (su rol).
- Solo se guarda el hash SHA-256: el secreto se muestra una única vez al crearla.
- Alcance «solo lectura» bloquea POST/PUT/PATCH/DELETE.
- Opcional: IPs/redes permitidas y fecha de vencimiento.
"""
import hashlib
import ipaddress
import secrets

from django.conf import settings
from django.db import models
from django.utils import timezone
from rest_framework import exceptions
from rest_framework.authentication import BaseAuthentication

PREFIX = 'vzk'


def _hash(raw):
    return hashlib.sha256(raw.encode()).hexdigest()


class ApiKey(models.Model):
    SCOPES = [('read', 'Solo lectura'), ('write', 'Lectura y escritura')]
    name = models.CharField(max_length=100, verbose_name='Nombre / sistema')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='api_keys',
                             verbose_name='Actúa como')
    prefix = models.CharField(max_length=16, unique=True)
    key_hash = models.CharField(max_length=64, unique=True)
    scope = models.CharField(max_length=10, choices=SCOPES, default='read')
    allowed_ips = models.TextField(blank=True, help_text='IPs o redes separadas por coma (vacío = cualquiera)')
    expires_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    last_used_ip = models.GenericIPAddressField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name='created_api_keys')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'api_keys'
        ordering = ['-created_at']
        verbose_name = 'Clave de API'
        verbose_name_plural = 'Claves de API'

    @classmethod
    def generate(cls, **fields):
        """Crea la clave y devuelve (instancia, clave_en_claro)."""
        prefix = secrets.token_hex(4)
        raw = f'{PREFIX}_{prefix}_{secrets.token_urlsafe(32)}'
        obj = cls.objects.create(prefix=prefix, key_hash=_hash(raw), **fields)
        return obj, raw

    def ip_allowed(self, ip):
        nets = [n.strip() for n in (self.allowed_ips or '').split(',') if n.strip()]
        if not nets:
            return True
        try:
            addr = ipaddress.ip_address(ip)
        except ValueError:
            return False
        for n in nets:
            try:
                if addr in ipaddress.ip_network(n, strict=False):
                    return True
            except ValueError:
                continue
        return False


def _client_ip(request):
    # nginx pasa la IP real en X-Real-IP (el backend no está expuesto directamente)
    return (request.META.get('HTTP_X_REAL_IP') or request.META.get('REMOTE_ADDR') or '').strip()


class ApiKeyAuthentication(BaseAuthentication):
    keyword = 'Api-Key'

    def _raw(self, request):
        raw = request.META.get('HTTP_X_API_KEY')
        if raw:
            return raw.strip()
        auth = request.META.get('HTTP_AUTHORIZATION', '')
        if auth.startswith(self.keyword + ' '):
            return auth[len(self.keyword) + 1:].strip()
        return None

    def authenticate(self, request):
        raw = self._raw(request)
        if not raw:
            return None
        parts = raw.split('_')
        if len(parts) < 3 or parts[0] != PREFIX:
            raise exceptions.AuthenticationFailed('Clave de API inválida')
        key = ApiKey.objects.select_related('user').filter(prefix=parts[1]).first()
        if not key or not secrets.compare_digest(key.key_hash, _hash(raw)):
            raise exceptions.AuthenticationFailed('Clave de API inválida')
        if not key.is_active or not key.user.is_active:
            raise exceptions.AuthenticationFailed('Clave de API desactivada')
        if key.expires_at and key.expires_at < timezone.now():
            raise exceptions.AuthenticationFailed('Clave de API vencida')
        ip = _client_ip(request)
        if not key.ip_allowed(ip):
            raise exceptions.AuthenticationFailed('IP no autorizada para esta clave')
        if key.scope == 'read' and request.method not in ('GET', 'HEAD', 'OPTIONS'):
            raise exceptions.PermissionDenied('La clave de API es de solo lectura')
        now = timezone.now()
        if not key.last_used_at or (now - key.last_used_at).total_seconds() > 60:
            ApiKey.objects.filter(pk=key.pk).update(last_used_at=now, last_used_ip=ip or None)
        return key.user, key

    def authenticate_header(self, request):
        return self.keyword
