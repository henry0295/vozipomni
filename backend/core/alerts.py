"""
Alertas operativas: correo y/o webhook (Slack, Teams, Google Chat o genérico).

Destinatarios en Ajustes > Alertas (SystemSettings). Cada alerta tiene una clave;
la misma clave no se repite antes de `cooldown` segundos, y al resolverse se envía
un aviso de recuperación.
"""
import json
import logging
import socket
import urllib.request

from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)

_PREFIX = 'vozipcx:alert:'


def _config():
    try:
        from apps.users.system_settings import SystemSettings
        return SystemSettings.load().get('alerts', {})
    except Exception:  # BD no disponible: no romper el flujo que alerta
        return {}


def _send(title, message, level, cfg=None):
    cfg = cfg if cfg is not None else _config()
    if not cfg.get('enabled', True):
        return False
    host = getattr(settings, 'VOZIPOMNI_PUBLIC_NAME', '') or socket.gethostname()
    icon = {'critical': '🔴', 'warning': '🟠', 'resolved': '🟢'}.get(level, 'ℹ️')
    text = f"{icon} [VozipCX {host}] {title}\n{message}"
    sent = False

    emails = [e for e in (cfg.get('emails') or []) if e]
    if emails and getattr(settings, 'EMAIL_HOST', ''):
        try:
            from django.core.mail import send_mail
            send_mail(f"[VozipCX] {title}", text, settings.DEFAULT_FROM_EMAIL, emails, fail_silently=False)
            sent = True
        except Exception as exc:
            logger.warning('Alerta por correo falló: %s', exc)

    url = (cfg.get('webhook_url') or '').strip()
    if url.startswith(('https://', 'http://')):
        try:
            body = json.dumps({'text': text, 'title': title, 'level': level, 'message': message}).encode()
            req = urllib.request.Request(url, data=body, headers={'Content-Type': 'application/json'})
            urllib.request.urlopen(req, timeout=10).close()
            sent = True
        except Exception as exc:
            logger.warning('Alerta por webhook falló: %s', exc)

    log = logger.error if level == 'critical' else logger.warning
    log('ALERTA %s: %s - %s', level, title, message)
    return sent


def alert(key, title, message, level='critical', cooldown=900):
    """Envía la alerta si no se envió la misma clave en los últimos `cooldown` s."""
    ck = _PREFIX + key
    if cache.get(ck):
        return False
    cache.set(ck, 1, cooldown)
    cache.set(ck + ':active', title, None)
    return _send(title, message, level)


def resolve(key, message='El problema se resolvió.'):
    """Si la alerta `key` estaba activa, envía el aviso de recuperación."""
    ck = _PREFIX + key
    title = cache.get(ck + ':active')
    if not title:
        return False
    cache.delete(ck)
    cache.delete(ck + ':active')
    return _send(f"Resuelto: {title}", message, 'resolved')


def send_test():
    """Alerta de prueba desde Ajustes. Devuelve (ok, detalle)."""
    cfg = _config()
    if not (cfg.get('emails') or cfg.get('webhook_url')):
        return False, 'No hay destinatarios configurados (correo o webhook).'
    if cfg.get('emails') and not getattr(settings, 'EMAIL_HOST', '') and not cfg.get('webhook_url'):
        return False, 'Hay correos configurados pero el servidor no tiene SMTP (EMAIL_HOST en .env).'
    ok = _send('Alerta de prueba', 'Si recibe este mensaje, las alertas de VozipCX están funcionando.',
               'warning', {**cfg, 'enabled': True})
    return ok, 'Alerta enviada.' if ok else 'No se pudo enviar: revise el webhook o la configuración SMTP.'
