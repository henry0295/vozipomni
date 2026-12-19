from rest_framework import generics, permissions, status
from rest_framework.response import Response
from core.throttling import AnonRateThrottle
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView
from core.auth_cookies import (
    REFRESH_COOKIE, clear_auth_cookies, set_auth_cookies, strip_tokens, wants_body_tokens,
)
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework.decorators import api_view, permission_classes
from apps.api.serializers import UserSerializer
from apps.api.auth_serializers import CustomTokenObtainPairSerializer


class LoginRateThrottle(AnonRateThrottle):
    """Throttle estricto para el endpoint de login (5/minuto por defecto)"""
    scope = 'login'


class CustomTokenObtainPairView(TokenObtainPairView):
    """
    Vista personalizada para login que incluye información del usuario
    """
    serializer_class = CustomTokenObtainPairSerializer
    throttle_classes = [LoginRateThrottle]

    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        if response.status_code == 200 and _password_login_disabled():
            from django.contrib.auth import get_user_model
            username = (request.data.get('username') or '').strip()
            user = get_user_model().objects.filter(username__iexact=username).first()
            if not (user and user.is_superuser):
                return Response({'detail': 'Ingrese con el botón de la cuenta de la empresa (SSO).'},
                                status=status.HTTP_403_FORBIDDEN)
        if response.status_code == 200:
            data = response.data
            set_auth_cookies(response, request, data.get('access'), data.get('refresh'))
            if not wants_body_tokens(request):
                response.data = strip_tokens(data)
        return response


def _password_login_disabled():
    from apps.users.system_settings import SystemSettings
    oidc = SystemSettings.load().get('oidc') or {}
    return bool(oidc.get('enabled') and oidc.get('disable_password_login'))


class RefreshRateThrottle(AnonRateThrottle):
    scope = 'token_refresh'


class CookieTokenRefreshView(TokenRefreshView):
    """Renueva el access token con el refresh del cuerpo o de la cookie httpOnly."""
    throttle_classes = [RefreshRateThrottle]

    def post(self, request, *args, **kwargs):
        refresh = request.data.get('refresh') or request.COOKIES.get(REFRESH_COOKIE)
        if not refresh:
            return Response({'detail': 'No hay sesión'}, status=status.HTTP_401_UNAUTHORIZED)
        serializer = self.get_serializer(data={'refresh': refresh})
        try:
            serializer.is_valid(raise_exception=True)
        except TokenError:
            return clear_auth_cookies(Response({'detail': 'Sesión expirada'}, status=status.HTTP_401_UNAUTHORIZED))
        except Exception:
            return clear_auth_cookies(Response({'detail': 'Sesión expirada'}, status=status.HTTP_401_UNAUTHORIZED))
        data = serializer.validated_data
        response = Response(data if wants_body_tokens(request) else {'ok': True})
        return set_auth_cookies(response, request, data.get('access'), data.get('refresh'))


class CurrentUserView(generics.RetrieveAPIView):
    """
    Vista para obtener los datos del usuario autenticado actual
    """
    serializer_class = UserSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_object(self):
        """
        Retorna el usuario autenticado actual
        """
        return self.request.user
    
    def retrieve(self, request, *args, **kwargs):
        """
        Personalización de la respuesta para incluir información adicional
        """
        user = self.get_object()
        serializer = self.get_serializer(user)
        return Response(serializer.data)


@api_view(['POST'])
@permission_classes([permissions.AllowAny])
def LogoutView(request):
    """
    Vista para logout.
    Invalida (blacklist) el refresh token recibido en el body para que
    no pueda usarse para obtener nuevos access tokens.
    El access token vigente expira por sí solo según ACCESS_TOKEN_LIFETIME.
    Body: { "refresh": "<refresh_token>" }
    """
    refresh_token = request.data.get('refresh') or request.COOKIES.get(REFRESH_COOKIE)
    if refresh_token:
        try:
            token = RefreshToken(refresh_token)
            token.blacklist()
        except TokenError:
            # Token ya expirado, inválido o ya en la blacklist — no es un error
            pass

    return clear_auth_cookies(Response(
        {'message': 'Logout exitoso'},
        status=status.HTTP_200_OK
    ))
