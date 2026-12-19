"""
Integración con el CRM integrado (Laravel CRM en el contenedor `crm`, /crm).

- VozipCX es la fuente de verdad de los contactos: cada alta/edición se copia al CRM.
- Al terminar una llamada o cerrarse una conversación se registra en la línea de
  tiempo de la persona (tipificación, duración, agente, grabación, CSAT, resumen IA).
- Login único: /api/crm/sso/ firma un pase de 60 s y abre el CRM con el mismo usuario.
- Usuario desactivado en VozipCX → sin acceso al CRM.

Se activa con CRM_ENABLED=true (deploy.sh --with-crm). Todo va por Celery con
reintentos: si el CRM está caído, las llamadas y chats no se ven afectados.
"""
import base64
import hashlib
import hmac
import json
import logging
import secrets
import time

from celery import shared_task
from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)


def enabled():
    return bool(getattr(settings, 'CRM_ENABLED', False) and getattr(settings, 'CRM_API_TOKEN', ''))


def _url(path):
    return getattr(settings, 'CRM_INTERNAL_URL', 'http://crm:8080').rstrip('/') + '/crm/api/vozipcx/' + path


def _call(method, path, **kw):
    import requests
    resp = requests.request(method, _url(path), timeout=15,
                            headers={'X-Vozipcx-Token': settings.CRM_API_TOKEN, 'Accept': 'application/json'}, **kw)
    if resp.status_code == 429 or resp.status_code >= 500:
        raise RuntimeError(f'CRM HTTP {resp.status_code}')
    if resp.status_code >= 400:
        logger.warning('[CRM] %s %s → %s %s', method, path, resp.status_code, resp.text[:300])
        return None
    return resp.json()


# ── login único ─────────────────────────────────────────────────────────────

def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b'=').decode()


def sso_token(user, next_path='/crm'):
    header = {'alg': 'HS256', 'typ': 'JWT'}
    claims = {
        'aud': 'vozipcx-crm', 'iat': int(time.time()), 'exp': int(time.time()) + 60, 'jti': secrets.token_hex(16),
        'sub': str(user.pk), 'username': user.username, 'email': (user.email or '').lower(),
        'name': user.get_full_name() or user.username,
        'role': 'admin' if user.is_superuser else (getattr(user, 'role', '') or 'agent'),
        'next': next_path if str(next_path).startswith('/crm') else '/crm',
    }
    signing = f"{_b64(json.dumps(header).encode())}.{_b64(json.dumps(claims).encode())}"
    sig = hmac.new(settings.CRM_SSO_SECRET.encode(), signing.encode(), hashlib.sha256).digest()
    return f"{signing}.{_b64(sig)}"


# ── tareas ──────────────────────────────────────────────────────────────────

def _contact_payload(c):
    owner = getattr(c.contact_list, 'created_by', None) if c.contact_list_id else None
    return {
        'vozipcx_id': c.pk, 'first_name': c.first_name, 'last_name': c.last_name, 'email': c.email,
        'phones': [p for p in (c.phone, c.phone2, c.phone3) if p], 'company': c.company,
        'owner_email': getattr(owner, 'email', '') or '',
    }


@shared_task(bind=True, name='crm.sync_contact', ignore_result=True, max_retries=6)
def sync_contact(self, contact_id):
    from apps.contacts.models import Contact
    if not enabled():
        return
    c = Contact.objects.select_related('contact_list__created_by').filter(pk=contact_id).first()
    if not c or c.first_name == 'Anonimizado':
        return
    try:
        _call('POST', 'people/upsert', json=_contact_payload(c))
    except Exception as e:
        raise self.retry(exc=e, countdown=min(60 * 2 ** self.request.retries, 3600))


def _fmt_seconds(s):
    s = int(s or 0)
    return f'{s // 60}:{s % 60:02d}'


@shared_task(bind=True, name='crm.log_call', ignore_result=True, max_retries=6)
def log_call(self, call_id):
    from apps.telephony.models import Call
    if not enabled():
        return
    call = Call.objects.select_related('agent__user', 'disposition', 'queue', 'campaign', 'contact').filter(pk=call_id).first()
    if not call:
        return
    phone = call.caller_id if call.direction == 'inbound' else call.called_number
    lines = [
        f"Dirección: {'entrante' if call.direction == 'inbound' else 'saliente'} · Estado: {call.status}",
        f"Número: {phone}",
        f"Espera: {_fmt_seconds(call.wait_time)} · Conversación: {_fmt_seconds(call.talk_time)}",
    ]
    if call.queue_id:
        lines.append(f'Cola: {call.queue.name}')
    if call.campaign_id:
        lines.append(f'Campaña: {call.campaign.name}')
    if call.disposition_id:
        lines.append(f'Tipificación: {call.disposition}')
    if call.notes:
        lines.append(f'Notas del agente: {call.notes}')
    rec = getattr(call, 'recording_detail', None)
    if rec:
        public = getattr(settings, 'VOZIPOMNI_PUBLIC_URL', '') or ''
        lines.append(f'Grabación: {public}/recordings?id={rec.pk}')
        summary = (rec.summary or {}).get('resumen') if isinstance(rec.summary, dict) else ''
        if summary:
            lines.append(f'Resumen IA: {summary}')
    csat = call.csat_responses.order_by('-created_at').first() if hasattr(call, 'csat_responses') else None
    if csat:
        lines.append(f'Encuesta CSAT: {csat.score}/5')
    agent_user = call.agent.user if call.agent_id else None
    payload = {
        'event_id': f'call-{call.pk}', 'kind': 'call',
        'title': f"Llamada {'entrante' if call.direction == 'inbound' else 'saliente'}"
                 + (f' · {call.disposition}' if call.disposition_id else ''),
        'description': '\n'.join(lines),
        'started_at': call.start_time.isoformat(),
        'ended_at': (call.end_time or call.start_time).isoformat(),
        'vozipcx_contact_id': call.contact_id, 'phone': phone,
        'agent_email': getattr(agent_user, 'email', '') or '', 'channel': 'Teléfono',
    }
    try:
        _call('POST', 'activities', json=payload)
    except Exception as e:
        raise self.retry(exc=e, countdown=min(60 * 2 ** self.request.retries, 3600))


@shared_task(bind=True, name='crm.log_conversation', ignore_result=True, max_retries=6)
def log_conversation(self, conversation_id):
    from apps.messaging.models import Conversation, Message
    if not enabled():
        return
    conv = Conversation.objects.select_related('channel', 'agent__user', 'contact').filter(pk=conversation_id).first()
    if not conv:
        return
    msgs = list(Message.objects.filter(conversation=conv).order_by('created_at')
                .values_list('direction', 'body', 'created_at')[:200])
    if not msgs:
        return
    transcript = '\n'.join(f"{'Cliente' if d == 'inbound' else 'Asesor'}: {b}" for d, b, _t in msgs if b)[:15000]
    agent_user = getattr(conv.agent, 'user', None) if conv.agent_id else None
    payload = {
        'event_id': f'conv-{conv.pk}-{int(msgs[-1][2].timestamp())}', 'kind': 'chat',
        'title': f'Conversación {conv.channel.channel_type}',
        'description': transcript,
        'started_at': msgs[0][2].isoformat(), 'ended_at': msgs[-1][2].isoformat(),
        'vozipcx_contact_id': conv.contact_id,
        'phone': conv.contact_identifier if conv.channel.channel_type == 'whatsapp' else '',
        'contact_name': conv.contact_name, 'agent_email': getattr(agent_user, 'email', '') or '',
        'channel': conv.channel.name,
    }
    try:
        _call('POST', 'activities', json=payload)
    except Exception as e:
        raise self.retry(exc=e, countdown=min(60 * 2 ** self.request.retries, 3600))


@shared_task(bind=True, name='crm.disable_user', ignore_result=True, max_retries=6)
def disable_user(self, email):
    if not enabled() or not email:
        return
    try:
        _call('POST', 'users/disable', json={'email': email})
    except Exception as e:
        raise self.retry(exc=e, countdown=min(60 * 2 ** self.request.retries, 3600))


def lookup(phone='', contact_id=None):
    """Ficha del cliente para la consola (síncrono, con caché de 30 s)."""
    if not enabled():
        return {'enabled': False}
    key = f'crm:lookup:{contact_id}:{phone}'
    data = cache.get(key)
    if data is None:
        try:
            data = _call('GET', 'lookup', params={k: v for k, v in
                                                  {'phone': phone, 'vozipcx_id': contact_id}.items() if v}) or {}
        except Exception as e:
            logger.warning('[CRM] lookup falló: %s', e)
            return {'enabled': True, 'found': False, 'error': True}
        cache.set(key, data, 30)
    return {'enabled': True, **data}


# ── señales ─────────────────────────────────────────────────────────────────

def connect_signals():
    from django.contrib.auth import get_user_model
    from django.db import transaction
    from django.db.models.signals import post_save

    from apps.contacts.models import Contact
    from apps.messaging.models import Conversation
    from apps.telephony.models import Call

    def on_contact(sender, instance, created, update_fields=None, **kw):
        # Cambios solo de estadísticas del marcador no se copian
        if update_fields and set(update_fields) <= {'attempts', 'last_attempt', 'next_attempt', 'status', 'updated_at'}:
            return
        if enabled():
            transaction.on_commit(lambda: sync_contact.delay(instance.pk))

    def on_call(sender, instance, **kw):
        # Una vez por llamada, 2 min después de colgar (para incluir tipificación y CSAT)
        if enabled() and instance.end_time and cache.add(f'crm:call:{instance.pk}', 1, 24 * 3600):
            transaction.on_commit(lambda: log_call.apply_async((instance.pk,), countdown=120))

    def on_conversation(sender, instance, **kw):
        if enabled() and instance.status == 'closed' and cache.add(
                f'crm:conv:{instance.pk}:{instance.closed_at}', 1, 24 * 3600):
            transaction.on_commit(lambda: log_conversation.apply_async((instance.pk,), countdown=30))

    def on_user(sender, instance, **kw):
        if enabled() and not instance.is_active and instance.email:
            transaction.on_commit(lambda: disable_user.delay(instance.email.lower()))

    post_save.connect(on_contact, sender=Contact, dispatch_uid='crm_contact')
    post_save.connect(on_call, sender=Call, dispatch_uid='crm_call')
    post_save.connect(on_conversation, sender=Conversation, dispatch_uid='crm_conversation')
    post_save.connect(on_user, sender=get_user_model(), dispatch_uid='crm_user')
