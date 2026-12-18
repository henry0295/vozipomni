"""
API Habeas Data (solo administradores):
  GET  /api/habeas-data/search/?q=<teléfono|correo>   → resumen de datos encontrados
  POST /api/habeas-data/export/   {q, reason}          → descarga JSON con todos los datos
  POST /api/habeas-data/erase/    {q, reason, confirm, add_to_dnc}
  GET/POST /api/habeas-data/consents/                  → autorizaciones (POST registra una nueva)
  GET  /api/habeas-data/requests/                      → historial de solicitudes atendidas
"""
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from core.permissions import IsAdminUser

from .habeas import (ConsentRecord, DataSubjectRequest, erase_subject, export_json, find_subject,
                     normalize_identifier, summary)


def _q(request):
    q = (request.query_params.get('q') if request.method == 'GET' else request.data.get('q')) or ''
    q = q.strip()
    if len(normalize_identifier(q)) < 5:
        return None
    return q


def _log(request, kind, ident, data):
    DataSubjectRequest.objects.create(request_type=kind, identifier=normalize_identifier(ident),
                                      reason=(request.data.get('reason') or '')[:2000] if request.method != 'GET' else '',
                                      summary=data, performed_by=request.user)


class HabeasSearchView(APIView):
    permission_classes = [IsAdminUser]

    def get(self, request):
        q = _q(request)
        if not q:
            return Response({'detail': 'Indique un teléfono (mínimo 7 dígitos) o un correo.'}, status=400)
        subject = find_subject(q)
        data = summary(subject)
        _log(request, 'access', q, data)
        contacts = [{'id': c.id, 'name': f'{c.first_name} {c.last_name}'.strip(), 'phone': c.phone, 'email': c.email,
                     'list': c.contact_list.name if c.contact_list_id else ''}
                    for c in subject['contacts'].select_related('contact_list')[:50]]
        return Response({'identifier': subject['identifier'], 'counts': data, 'contacts': contacts})


class HabeasExportView(APIView):
    permission_classes = [IsAdminUser]

    def post(self, request):
        q = _q(request)
        if not q:
            return Response({'detail': 'Indique un teléfono o un correo.'}, status=400)
        subject = find_subject(q)
        _log(request, 'export', q, summary(subject))
        body = export_json(subject)
        resp = HttpResponse(body, content_type='application/json; charset=utf-8')
        stamp = timezone.now().strftime('%Y%m%d-%H%M')
        resp['Content-Disposition'] = f'attachment; filename="habeas-data-{subject["identifier"]}-{stamp}.json"'
        return resp


class HabeasEraseView(APIView):
    permission_classes = [IsAdminUser]

    def post(self, request):
        q = _q(request)
        if not q:
            return Response({'detail': 'Indique un teléfono o un correo.'}, status=400)
        ident = normalize_identifier(q)
        if (request.data.get('confirm') or '').strip() != ident:
            return Response({'detail': f'Para confirmar escriba exactamente: {ident}'}, status=400)
        if not (request.data.get('reason') or '').strip():
            return Response({'detail': 'Indique el motivo o número de radicado de la solicitud.'}, status=400)
        subject = find_subject(q)
        result = erase_subject(subject, add_to_dnc=bool(request.data.get('add_to_dnc', True)))
        _log(request, 'erase', q, result)
        return Response({'ok': True, 'result': result})


class ConsentSerializer(serializers.ModelSerializer):
    purpose_label = serializers.CharField(source='get_purpose_display', read_only=True)
    source_label = serializers.CharField(source='get_source_display', read_only=True)
    created_by_name = serializers.CharField(source='created_by.username', read_only=True, default='')

    class Meta:
        model = ConsentRecord
        fields = ['id', 'identifier', 'contact', 'purpose', 'purpose_label', 'granted', 'source', 'source_label',
                  'evidence', 'created_by_name', 'created_at']
        read_only_fields = ['created_at']

    def validate_identifier(self, value):
        value = normalize_identifier(value)
        if len(value) < 5:
            raise serializers.ValidationError('Teléfono o correo inválido')
        return value


class ConsentListView(APIView):
    permission_classes = [IsAdminUser]

    def get(self, request):
        qs = ConsentRecord.objects.select_related('created_by')
        q = request.query_params.get('q')
        if q:
            qs = qs.filter(identifier=normalize_identifier(q))
        return Response(ConsentSerializer(qs[:200], many=True).data)

    def post(self, request):
        ser = ConsentSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        ser.save(created_by=request.user)
        return Response(ser.data, status=status.HTTP_201_CREATED)


class RequestListView(APIView):
    permission_classes = [IsAdminUser]

    def get(self, request):
        rows = DataSubjectRequest.objects.select_related('performed_by')[:200]
        return Response([{'id': r.id, 'type': r.get_request_type_display(), 'identifier': r.identifier,
                          'reason': r.reason, 'summary': r.summary,
                          'by': r.performed_by.username if r.performed_by_id else '',
                          'created_at': r.created_at} for r in rows])
