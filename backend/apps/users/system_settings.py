"""
Configuración general del sistema (una sola fila), editable en Ajustes.
"""
from django.core.cache import cache
from django.db import models

DEFAULTS = {
    'company_name': 'VozipCX',
    'timezone': 'America/Bogota',
    'language': 'es',
    'notifications': {'calls': True, 'agents': True, 'queue': True, 'sound': True},
    # Alertas operativas (Asterisk caído, troncal sin registro, disco lleno...)
    'alerts': {
        'enabled': True,
        'emails': [],            # destinatarios de correo (requiere EMAIL_HOST en .env)
        'webhook_url': '',       # Slack / Teams / Google Chat / genérico (POST JSON {"text": ...})
        'disk_min_free_percent': 10,
        'trunk_unregistered': True,
    },
}

_CACHE_KEY = 'vozipcx:system_settings'


def _merge(base, override):
    out = dict(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            out[k] = _merge(base[k], v)
        else:
            out[k] = v
    return out


class SystemSettings(models.Model):
    data = models.JSONField(default=dict, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'system_settings'
        verbose_name = 'Configuración del sistema'

    @classmethod
    def load(cls):
        """Configuración efectiva (valores por defecto + guardados), cacheada 60 s."""
        cached = cache.get(_CACHE_KEY)
        if cached is not None:
            return cached
        try:
            row = cls.objects.filter(pk=1).first()
            data = _merge(DEFAULTS, row.data if row else {})
        except Exception:
            data = _merge(DEFAULTS, {})
        cache.set(_CACHE_KEY, data, 60)
        return data

    @classmethod
    def save_data(cls, data):
        row, _ = cls.objects.get_or_create(pk=1)
        row.data = _merge(_merge(DEFAULTS, row.data), data)
        row.save()
        cache.delete(_CACHE_KEY)
        return cls.load()
