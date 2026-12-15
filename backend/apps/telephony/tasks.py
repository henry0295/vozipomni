"""
Tareas Celery para sincronización con Asterisk.

La sincronización principal se ejecuta desde signals.py usando threads directos.
Estas tareas Celery se usan para:
- Tareas periódicas programadas en beat_schedule (sync cada 5 min, health check)
- Stubs de compatibilidad para llamadas legacy (reload_asterisk_trunk.delay())
"""
import logging
from celery import shared_task
from django.db import models as models  # noqa: necesario para process_pending_callbacks

logger = logging.getLogger(__name__)


def _sync_via_signals():
    """Delegamos al mecanismo centralizado de signals.py"""
    from apps.telephony.signals import sync_asterisk_now
    sync_asterisk_now()


# ============= STUBS QUE DELEGAN A signals.py =============

def sync_sip_trunk_to_asterisk(trunk_id=None):
    logger.info(f"[stub] sync_sip_trunk_to_asterisk({trunk_id}) → delegando a signals")
    _sync_via_signals()


def sync_inbound_route_to_asterisk(route_id=None):
    logger.info(f"[stub] sync_inbound_route_to_asterisk({route_id}) → delegando a signals")
    _sync_via_signals()


def sync_outbound_route_to_asterisk(route_id=None):
    logger.info(f"[stub] sync_outbound_route_to_asterisk({route_id}) → delegando a signals")
    _sync_via_signals()


def sync_extension_to_asterisk(ext_id=None):
    logger.info(f"[stub] sync_extension_to_asterisk({ext_id}) → delegando a signals")
    _sync_via_signals()


def sync_ivr_to_asterisk(ivr_id=None):
    logger.info(f"[stub] sync_ivr_to_asterisk({ivr_id}) → delegando a signals")
    _sync_via_signals()


def sync_voicemail_to_asterisk(vm_id=None):
    logger.info(f"[stub] sync_voicemail_to_asterisk({vm_id}) → delegando a signals")
    _sync_via_signals()


def sync_time_condition_to_asterisk(cond_id=None):
    logger.info(f"[stub] sync_time_condition_to_asterisk({cond_id}) → delegando a signals")
    _sync_via_signals()


def remove_sip_trunk_from_asterisk(trunk_name=None):
    logger.info(f"[stub] remove_sip_trunk_from_asterisk({trunk_name}) → delegando a signals")
    _sync_via_signals()


def remove_inbound_route_from_asterisk(did=None):
    logger.info(f"[stub] remove_inbound_route_from_asterisk({did}) → delegando a signals")
    _sync_via_signals()


class _FakeDelay:
    """Objeto que simula .delay() y .apply_async() para no romper llamadas antiguas."""
    def __init__(self, fn):
        self._fn = fn

    def __call__(self, *args, **kwargs):
        return self._fn(*args, **kwargs)

    def delay(self, *args, **kwargs):
        return self._fn(*args, **kwargs)

    def apply_async(self, args=None, kwargs=None, **_kw):
        return self._fn(*(args or []), **(kwargs or {}))


# Permite: reload_asterisk_trunk.delay(id) o reload_asterisk_trunk(id)
def _reload_asterisk_trunk(trunk_id=None):
    logger.info(f"[stub] reload_asterisk_trunk({trunk_id}) → delegando a signals")
    _sync_via_signals()


reload_asterisk_trunk = _FakeDelay(_reload_asterisk_trunk)


@shared_task(name='apps.telephony.tasks.sync_all_telephony_config_to_redis')
def sync_all_telephony_config_to_redis():
    """Tarea periódica: re-sincronizar toda la configuración con Asterisk"""
    logger.info("[celery] sync_all_telephony_config_to_redis")
    _sync_via_signals()


@shared_task(name='apps.telephony.tasks.check_asterisk_health')
def check_asterisk_health():
    from apps.telephony.asterisk_ami import AsteriskAMI
    from django.core.cache import cache
    from core.alerts import alert, resolve
    _check_disk_space()
    try:
        ami = AsteriskAMI()
        if ami.connect():
            try:
                _check_trunk_registrations(ami)
            finally:
                ami.disconnect()
            cache.set('asterisk_health', {'status': 'connected'}, timeout=120)
            # 2 fallos seguidos antes de alertar (evita avisos por un reinicio)
            cache.delete('asterisk_health_failures')
            resolve('asterisk-down', 'Asterisk volvió a responder por AMI.')
            return {'status': 'connected'}
    except Exception as e:
        logger.error(f"Health check error: {e}")
    cache.set('asterisk_health', {'status': 'disconnected'}, timeout=120)
    failures = (cache.get('asterisk_health_failures') or 0) + 1
    cache.set('asterisk_health_failures', failures, 3600)
    if failures >= 2:
        alert('asterisk-down', 'Asterisk no responde',
              'El chequeo de salud no pudo conectar a Asterisk por AMI en los últimos 4 minutos. '
              'No se están recibiendo ni realizando llamadas. Revise: docker ps | grep asterisk')
    return {'status': 'disconnected'}


def _check_trunk_registrations(ami):
    """Alerta si una troncal con registro queda Unregistered/Rejected en 2 chequeos seguidos."""
    import re
    from django.core.cache import cache
    from core.alerts import alert, resolve
    from apps.users.system_settings import SystemSettings
    if not SystemSettings.load().get('alerts', {}).get('trunk_unregistered', True):
        return
    ami._send_command("Action: Command\r\nCommand: pjsip show registrations\r\n\r\n")
    out = AsteriskAMI_strip(ami._read_command_response(timeout=5))
    for line in out.splitlines():
        m = re.match(r'\s*(\S+?)-reg-\d+/\S+\s+\S+\s+(Registered|Unregistered|Rejected|Failed|Stopped)', line)
        if not m:
            continue
        trunk, state = m.group(1), m.group(2)
        key = f'trunk-unreg-{trunk}'
        if state == 'Registered':
            cache.delete(key + ':count')
            resolve(key, f'La troncal {trunk} volvió a registrarse.')
            continue
        count = (cache.get(key + ':count') or 0) + 1
        cache.set(key + ':count', count, 3600)
        if count >= 2:
            alert(key, f'Troncal {trunk} sin registro',
                  f'La troncal {trunk} está en estado {state}. No entrarán llamadas por ella. '
                  'Revise usuario/clave, la IP pública (NAT) y el estado del proveedor.')


def AsteriskAMI_strip(text):
    from apps.telephony.asterisk_ami import AsteriskAMI
    return AsteriskAMI._strip_ami_output_prefix(text)


def _check_disk_space():
    """Alerta si el disco de grabaciones/base de datos baja del mínimo configurado."""
    import shutil
    from core.alerts import alert, resolve
    from apps.users.system_settings import SystemSettings
    min_free = float(SystemSettings.load().get('alerts', {}).get('disk_min_free_percent', 10) or 0)
    if min_free <= 0:
        return
    for path in ('/var/spool/asterisk', '/app'):
        try:
            usage = shutil.disk_usage(path)
        except OSError:
            continue
        free_pct = usage.free * 100 / usage.total
        key = f'disk-{path}'
        if free_pct < min_free:
            alert(key, 'Poco espacio en disco',
                  f'{path}: queda {free_pct:.1f}% libre ({usage.free // (1024 ** 3)} GB). '
                  'Si el disco se llena se dejan de grabar llamadas y la base de datos puede detenerse.',
                  cooldown=6 * 3600)
        else:
            resolve(key, f'{path}: espacio libre recuperado ({free_pct:.1f}%).')


@shared_task(name='apps.telephony.tasks.run_ami_cdr_listener')
def run_ami_cdr_listener():
    """Arranca el listener AMI CDR como hilo daemon dentro del worker Celery."""
    from apps.telephony.ami_cdr_listener import start_listener, is_running
    if not is_running():
        start_listener()
        logger.info("[celery] AMI CDR Listener iniciado")
    else:
        logger.info("[celery] AMI CDR Listener ya estaba corriendo")
    return {'cdr_listener': 'running'}


# ──────────────────────────────────────────────────────────────────────────────
# Webhooks
# ──────────────────────────────────────────────────────────────────────────────

@shared_task(
    bind=True,
    name='apps.telephony.tasks.deliver_webhook',
    autoretry_for=(Exception,),
    retry_kwargs={'max_retries': 3, 'countdown': 30},
    retry_backoff=True,
)
def deliver_webhook(self, endpoint_id: int, event_type: str, payload: dict, attempt: int = 1):
    """Entrega asincrónica de un evento webhook a un endpoint externo."""
    from apps.telephony.webhook_service import WebhookService
    WebhookService.deliver_now(endpoint_id, event_type, payload, attempt)


# ──────────────────────────────────────────────────────────────────────────────
# Detección de Llamadas Huérfanas
# ──────────────────────────────────────────────────────────────────────────────

@shared_task(name='apps.telephony.tasks.detect_orphan_calls')
def detect_orphan_calls():
    """
    Detectar llamadas huérfanas sin heartbeat en los últimos 2 minutos.
    
    Una llamada se considera huérfana si:
    - Estado: initiated, ringing o answered
    - No ha recibido heartbeat en los últimos 2 minutos
    - El cliente se desconectó sin colgar
    
    Se ejecuta cada 5 minutos vía Celery Beat.
    """
    from apps.telephony.models import Call
    from django.utils import timezone
    from datetime import timedelta
    
    threshold = timezone.now() - timedelta(minutes=2)
    
    # Buscar llamadas activas
    active_calls = Call.objects.filter(
        status__in=['initiated', 'ringing', 'answered']
    )
    
    orphan_calls = []
    for call in active_calls:
        last_heartbeat_str = call.metadata.get('last_heartbeat') if call.metadata else None
        
        # Si nunca recibió heartbeat y tiene más de 2 minutos, es huérfana
        if not last_heartbeat_str:
            if call.start_time and call.start_time < threshold:
                orphan_calls.append(call)
            continue
        
        # Convertir string ISO a datetime
        try:
            from django.utils.dateparse import parse_datetime
            last_heartbeat = parse_datetime(last_heartbeat_str)
            
            if last_heartbeat and last_heartbeat < threshold:
                orphan_calls.append(call)
        except (ValueError, TypeError) as e:
            logger.error(f"Error parseando heartbeat para {call.call_id}: {e}")
            continue
    
    # Marcar llamadas huérfanas
    count = 0
    for call in orphan_calls:
        last_heartbeat = call.metadata.get('last_heartbeat', 'Nunca') if call.metadata else 'Nunca'
        
        logger.warning(
            f"📞 Llamada huérfana detectada: {call.call_id} | "
            f"Agente: {call.agent.agent_id if call.agent else 'N/A'} | "
            f"Duración estimada: {(timezone.now() - call.start_time).total_seconds():.0f}s | "
            f"Último heartbeat: {last_heartbeat}"
        )
        
        # Marcar como failed
        call.status = 'failed'
        if not call.metadata:
            call.metadata = {}
        call.metadata['orphan_reason'] = 'No heartbeat received'
        call.metadata['orphan_detected_at'] = timezone.now().isoformat()
        call.save(update_fields=['status', 'metadata'])
        
        count += 1
    
    if count > 0:
        logger.info(f"✓ Se detectaron y marcaron {count} llamadas huérfanas")
    
    return {
        'orphan_calls_detected': count,
        'orphan_call_ids': [call.call_id for call in orphan_calls]
    }


# ──────────────────────────────────────────────────────────────────────────────
# Callbacks - procesar devoluciones de llamada pendientes
# ──────────────────────────────────────────────────────────────────────────────

@shared_task(
    bind=True,
    name='apps.telephony.tasks.process_pending_callbacks',
    autoretry_for=(ConnectionError,),
    retry_kwargs={'max_retries': 2, 'countdown': 15},
)
def process_pending_callbacks(self):
    """
    Tarea periódica (cada 60s): procesa callbacks pendientes cuya hora
    programada ya llegó y origina la llamada vía AMI.
    """
    from django.utils import timezone as tz
    from apps.telephony.models import CallbackRequest
    from apps.telephony.services import CallService
    from apps.telephony.webhook_service import WebhookService

    now = tz.now()
    pending = CallbackRequest.objects.filter(
        status__in=['pending', 'scheduled'],
        scheduled_at__lte=now,
        attempts__lt=models.F('max_attempts'),
    ).select_related('agent', 'campaign')[:50]

    processed = 0
    for cb in pending:
        try:
            cb.status = 'dialing'
            cb.attempts += 1
            cb.save(update_fields=['status', 'attempts', 'updated_at'])

            # Originar la llamada
            agent_ext = cb.agent.sip_extension if cb.agent else None
            result = CallService.originate_call(
                agent_extension=agent_ext or 'callback',
                destination=cb.phone,
                caller_id='Callback',
                campaign_id=cb.campaign_id,
            )

            if result.get('success'):
                cb.status = 'completed'
                WebhookService.dispatch('callback.completed', {
                    'callback_id': cb.id,
                    'phone': cb.phone,
                    'campaign_id': cb.campaign_id,
                })
            else:
                # Si aún quedan intentos, volver a pending
                cb.status = 'pending' if cb.attempts < cb.max_attempts else 'failed'
            cb.save(update_fields=['status', 'updated_at'])
            processed += 1
        except Exception as e:
            logger.error(f"Error processing callback {cb.id}: {e}")
            cb.status = 'pending' if cb.attempts < cb.max_attempts else 'failed'
            cb.save(update_fields=['status', 'updated_at'])

    return f"Processed {processed} callbacks"


# El import de models ahora está al inicio del archivo


# ══════════════════════════════════════════════════════════════════════════════
# Antifraude
# ══════════════════════════════════════════════════════════════════════════════

@shared_task
def check_fraud_alerts():
    """Cada 2 min: umbrales de fraude (picos, internacionales, bloqueos) y publica la política en Redis."""
    from apps.telephony.security import check_alerts
    return check_alerts()


@shared_task
def reset_extension_rate_counters():
    """Diario: borra los contadores por extensión/hora que usa el dialplan (AstDB vozip_rate)."""
    from apps.telephony.asterisk_ami import AsteriskAMI
    ami = AsteriskAMI()
    if not ami.connect():
        return 'AMI no disponible'
    try:
        ami._send_command("Action: Command\r\nCommand: database deltree vozip_rate\r\n\r\n")
        ami._read_command_response()
    finally:
        ami.disconnect()
    return 'Contadores vozip_rate borrados'
