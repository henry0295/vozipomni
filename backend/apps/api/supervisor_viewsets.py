"""
VozipCX — Supervisor ViewSet

Endpoints exclusivos para supervisores:
  GET  /api/supervisor/dashboard/            → métricas en tiempo real
  GET  /api/supervisor/agents/               → estado de todos los agentes
  POST /api/supervisor/spy/{call_id}/        → escuchar llamada en silencio
  POST /api/supervisor/whisper/{call_id}/    → susurrar al agente
  POST /api/supervisor/barge/{call_id}/      → entrar a la llamada
  POST /api/supervisor/force_break/{agent}/  → forzar pausa del agente
  POST /api/supervisor/force_logout/{agent}/ → desconectar agente

Solo accesible por admin y supervisor.
"""
from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView
from django.db.models import Count, Q, Avg
from django.utils import timezone
from datetime import timedelta

from core.permissions import IsAdminOrSupervisor
from core.validators import ensure_ami_safe, validate_dial_extension
from rest_framework.exceptions import ValidationError as DRFValidationError


def _supervisor_extension_or_error(request):
    """
    Extensión desde la que el supervisor escucha/susurra/entra. Debe ser una
    extensión válida y, si el supervisor tiene agente asociado, la suya propia
    (evita originar ChanSpy hacia el teléfono de otra persona).
    Devuelve (extension, None) o (None, Response de error).
    """
    raw = request.data.get('supervisor_extension')
    if not raw:
        return None, Response({'error': 'supervisor_extension requerido'}, status=status.HTTP_400_BAD_REQUEST)
    try:
        ext = validate_dial_extension(raw, 'supervisor_extension')
    except DRFValidationError:
        return None, Response({'error': 'supervisor_extension inválida'}, status=status.HTTP_400_BAD_REQUEST)
    own = getattr(getattr(request.user, 'agent_profile', None), 'sip_extension', None) \
        or getattr(getattr(request.user, 'agent', None), 'sip_extension', None)
    if own and own != ext and getattr(request.user, 'role', '') != 'admin':
        return None, Response({'error': 'Solo puede usar su propia extensión'}, status=status.HTTP_403_FORBIDDEN)
    return ext, None


class SupervisorViewSet(viewsets.ViewSet):
    """Panel de supervisión en tiempo real."""
    permission_classes = [IsAdminOrSupervisor]

    @action(detail=False, methods=['get'], url_path='dashboard')
    def dashboard(self, request):
        """Métricas globales del contact center en tiempo real."""
        from apps.agents.models import Agent
        from apps.campaigns.models import Campaign
        from apps.telephony.models import Call
        from apps.queues.models import Queue

        now = timezone.now()
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

        # Resumen de agentes
        agents = Agent.objects.all()
        agent_summary = {
            'total': agents.count(),
            'online': agents.exclude(status='offline').count(),
            'available': agents.filter(status='available').count(),
            'oncall': agents.filter(status='oncall').count(),
            'break': agents.filter(status='break').count(),
            'wrapup': agents.filter(status='wrapup').count(),
            'offline': agents.filter(status='offline').count(),
        }

        # Resumen de campañas activas
        active_campaigns = Campaign.objects.filter(status='active')

        # Llamadas del día
        calls_today = Call.objects.filter(start_time__gte=today_start)
        call_summary = {
            'total': calls_today.count(),
            'inbound': calls_today.filter(direction='inbound').count(),
            'outbound': calls_today.filter(direction='outbound').count(),
            'answered': calls_today.filter(status='completed').count(),
            'abandoned': calls_today.filter(status='abandoned').count(),
            'active_now': calls_today.filter(status__in=['initiated', 'ringing', 'answered']).count(),
        }
        answered = call_summary['answered']
        total = call_summary['total']
        call_summary['answer_rate'] = round(answered / total * 100, 1) if total > 0 else 0

        avg_talk = calls_today.filter(status='completed').aggregate(avg=Avg('talk_time'))['avg']
        call_summary['avg_talk_time'] = round(avg_talk or 0, 0)

        # Colas activas
        queue_summary = []
        for q in Queue.objects.filter(is_active=True):
            waiting = calls_today.filter(queue=q, status='ringing').count()
            queue_summary.append({
                'id': q.id,
                'name': q.name,
                'calls_waiting': waiting,
                'agents_available': agents.filter(
                    status='available',
                    queue_memberships__queue=q,
                    queue_memberships__paused=False,
                ).count(),
            })

        return Response({
            'timestamp': now.isoformat(),
            'agents': agent_summary,
            'campaigns_active': active_campaigns.count(),
            'calls': call_summary,
            'queues': queue_summary,
        })

    @action(detail=False, methods=['get'], url_path='wallboard')
    def wallboard(self, request):
        """Tablero de pared: estado en vivo de cada cola (Asterisk) + indicadores del día (BD).
        Se cachea 3 s: varios televisores consultando no multiplican las consultas a AMI."""
        from django.core.cache import cache
        data = cache.get('vozipcx:wallboard')
        if data is None:
            data = _build_wallboard()
            cache.set('vozipcx:wallboard', data, 3)
        return Response(data)

    @action(detail=False, methods=['get'], url_path='agents')
    def agents_status(self, request):
        """Lista detallada de todos los agentes con su estado actual."""
        from apps.agents.models import Agent
        from apps.telephony.models import Call

        agents = Agent.objects.select_related('user', 'current_campaign').all()

        # Obtener llamadas activas por agente en una sola query
        active_calls = {
            c.agent_id: c
            for c in Call.objects.filter(
                agent__in=agents,
                status__in=['initiated', 'ringing', 'answered'],
            ).select_related('agent')
        }

        data = []
        for a in agents:
            active_call = active_calls.get(a.id)
            data.append({
                'id': a.id,
                'agent_id': a.agent_id,
                'name': a.user.get_full_name() or a.user.username,
                'sip_extension': a.sip_extension,
                'status': a.status,
                'current_campaign': a.current_campaign.name if a.current_campaign else None,
                'calls_today': a.calls_today,
                'talk_time_today': a.talk_time_today,
                'available_time_today': a.available_time_today,
                'break_time_today': a.break_time_today,
                'wrapup_time_today': a.wrapup_time_today,
                'session_duration': a.session_duration,
                'occupancy': a.occupancy,
                'logged_in_at': a.logged_in_at,
                'current_call_id': active_call.id if active_call else None,
                'current_call_channel': active_call.channel if active_call else None,
            })
        return Response({'agents': data, 'total': len(data)})

    @action(detail=True, methods=['post'], url_path='spy')
    def spy(self, request, pk=None):
        """
        Escuchar una llamada activa en silencio (chanspy sin susurro).
        pk = Call ID de la llamada a espiar.
        """
        from apps.telephony.models import Call
        from apps.telephony.asterisk_ami import AsteriskAMI

        try:
            call = Call.objects.get(pk=pk, status__in=['initiated', 'ringing', 'answered'])
        except Call.DoesNotExist:
            return Response({'error': 'Llamada activa no encontrada'}, status=status.HTTP_404_NOT_FOUND)

        supervisor_extension, error = _supervisor_extension_or_error(request)
        if error:
            return error

        ami = AsteriskAMI()
        if ami.connect():
            try:
                ami.originate(
                    channel=f'PJSIP/{supervisor_extension}',
                    context='from-spy',
                    exten='s',
                    priority=1,
                    variable={'SPY_MODE': 'listen', 'SPY_CHANNEL': ensure_ami_safe(call.channel or '', 'channel')},
                    caller_id=f'Supervisor <{supervisor_extension}>',
                )
                ami.disconnect()
                return Response({'success': True, 'message': f'Escuchando llamada {call.call_id}'})
            except Exception as e:
                ami.disconnect()
                return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        return Response({'error': 'No se pudo conectar a Asterisk AMI'}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

    @action(detail=True, methods=['post'], url_path='whisper')
    def whisper(self, request, pk=None):
        """Susurrar al agente durante una llamada (solo el agente escucha al supervisor)."""
        from apps.telephony.models import Call
        from apps.telephony.asterisk_ami import AsteriskAMI

        try:
            call = Call.objects.get(pk=pk, status__in=['initiated', 'ringing', 'answered'])
        except Call.DoesNotExist:
            return Response({'error': 'Llamada activa no encontrada'}, status=status.HTTP_404_NOT_FOUND)

        supervisor_extension, error = _supervisor_extension_or_error(request)
        if error:
            return error

        ami = AsteriskAMI()
        if ami.connect():
            try:
                ami.originate(
                    channel=f'PJSIP/{supervisor_extension}',
                    context='from-spy',
                    exten='s',
                    priority=1,
                    variable={'SPY_MODE': 'whisper', 'SPY_CHANNEL': ensure_ami_safe(call.channel or '', 'channel')},
                    caller_id=f'Supervisor <{supervisor_extension}>',
                )
                ami.disconnect()
                return Response({'success': True, 'message': f'Susurrando al agente en llamada {call.call_id}'})
            except Exception as e:
                ami.disconnect()
                return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        return Response({'error': 'No se pudo conectar a Asterisk AMI'}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

    @action(detail=True, methods=['post'], url_path='barge')
    def barge(self, request, pk=None):
        """Entrar a la llamada (supervisor puede hablar con ambas partes)."""
        from apps.telephony.models import Call
        from apps.telephony.asterisk_ami import AsteriskAMI

        try:
            call = Call.objects.get(pk=pk, status__in=['initiated', 'ringing', 'answered'])
        except Call.DoesNotExist:
            return Response({'error': 'Llamada activa no encontrada'}, status=status.HTTP_404_NOT_FOUND)

        supervisor_extension, error = _supervisor_extension_or_error(request)
        if error:
            return error

        ami = AsteriskAMI()
        if ami.connect():
            try:
                ami.originate(
                    channel=f'PJSIP/{supervisor_extension}',
                    context='from-spy',
                    exten='s',
                    priority=1,
                    variable={'SPY_MODE': 'barge', 'SPY_CHANNEL': ensure_ami_safe(call.channel or '', 'channel')},
                    caller_id=f'Supervisor <{supervisor_extension}>',
                )
                ami.disconnect()
                return Response({'success': True, 'message': f'Unido a la llamada {call.call_id}'})
            except Exception as e:
                ami.disconnect()
                return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        return Response({'error': 'No se pudo conectar a Asterisk AMI'}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

    @action(detail=True, methods=['post'], url_path='force_break')
    def force_break(self, request, pk=None):
        """Forzar pausa de un agente (pk = Agent ID)."""
        from apps.agents.models import Agent

        try:
            agent = Agent.objects.get(pk=pk)
        except Agent.DoesNotExist:
            return Response({'error': 'Agente no encontrado'}, status=status.HTTP_404_NOT_FOUND)

        reason = request.data.get('reason', 'supervisor_forced')
        agent.status = 'break'
        agent.save(update_fields=['status', 'last_status_change'])
        return Response({
            'success': True,
            'agent_id': agent.agent_id,
            'new_status': 'break',
            'reason': reason,
        })

    @action(detail=True, methods=['post'], url_path='force_logout')
    def force_logout(self, request, pk=None):
        """Desconectar un agente forzosamente (pk = Agent ID)."""
        from apps.agents.models import Agent

        try:
            agent = Agent.objects.get(pk=pk)
        except Agent.DoesNotExist:
            return Response({'error': 'Agente no encontrado'}, status=status.HTTP_404_NOT_FOUND)

        agent.logout()
        return Response({
            'success': True,
            'agent_id': agent.agent_id,
            'new_status': 'offline',
        })


# ── Wallboard ────────────────────────────────────────────────────────────────
_QUEUE_HEAD_RE = r'^(\S+) has (\d+) calls?'
_CALLER_RE = r'^\s+\d+\.\s+\S+\s+\(wait:\s*(\d+):(\d+)'


def _asterisk_queues():
    """{cola: {'waiting': n, 'longest_wait': s, 'members': {estado: n}}} desde 'queue show'."""
    import re
    from apps.telephony.asterisk_ami import AsteriskAMI
    ami = AsteriskAMI()
    if not ami.connect():
        return None
    try:
        ami._send_command("Action: Command\r\nCommand: queue show\r\n\r\n")
        out = AsteriskAMI._strip_ami_output_prefix(ami._read_command_response(timeout=5))
    finally:
        ami.disconnect()
    queues, current, section = {}, None, None
    for line in out.splitlines():
        head = re.match(_QUEUE_HEAD_RE, line)
        if head:
            current = queues.setdefault(head.group(1), {'waiting': int(head.group(2)), 'longest_wait': 0,
                                                        'members': {}})
            section = None
            continue
        if current is None:
            continue
        stripped = line.strip()
        if stripped.startswith('Members:'):
            section = 'members'
            continue
        if stripped.startswith('Callers:') or stripped.startswith('No Callers'):
            section = 'callers'
            continue
        if section == 'callers':
            m = re.match(_CALLER_RE, line)
            if m:
                current['longest_wait'] = max(current['longest_wait'], int(m.group(1)) * 60 + int(m.group(2)))
        elif section == 'members' and stripped and not stripped.startswith('No Members'):
            low = stripped.lower()
            if 'paused' in low:
                state = 'paused'
            elif 'in use' in low or 'busy' in low or 'on hold' in low:
                state = 'busy'
            elif 'ringing' in low:
                state = 'ringing'
            elif 'not in use' in low:
                state = 'available'
            else:
                state = 'unavailable'
            current['members'][state] = current['members'].get(state, 0) + 1
    return queues


def _build_wallboard():
    from apps.agents.models import Agent
    from apps.queues.models import Queue
    from apps.telephony.models import Call

    now = timezone.now()
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    live = _asterisk_queues()
    calls_today = Call.objects.filter(start_time__gte=today, direction='inbound')

    rows = []
    for q in Queue.objects.filter(is_active=True).order_by('name'):
        qc = calls_today.filter(queue=q)
        answered = qc.filter(status='completed').count()
        abandoned = qc.filter(status='abandoned').count()
        in_sla = qc.filter(status='completed', wait_time__lte=q.service_level).count()
        offered = answered + abandoned
        avg_wait = qc.filter(status='completed').aggregate(v=Avg('wait_time'))['v'] or 0
        state = (live or {}).get(q.name, {})
        members = state.get('members', {})
        rows.append({
            'id': q.id,
            'name': q.name,
            'extension': q.extension,
            'service_level_seconds': q.service_level,
            'waiting': state.get('waiting', 0),
            'longest_wait': state.get('longest_wait', 0),
            'agents_available': members.get('available', 0),
            'agents_busy': members.get('busy', 0) + members.get('ringing', 0),
            'agents_paused': members.get('paused', 0),
            'agents_logged': sum(v for k, v in members.items() if k != 'unavailable'),
            'answered': answered,
            'abandoned': abandoned,
            'abandon_rate': round(abandoned * 100 / offered, 1) if offered else 0,
            'service_level': round(in_sla * 100 / offered, 1) if offered else None,
            'avg_wait': round(avg_wait),
        })

    agents = Agent.objects.exclude(status='offline')
    return {
        'timestamp': now.isoformat(),
        'asterisk_online': live is not None,
        'queues': rows,
        'totals': {
            'waiting': sum(r['waiting'] for r in rows),
            'longest_wait': max([r['longest_wait'] for r in rows] or [0]),
            'answered': sum(r['answered'] for r in rows),
            'abandoned': sum(r['abandoned'] for r in rows),
            'agents_online': agents.count(),
            'agents_available': agents.filter(status='available').count(),
            'agents_oncall': agents.filter(status='oncall').count(),
            'agents_break': agents.filter(status='break').count(),
            'agents_wrapup': agents.filter(status='wrapup').count(),
        },
    }
