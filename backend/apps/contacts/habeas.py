"""
Habeas Data (Ley 1581 de 2012): consulta, exportación y supresión de los datos de un
titular, y registro de autorizaciones (consentimientos).

El titular se busca por teléfono (últimos 10 dígitos), correo o id de contacto. La
supresión ANONIMIZA (no borra) llamadas y conversaciones para no romper reportes
y auditoría; las grabaciones y los mensajes sí se eliminan.
"""
import json
import logging
import os
import re

from django.conf import settings
from django.db import models, transaction
from django.utils import timezone

logger = logging.getLogger(__name__)

ANON = 'Anonimizado'
ERASED_BODY = '[Eliminado por solicitud de Habeas Data]'


class ConsentRecord(models.Model):
    """Registro inmutable de autorizaciones del titular (otorgada o revocada)."""
    PURPOSES = [
        ('data_processing', 'Tratamiento de datos personales'),
        ('contact', 'Contacto comercial (llamadas)'),
        ('whatsapp', 'Mensajes por WhatsApp'),
        ('email', 'Correo electrónico'),
        ('recording', 'Grabación de llamadas'),
        ('marketing', 'Publicidad y mercadeo'),
    ]
    SOURCES = [('call', 'Llamada'), ('whatsapp', 'WhatsApp'), ('web', 'Web'), ('email', 'Correo'),
               ('import', 'Importación'), ('agent', 'Registrado por asesor'), ('other', 'Otro')]
    contact = models.ForeignKey('contacts.Contact', on_delete=models.SET_NULL, null=True, blank=True,
                                related_name='consents')
    identifier = models.CharField(max_length=120, db_index=True, verbose_name='Teléfono o correo')
    purpose = models.CharField(max_length=30, choices=PURPOSES)
    granted = models.BooleanField(default=True, verbose_name='Otorgada')
    source = models.CharField(max_length=20, choices=SOURCES, default='agent')
    evidence = models.TextField(blank=True, verbose_name='Evidencia (texto, id de grabación, URL)')
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'habeas_consents'
        ordering = ['-created_at']
        verbose_name = 'Autorización de datos'
        verbose_name_plural = 'Autorizaciones de datos'


class DataSubjectRequest(models.Model):
    """Trazabilidad de consultas, exportaciones y supresiones atendidas."""
    TYPES = [('access', 'Consulta'), ('export', 'Exportación'), ('erase', 'Supresión')]
    request_type = models.CharField(max_length=10, choices=TYPES)
    identifier = models.CharField(max_length=120, db_index=True)
    reason = models.TextField(blank=True, verbose_name='Motivo / radicado')
    summary = models.JSONField(default=dict, blank=True)
    performed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'habeas_requests'
        ordering = ['-created_at']
        verbose_name = 'Solicitud de titular'
        verbose_name_plural = 'Solicitudes de titulares'


# ── búsqueda ────────────────────────────────────────────────────────────────

def _digits(value):
    return re.sub(r'\D', '', value or '')


def normalize_identifier(value):
    value = (value or '').strip()
    if '@' in value:
        return value.lower()
    d = _digits(value)
    return d[-10:] if len(d) >= 7 else value


def find_subject(identifier):
    """QuerySets con los datos del titular."""
    from apps.contacts.models import Contact
    from apps.messaging.models import Conversation
    from apps.queues.models import CSATResponse
    from apps.recordings.models import Recording
    from apps.telephony.models import Call, CallbackRequest

    ident = normalize_identifier(identifier)
    is_email = '@' in ident
    if is_email:
        contacts = Contact.objects.filter(email__iexact=ident)
        convs = Conversation.objects.filter(models.Q(contact__in=contacts) | models.Q(contact_identifier__iexact=ident))
        calls = Call.objects.filter(contact__in=contacts)
        csat = CSATResponse.objects.none()
    else:
        contacts = Contact.objects.filter(models.Q(phone__endswith=ident) | models.Q(phone2__endswith=ident)
                                          | models.Q(phone3__endswith=ident))
        convs = Conversation.objects.filter(models.Q(contact__in=contacts) | models.Q(contact_identifier__endswith=ident))
        calls = Call.objects.filter(models.Q(contact__in=contacts) | models.Q(caller_id__endswith=ident)
                                    | models.Q(called_number__endswith=ident))
        csat = CSATResponse.objects.filter(caller__endswith=ident)
    return {
        'identifier': ident,
        'contacts': contacts,
        'conversations': convs.distinct(),
        'calls': calls.distinct(),
        'recordings': Recording.objects.filter(call__in=calls),
        'callbacks': CallbackRequest.objects.filter(contact__in=contacts) if hasattr(CallbackRequest, 'contact')
        else CallbackRequest.objects.none(),
        'csat': csat,
        'consents': ConsentRecord.objects.filter(models.Q(identifier=ident) | models.Q(contact__in=contacts)),
    }


def summary(subject):
    return {k: v.count() for k, v in subject.items() if k != 'identifier'}


# ── exportación ─────────────────────────────────────────────────────────────

def _val(v):
    if hasattr(v, 'isoformat'):
        return v.isoformat()
    return v


def _rows(qs, fields):
    return [{f: _val(getattr(o, f, None)) for f in fields} for o in qs]


def export_subject(subject):
    """Todos los datos del titular en un JSON legible (sin archivos de audio)."""
    from apps.messaging.models import Message
    data = {
        'generado': timezone.now().isoformat(),
        'titular': subject['identifier'],
        'contactos': _rows(subject['contacts'], ['id', 'first_name', 'last_name', 'email', 'phone', 'phone2', 'phone3',
                                                 'company', 'position', 'address', 'city', 'country', 'status',
                                                 'custom_fields', 'dnc_opt_out', 'whatsapp_opt_in', 'created_at']),
        'llamadas': _rows(subject['calls'], ['id', 'direction', 'caller_id', 'called_number', 'status', 'start_time',
                                             'talk_time', 'wait_time']),
        'grabaciones': _rows(subject['recordings'], ['id', 'filename', 'created_at', 'duration', 'transcription']),
        'conversaciones': [],
        'encuestas_csat': _rows(subject['csat'], ['score', 'created_at']),
        'autorizaciones': [{'finalidad': c.get_purpose_display(), 'otorgada': c.granted, 'origen': c.get_source_display(),
                            'fecha': c.created_at.isoformat(), 'evidencia': c.evidence} for c in subject['consents']],
    }
    for conv in subject['conversations'].select_related('channel'):
        data['conversaciones'].append({
            'id': conv.id, 'canal': conv.channel.channel_type, 'estado': conv.status,
            'mensajes': [{'fecha': _val(m.created_at), 'direccion': m.direction, 'tipo': m.message_type, 'texto': m.body}
                         for m in Message.objects.filter(conversation=conv).order_by('created_at')],
        })
    return data


# ── supresión ───────────────────────────────────────────────────────────────

def erase_subject(subject, *, add_to_dnc=True):
    """Anonimiza contactos, llamadas y conversaciones; borra mensajes y grabaciones."""
    from apps.chatbot.models import BotSession
    from apps.contacts.models import Blacklist
    from apps.messaging.models import Message
    from apps.recordings.models import Recording

    result = summary(subject)
    ident = subject['identifier']
    with transaction.atomic():
        # Grabaciones: archivo y registro
        files = 0
        for rec in subject['recordings']:
            if rec.file_path and os.path.isfile(rec.file_path):
                try:
                    os.remove(rec.file_path)
                    files += 1
                except OSError as e:
                    logger.warning(f'[Habeas] No se pudo borrar {rec.file_path}: {e}')
        Recording.objects.filter(pk__in=list(subject['recordings'].values_list('pk', flat=True))).delete()
        result['audio_files_deleted'] = files

        conv_ids = list(subject['conversations'].values_list('pk', flat=True))
        Message.objects.filter(conversation_id__in=conv_ids).update(body=ERASED_BODY, media_url=None, metadata={})
        BotSession.objects.filter(conversation_id__in=conv_ids).update(variables={})
        for conv in subject['conversations']:
            type(conv).objects.filter(pk=conv.pk).update(contact_identifier=f'anon-{conv.pk}', contact_name='',
                                                         metadata={})

        subject['calls'].update(caller_id='anonimo', called_number='anonimo')
        subject['csat'].update(caller='')
        subject['contacts'].update(first_name=ANON, last_name='', email='', phone='', phone2='', phone3='',
                                   company='', position='', address='', city='', custom_fields={},
                                   dnc_opt_out=True, whatsapp_opt_in=False)
        ConsentRecord.objects.filter(identifier=ident).update(evidence='')

        if add_to_dnc and '@' not in ident and ident:
            Blacklist.objects.get_or_create(phone=ident, defaults={'reason': 'Habeas Data: supresión'})
    return result


def export_json(subject):
    return json.dumps(export_subject(subject), ensure_ascii=False, indent=2, default=str)
