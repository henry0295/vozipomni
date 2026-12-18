"""Administración de claves de API: /api/api-keys/ (solo administradores)."""
import ipaddress

from django.contrib.auth import get_user_model
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from core.permissions import IsAdminUser

from .api_keys import ApiKey


class ApiKeySerializer(serializers.ModelSerializer):
    user_name = serializers.CharField(source='user.username', read_only=True)
    user_role = serializers.CharField(source='user.role', read_only=True, default='')
    user = serializers.PrimaryKeyRelatedField(queryset=get_user_model().objects.filter(is_active=True))

    class Meta:
        model = ApiKey
        fields = ['id', 'name', 'user', 'user_name', 'user_role', 'prefix', 'scope', 'allowed_ips', 'expires_at',
                  'is_active', 'last_used_at', 'last_used_ip', 'created_at']
        read_only_fields = ['prefix', 'last_used_at', 'last_used_ip', 'created_at']

    def validate_allowed_ips(self, value):
        nets = [n.strip() for n in (value or '').split(',') if n.strip()]
        for n in nets:
            try:
                ipaddress.ip_network(n, strict=False)
            except ValueError:
                raise serializers.ValidationError(f'IP o red inválida: {n}')
        return ', '.join(nets)


class ApiKeyViewSet(mixins.ListModelMixin, mixins.CreateModelMixin, mixins.UpdateModelMixin,
                    mixins.DestroyModelMixin, viewsets.GenericViewSet):
    serializer_class = ApiKeySerializer
    permission_classes = [IsAdminUser]
    queryset = ApiKey.objects.select_related('user')

    def create(self, request, *args, **kwargs):
        ser = self.get_serializer(data=request.data)
        ser.is_valid(raise_exception=True)
        obj, raw = ApiKey.generate(created_by=request.user, **ser.validated_data)
        data = ApiKeySerializer(obj).data
        data['key'] = raw  # única vez que se muestra
        return Response(data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'])
    def revoke(self, request, pk=None):
        key = self.get_object()
        key.is_active = False
        key.save(update_fields=['is_active'])
        return Response({'ok': True})
