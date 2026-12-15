from celery import shared_task
from django.utils import timezone
from datetime import timedelta
import logging
import os
from config.recording_config import RECORDING_RETENTION

logger = logging.getLogger(__name__)

# MixMonitor escribe en el spool de Asterisk (volumen asterisk_spool montado en backend y celery)
RECORDING_DIRS = ('/var/spool/asterisk/monitor', '/app/recordings')
RECORDING_EXTS = ('.wav', '.wav49', '.gsm', '.mp3', '.ogg')


def _id_in_name(token: str, fname: str) -> bool:
    """El Uniqueid de Asterisk (p. ej. 1727630981.12) aparece completo en el nombre, no como parte
    de otro (1727630981.123) — los nombres del dialplan son FECHA_${UNIQUEID}_origen_destino.wav."""
    import re
    return bool(token) and re.search(rf'(?<![\d.]){re.escape(token)}(?![\d])', fname) is not None


def find_recording_file(unique_id: str = '', call_id: str = '') -> str:
    raw_id = (call_id or '').replace('ast-', '')
    for rdir in RECORDING_DIRS:
        if not os.path.isdir(rdir):
            continue
        try:
            names = os.listdir(rdir)
        except OSError:
            continue
        for fname in names:
            if not fname.lower().endswith(RECORDING_EXTS):
                continue
            if _id_in_name(unique_id, fname) or (raw_id != unique_id and _id_in_name(raw_id, fname)):
                candidate = os.path.join(rdir, fname)
                try:
                    if os.path.getsize(candidate) > 100:
                        return candidate
                except OSError:
                    continue
    return ''


@shared_task(
    bind=True,
    autoretry_for=(Exception,),
    retry_kwargs={'max_retries': 3, 'countdown': 30},
    retry_backoff=True,
    name='recordings.link_recording_to_call',
)
def link_recording_to_call(self, call_id: str):
    """
    Tarea diferida para vincular el archivo de grabación a un Call.
    Se lanza con countdown=30s desde el listener CDR para dar tiempo a que
    MixMonitor cierre el archivo WAV correctamente antes de buscar el archivo.
    Reintenta hasta 3 veces con backoff si el archivo aún no está disponible.
    """
    from apps.telephony.models import Call
    from apps.recordings.models import Recording

    try:
        call = Call.objects.get(call_id=call_id)
    except Call.DoesNotExist:
        logger.warning(f"[Recording] Call {call_id} no encontrado para vincular grabación")
        return

    unique_id = call.unique_id or ''
    found_path = find_recording_file(unique_id, call_id)

    if not found_path:
        if self.request.retries >= self.max_retries:
            logger.warning(f"[Recording] Sin archivo de grabación para call {call_id} (unique_id={unique_id})")
            return
        logger.debug(f"[Recording] Archivo no encontrado para call {call_id} (unique_id={unique_id}), reintentando…")
        raise self.retry(countdown=30)

    file_size = os.path.getsize(found_path)
    filename = os.path.basename(found_path)

    Recording.objects.update_or_create(
        call=call,
        defaults={
            'filename': filename,
            'file_path': found_path,
            'file_size': file_size,
            'duration': call.talk_time or 0,
            'format': filename.rsplit('.', 1)[-1] if '.' in filename else 'wav',
            'status': 'completed',
            'agent': call.agent,
            'campaign': call.campaign if hasattr(call, 'campaign') else None,
        },
    )
    call.recording_file = found_path
    call.is_recorded = True
    call.save(update_fields=['recording_file', 'is_recorded'])
    logger.info(f"[Recording] ✓ Grabación vinculada a call {call_id}: {filename} ({file_size} bytes)")


@shared_task(
    name='recordings.scan_unlinked_recordings',
)
def scan_unlinked_recordings():
    """
    Tarea periódica que escanea el directorio de grabaciones y vincula
    cualquier archivo que aún no tenga un registro Recording en la BD.
    Útil como red de seguridad para llamadas que fallaron en la vinculación inicial.
    """
    from apps.telephony.models import Call
    from apps.recordings.models import Recording

    linked = 0
    pending = [c for c in Call.objects.filter(recording_file='').exclude(unique_id='')
               .order_by('-start_time')[:500]]
    for rdir in RECORDING_DIRS:
        if not os.path.isdir(rdir) or not pending:
            continue
        for fname in os.listdir(rdir):
            if not fname.lower().endswith(RECORDING_EXTS):
                continue
            full_path = os.path.join(rdir, fname)
            try:
                if os.path.getsize(full_path) < 100:
                    continue
            except OSError:
                continue
            # Ya vinculado
            if Recording.objects.filter(file_path=full_path).exists():
                continue
            # Identificar la llamada por el Uniqueid del nombre de archivo
            matched_call = next((c for c in pending if _id_in_name(c.unique_id, fname)), None)
            if matched_call:
                pending.remove(matched_call)
            if matched_call:
                file_size = os.path.getsize(full_path)
                Recording.objects.update_or_create(
                    call=matched_call,
                    defaults={
                        'filename': fname,
                        'file_path': full_path,
                        'file_size': file_size,
                        'duration': matched_call.talk_time or 0,
                        'format': fname.rsplit('.', 1)[-1],
                        'status': 'completed',
                        'agent': matched_call.agent,
                    },
                )
                matched_call.recording_file = full_path
                matched_call.is_recorded = True
                matched_call.save(update_fields=['recording_file', 'is_recorded'])
                linked += 1

    if linked:
        logger.info(f"[Recording] Scan periódico: {linked} grabaciones vinculadas")
    return linked


@shared_task(
    name='recordings.cleanup_old_recordings',
)
def cleanup_old_recordings():
    """
    Política de retención de grabaciones (ejecutar diariamente a las 02:00 via Celery Beat):
      - ARCHIVE_DAYS: archivar grabaciones más antiguas que N días (marcarlas como 'archived')
      - DELETE_DAYS:  eliminar físicamente los archivos archivados más antiguos que N días

    Configurable con variables en RECORDING_RETENTION:
      ARCHIVE_DAYS = 90   → archivar después de 90 días
      DELETE_DAYS  = 180  → eliminar archivo físico después de 180 días
    """
    from apps.recordings.models import Recording

    archive_days = RECORDING_RETENTION.get('ARCHIVE_DAYS', 90)
    delete_days  = RECORDING_RETENTION.get('DELETE_DAYS', 180)

    # ── 1. Archivar grabaciones completadas antiguas ─────────────────────────
    archive_cutoff = timezone.now() - timedelta(days=archive_days)
    to_archive = Recording.objects.filter(
        created_at__lt=archive_cutoff,
        status='completed',
    )
    archived_count = to_archive.update(status='archived', archived_at=timezone.now())

    if archived_count:
        logger.info(f"[Retention] Archivadas {archived_count} grabaciones (>{archive_days} días)")

    # ── 2. Eliminar archivos físicos de grabaciones muy antiguas ─────────────
    delete_cutoff = timezone.now() - timedelta(days=delete_days)
    to_delete = Recording.objects.filter(
        created_at__lt=delete_cutoff,
        status='archived',
    ).exclude(file_path='')

    deleted_count = 0
    deleted_bytes = 0
    if not RECORDING_RETENTION.get('DELETE_ENABLED', False):
        pending = to_delete.count()
        if pending:
            logger.info(
                f"[Retention] Borrado desactivado (RECORDING_DELETE_ENABLED=false): "
                f"habría borrado {pending} archivos (>{delete_days} días)"
            )
        return {
            'archived': archived_count,
            'deleted': 0,
            'would_delete': pending,
            'freed_mb': 0,
            'delete_enabled': False,
        }
    for recording in to_delete.iterator(chunk_size=500):
        try:
            if recording.file_path and os.path.exists(recording.file_path):
                size = os.path.getsize(recording.file_path)
                os.remove(recording.file_path)
                deleted_bytes += size
                logger.debug(f"[Retention] Eliminado archivo: {recording.file_path}")

            # Conservar el registro en BD, solo limpiar la ruta
            recording.file_path = ''
            recording.status = 'archived'
            recording.save(update_fields=['file_path'])
            deleted_count += 1
        except Exception as e:
            logger.error(f"[Retention] Error eliminando {recording.file_path}: {e}")

    deleted_mb = deleted_bytes / (1024 * 1024)
    if deleted_count:
        logger.info(
            f"[Retention] Eliminados {deleted_count} archivos ({deleted_mb:.1f} MB liberados)"
        )

    return {
        'archived': archived_count,
        'deleted': deleted_count,
        'freed_mb': round(deleted_mb, 2),
        'delete_enabled': True,
    }


@shared_task(
    bind=True,
    autoretry_for=(Exception,),
    retry_kwargs={'max_retries': 2, 'countdown': 60},
    name='recordings.transcribe_recording',
)
def transcribe_recording(self, recording_id: int):
    """
    Transcribir una grabación usando Whisper (modelo local, sin dependencia de APIs externas).

    Modelos disponibles (orden de velocidad/calidad):
      tiny, base, small, medium, large, large-v2, large-v3
    Se configura con la variable de entorno WHISPER_MODEL (default: 'base').

    El archivo debe estar en formato WAV, MP3, GSM o cualquier formato soportado por ffmpeg.
    """
    from apps.recordings.models import Recording

    try:
        recording = Recording.objects.get(id=recording_id)
    except Recording.DoesNotExist:
        logger.warning(f"[Whisper] Recording {recording_id} no encontrado")
        return f"Recording {recording_id} not found"

    if not recording.file_path or not os.path.exists(recording.file_path):
        logger.warning(f"[Whisper] Archivo no encontrado: {recording.file_path}")
        recording.transcription_status = 'failed'
        recording.save(update_fields=['transcription_status'])
        return "File not found"

    recording.transcription_status = 'processing'
    recording.save(update_fields=['transcription_status'])

    base = os.getenv('TRANSCRIBER_URL', '').rstrip('/')
    if not base:
        recording.transcription_status = 'failed'
        recording.save(update_fields=['transcription_status'])
        logger.error('[Transcripción] TRANSCRIBER_URL no está definido: no hay servicio de transcripción')
        return 'Transcriber not configured'

    import requests
    try:
        resp = requests.post(f'{base}/transcribe',
                             json={'path': recording.file_path, 'language': os.getenv('WHISPER_LANGUAGE', 'es')},
                             timeout=1800)
        data = resp.json() if resp.content else {}
        if resp.status_code >= 400:
            raise RuntimeError(data.get('error') or f'HTTP {resp.status_code}')
    except requests.ConnectionError as e:
        # El modelo puede estar cargando en el primer uso
        if self.request.retries < self.max_retries:
            raise self.retry(exc=e, countdown=60)
        recording.transcription_status = 'failed'
        recording.save(update_fields=['transcription_status'])
        return 'Transcriber unavailable'
    except Exception as e:
        logger.error(f"[Transcripción] Error en recording {recording_id}: {e}")
        recording.transcription_status = 'failed'
        recording.save(update_fields=['transcription_status'])
        return f'Error: {str(e)[:200]}'

    text = (data.get('text') or '').strip()
    recording.transcription = text
    recording.transcription_status = 'completed' if text else 'failed'
    recording.save(update_fields=['transcription', 'transcription_status'])
    logger.info(f"[Transcripción] Recording {recording_id}: {len(text)} caracteres")
    if text:
        summarize_recording.delay(recording_id)
    return {'recording_id': recording_id, 'chars': len(text), 'duration': data.get('duration')}


@shared_task(name='recordings.summarize_recording', ignore_result=True)
def summarize_recording(recording_id: int):
    """Resumen de la llamada con el proveedor de IA activo (si hay uno).
    Los datos personales se enmascaran antes de enviar el texto."""
    import time
    from apps.recordings.models import Recording
    from apps.chatbot import ai
    from apps.chatbot.models import AIProvider

    rec = Recording.objects.filter(id=recording_id).first()
    if not rec or not (rec.transcription or '').strip():
        return
    provider = AIProvider.objects.filter(is_active=True).order_by('id').first()
    if not provider:
        return
    text = rec.transcription[:12000]
    mapping = {}
    if provider.mask_personal_data:
        text, mapping = ai.mask(text)
    system = (
        'Eres analista de calidad de un contact center. Lee la transcripción de una llamada en '
        'español y responde SOLO un JSON: {"resumen": "<2-4 frases>", "motivo": "<motivo de la llamada>", '
        '"resultado": "<resuelto|no_resuelto|seguimiento|desconocido>", "sentimiento": '
        '"<positivo|neutral|negativo>", "acciones": ["<compromisos o tareas pendientes>"]}. '
        'Copia marcadores como [DOC_1] o [TEL_1] tal cual. No inventes información.'
    )
    t0 = time.monotonic()
    try:
        ai._check_budget(provider)
        result, usage = ai.chat_json(provider, system, text)
        if mapping:
            result = ai.unmask(result, mapping)
        ai._log(provider, 'call_summary', 'ok', usage, t0, result=str(result.get('resultado', '')))
    except Exception as e:
        ai._log(provider, 'call_summary', 'error', {}, t0, error=str(e))
        logger.warning(f"[Resumen IA] Recording {recording_id}: {e}")
        return
    rec.summary = {k: result.get(k) for k in ('resumen', 'motivo', 'resultado', 'sentimiento', 'acciones')}
    rec.save(update_fields=['summary'])
