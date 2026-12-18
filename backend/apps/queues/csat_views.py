"""
API de encuestas CSAT: /api/csat/ (lista) y /api/csat/summary/ (indicadores).
Filtros: date_from, date_to (YYYY-MM-DD), queue, agent.
"""
from django.db.models import Avg, Count, Q
from django.db.models.functions import TruncDate
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from core.permissions import IsAdminSupervisorOrAnalyst

from .models import CSATResponse


class CSATResponseSerializer(serializers.ModelSerializer):
    queue_name = serializers.CharField(source='queue.name', read_only=True, default='')
    agent_name = serializers.SerializerMethodField()

    class Meta:
        model = CSATResponse
        fields = ['id', 'score', 'queue', 'queue_name', 'agent', 'agent_name', 'call', 'caller',
                  'unique_id', 'channel', 'created_at']

    def get_agent_name(self, obj):
        if not obj.agent_id:
            return ''
        user = obj.agent.user
        return user.get_full_name() or user.username


def _csat(qs):
    """CSAT % = respuestas 4 o 5 sobre el total."""
    agg = qs.aggregate(total=Count('id'), avg=Avg('score'), happy=Count('id', filter=Q(score__gte=4)))
    total = agg['total'] or 0
    return {
        'responses': total,
        'average': round(agg['avg'], 2) if agg['avg'] else None,
        'csat': round(agg['happy'] * 100 / total, 1) if total else None,
    }


class CSATViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = CSATResponseSerializer
    permission_classes = [IsAdminSupervisorOrAnalyst]

    def get_queryset(self):
        qs = CSATResponse.objects.select_related('queue', 'agent__user')
        p = self.request.query_params
        if p.get('date_from'):
            qs = qs.filter(created_at__date__gte=p['date_from'])
        if p.get('date_to'):
            qs = qs.filter(created_at__date__lte=p['date_to'])
        if p.get('queue'):
            qs = qs.filter(queue_id=p['queue'])
        if p.get('agent'):
            qs = qs.filter(agent_id=p['agent'])
        return qs

    @action(detail=False, methods=['get'])
    def summary(self, request):
        qs = self.get_queryset()
        distribution = {str(i): 0 for i in range(1, 6)}
        for row in qs.values('score').annotate(n=Count('id')):
            distribution[str(row['score'])] = row['n']

        by_queue = []
        for row in qs.exclude(queue=None).values('queue_id', 'queue__name').annotate(n=Count('id')).order_by('-n'):
            by_queue.append({'queue': row['queue_id'], 'name': row['queue__name'],
                             **_csat(qs.filter(queue_id=row['queue_id']))})

        by_agent = []
        for row in qs.exclude(agent=None).values('agent_id', 'agent__user__first_name',
                                                  'agent__user__last_name', 'agent__user__username') \
                .annotate(n=Count('id')).order_by('-n')[:50]:
            name = f"{row['agent__user__first_name']} {row['agent__user__last_name']}".strip() \
                or row['agent__user__username']
            by_agent.append({'agent': row['agent_id'], 'name': name, **_csat(qs.filter(agent_id=row['agent_id']))})

        by_day = [
            {'date': row['day'].isoformat(), 'responses': row['n'], 'average': round(row['avg'], 2)}
            for row in qs.annotate(day=TruncDate('created_at')).values('day')
            .annotate(n=Count('id'), avg=Avg('score')).order_by('day')
        ]
        return Response({**_csat(qs), 'distribution': distribution, 'by_queue': by_queue,
                         'by_agent': by_agent, 'by_day': by_day})
