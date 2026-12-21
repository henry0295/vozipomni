"""
Canal SMS: envío y recepción por proveedor (Twilio, Infobip o HTTP genérico).

- Salida: messaging.send_outbound → send_sms_message(message)
- Entrada: POST /api/messaging/sms/inbound/<webhook_key>/ (lo llama el proveedor)
  Twilio: form-data From/Body/MessageSid · Infobip: JSON results[].from/text/messageId
  Genérico: JSON o form con los campos configurados (from / text / id)
- Las conversaciones entran a la bandeja omnicanal como cualquier canal.
"""
import json
import logging
import re

import requests

logger = logging.getLogger(__name__)


class SmsError(Exception):
    pass


def normalize_number(number, default_cc='57'):
    """E.164 sin '+': 3001234567 → 573001234567."""
    digits = re.sub(r'\D', '', number or '')
    if len(digits) == 10 and default_cc:
        digits = default_cc + digits
    return digits


def _render(template, values):
    out = template or ''
    for k, v in values.items():
        out = out.replace('{{' + k + '}}', str(v))
    return out


def send_sms(account, to, text):
    """Envía un SMS y devuelve el id del proveedor."""
    to_e164 = normalize_number(to, account.default_country_code)
    if not to_e164:
        raise SmsError('Número de destino inválido')
    text = (text or '').strip()
    if not text:
        raise SmsError('El mensaje está vacío')
    ptype = account.provider_type
    timeout = 20
    if ptype == 'twilio':
        url = f"https://api.twilio.com/2010-04-01/Accounts/{account.account_id}/Messages.json"
        resp = requests.post(url, timeout=timeout, auth=(account.account_id, account.api_key),
                             data={'From': account.sender, 'To': '+' + to_e164, 'Body': text})
        data = _json(resp)
        if resp.status_code >= 400:
            raise SmsError(data.get('message') or f'Twilio HTTP {resp.status_code}')
        return data.get('sid', '')
    if ptype == 'infobip':
        base = (account.base_url or '').rstrip('/')
        if not base:
            raise SmsError('Falta la URL base de Infobip (ej. https://xxxx.api.infobip.com)')
        resp = requests.post(f'{base}/sms/2/text/advanced', timeout=timeout,
                             headers={'Authorization': f'App {account.api_key}', 'Content-Type': 'application/json',
                                      'Accept': 'application/json'},
                             json={'messages': [{'from': account.sender, 'destinations': [{'to': to_e164}],
                                                 'text': text}]})
        data = _json(resp)
        if resp.status_code >= 400:
            raise SmsError(((data.get('requestError') or {}).get('serviceException') or {}).get('text')
                           or f'Infobip HTTP {resp.status_code}')
        msgs = data.get('messages') or [{}]
        return msgs[0].get('messageId', '')
    # Genérico: URL + cuerpo con plantilla {{to}} {{to_local}} {{text}} {{sender}}
    values = {'to': to_e164, 'to_plus': '+' + to_e164, 'to_local': to_e164[len(account.default_country_code or ''):],
              'text': text, 'sender': account.sender}
    headers = {}
    for line in (account.http_headers or '').splitlines():
        if ':' in line:
            k, v = line.split(':', 1)
            headers[k.strip()] = _render(v.strip(), {**values, 'api_key': account.api_key})
    body_tpl = account.http_body_template or '{"to": "{{to}}", "text": "{{text}}", "from": "{{sender}}"}'
    json_values = {k: json.dumps(v)[1:-1] for k, v in values.items()}  # texto escapado para JSON
    method = (account.http_method or 'POST').upper()
    url = _render(account.base_url, {k: requests.utils.quote(str(v)) for k, v in values.items()})
    if not url.startswith(('https://', 'http://')):
        raise SmsError('URL del proveedor inválida')
    if account.http_content_type == 'form':
        form = {}
        for pair in body_tpl.split('&'):
            if '=' in pair:
                k, v = pair.split('=', 1)
                form[k] = _render(v, values)
        resp = requests.request(method, url, timeout=timeout, headers=headers, data=form)
    elif method == 'GET':
        resp = requests.get(url, timeout=timeout, headers=headers)
    else:
        resp = requests.request(method, url, timeout=timeout, headers={'Content-Type': 'application/json', **headers},
                                data=_render(body_tpl, json_values).encode())
    if resp.status_code >= 400:
        raise SmsError(f'Proveedor HTTP {resp.status_code}: {resp.text[:200]}')
    data = _json(resp)
    msg_id = ''
    path = (account.http_id_path or '').strip()
    if path and isinstance(data, dict):
        cur = data
        for part in path.split('.'):
            cur = cur[int(part)] if isinstance(cur, list) and part.isdigit() and int(part) < len(cur) else (
                cur.get(part) if isinstance(cur, dict) else None)
            if cur is None:
                break
        msg_id = str(cur or '')
    return msg_id


def _json(resp):
    try:
        return resp.json()
    except ValueError:
        return {}


def send_sms_message(message):
    """send_outbound: mensaje saliente de una conversación SMS."""
    account = message.conversation.channel.sms_account
    if message.message_type not in ('text', 'template') or message.media_url:
        raise SmsError('Por SMS solo se puede enviar texto')
    return send_sms(account, message.conversation.contact_identifier, message.body)


def parse_inbound(account, request):
    """[(from, text, external_id)] desde la petición del proveedor."""
    ptype = account.provider_type
    data = request.data
    if ptype == 'twilio':
        return [(data.get('From', ''), data.get('Body', ''), data.get('MessageSid', ''))]
    if ptype == 'infobip':
        return [(r.get('from', ''), r.get('text') or r.get('cleanText') or '', r.get('messageId', ''))
                for r in (data.get('results') or [])]
    f_from = account.inbound_from_field or 'from'
    f_text = account.inbound_text_field or 'text'
    f_id = account.inbound_id_field or 'id'
    src = data if hasattr(data, 'get') else {}
    if not src.get(f_from):
        src = request.query_params
    return [(src.get(f_from, ''), src.get(f_text, ''), src.get(f_id, ''))]


def ingest(account, sender, text, external_id=''):
    from apps.contacts.models import Contact
    from .routing import ingest_inbound
    number = normalize_number(sender, account.default_country_code)
    if not number:
        return None
    local = number[-10:]
    contact = Contact.objects.filter(phone__endswith=local).order_by('-updated_at').first()
    name = f'{contact.first_name} {contact.last_name}'.strip() if contact else ''
    return ingest_inbound(account.channel, number, body=text or '', external_id=external_id or None,
                          name=name, contact=contact, config=account)


def test_send(account, to):
    try:
        mid = send_sms(account, to, 'Mensaje de prueba de VozipCX.')
        return True, f'Enviado (id {mid or "sin id"})'
    except SmsError as e:
        return False, str(e)
    except requests.RequestException as e:
        return False, f'No se pudo conectar con el proveedor: {e}'
