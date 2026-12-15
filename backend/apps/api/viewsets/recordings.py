from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.filters import SearchFilter

from apps.recordings.models import Recording

from apps.api import serializers
from core.permissions import IsAdminSupervisorOrAnalyst


class RecordingViewSet(viewsets.ModelViewSet):
    queryset = Recording.objects.all()
    serializer_class = serializers.RecordingSerializer
    # Grabaciones: admin y supervisor; analyst puede leer también
    permission_classes = [IsAdminSupervisorOrAnalyst]
    filter_backends = [DjangoFilterBackend, SearchFilter]
    search_fields = ['filename', 'call__call_id']
    filterset_fields = ['status', 'agent', 'campaign']
    # Solo lectura + borrado; POST únicamente para la acción transcribe
    http_method_names = ['get', 'post', 'delete', 'head', 'options']

    def create(self, request, *args, **kwargs):
        return Response({'detail': 'Las grabaciones las crea el sistema'}, status=status.HTTP_405_METHOD_NOT_ALLOWED)

    @action(detail=True, methods=['post'])
    def transcribe(self, request, pk=None):
        """Encola la transcripción local (servicio transcriber) y el resumen con IA."""
        import os
        from apps.recordings.tasks import transcribe_recording
        recording = self.get_object()
        if not os.getenv('TRANSCRIBER_URL', '').strip():
            return Response({'detail': 'El servicio de transcripción no está configurado (TRANSCRIBER_URL).'},
                            status=status.HTTP_400_BAD_REQUEST)
        if recording.transcription_status == 'processing':
            return Response({'detail': 'La transcripción ya está en curso'}, status=status.HTTP_409_CONFLICT)
        Recording.objects.filter(pk=recording.pk).update(transcription_status='pending')
        transcribe_recording.delay(recording.pk)
        return Response({'status': 'pending'}, status=status.HTTP_202_ACCEPTED)

    def get_queryset(self):
        qs = super().get_queryset().select_related('call', 'agent__user')
        p = self.request.query_params
        if p.get('date_from'):
            qs = qs.filter(created_at__date__gte=p['date_from'])
        if p.get('date_to'):
            qs = qs.filter(created_at__date__lte=p['date_to'])
        return qs

    @action(detail=True, methods=['get'])
    def download(self, request, pk=None):
        """Audio de la grabación (autenticado). ?inline=1 para reproducir en el navegador."""
        import mimetypes
        import os
        from django.http import Http404
        from apps.recordings.tasks import RECORDING_DIRS
        from core.files import protected_file_response

        recording = self.get_object()
        path = os.path.realpath(recording.file_path or '')
        # Solo servir archivos dentro de los directorios de grabaciones (el path viene de la BD)
        allowed = [os.path.realpath(d) for d in RECORDING_DIRS]
        not_available = Response({'error': 'El archivo de la grabación no está disponible'},
                                 status=status.HTTP_404_NOT_FOUND)
        if not recording.file_path or not any(path.startswith(d + os.sep) for d in allowed) or not os.path.isfile(path):
            return not_available

        content_type = mimetypes.guess_type(path)[0] or 'audio/wav'
        try:
            response = protected_file_response(
                path, filename=recording.filename or os.path.basename(path),
                content_type=content_type,
                as_attachment=request.query_params.get('inline') != '1')
        except Http404:
            return not_available
        Recording.objects.filter(pk=recording.pk).update(access_count=recording.access_count + 1)
        return response

    def perform_destroy(self, instance):
        import os
        if instance.file_path and os.path.exists(instance.file_path):
            try:
                os.remove(instance.file_path)
            except OSError:
                pass
        instance.delete()
