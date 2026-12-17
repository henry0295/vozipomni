"""
Sesión del navegador con JWT en cookies httpOnly (el JavaScript nunca ve los tokens).

- Login / refresh escriben `vozip_access` (path /) y `vozip_refresh` (path /api/auth/),
  ambas HttpOnly + SameSite=Strict (+ Secure si la petición llegó por HTTPS).
- CookieJWTAuthentication: usa el encabezado Authorization si viene (integraciones,
  scripts); si no, la cookie. Con cookie, los métodos que modifican datos exigen el
  encabezado X-Requested-With (un sitio externo no puede añadirlo sin CORS): anti-CSRF.
- Clientes no navegador que necesiten los tokens en el cuerpo envían
  `X-Auth-Mode: bearer` en el login/refresh.
"""
from django.conf import settings
from rest_framework import exceptions
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.settings import api_settings as jwt_settings

ACCESS_COOKIE = 'vozip_access'
REFRESH_COOKIE = 'vozip_refresh'
REFRESH_PATH = '/api/auth/'
_SAFE = ('GET', 'HEAD', 'OPTIONS')
_BOGUS = {'', 'null', 'undefined', 'none'}


def wants_body_tokens(request):
    return (request.headers.get('X-Auth-Mode') or '').lower() == 'bearer'


def _secure(request):
    return request.is_secure() or getattr(settings, 'AUTH_COOKIE_SECURE', False)


def set_auth_cookies(response, request, access=None, refresh=None):
    common = {'httponly': True, 'samesite': 'Strict', 'secure': _secure(request)}
    if access:
        response.set_cookie(ACCESS_COOKIE, access, path='/',
                            max_age=int(jwt_settings.ACCESS_TOKEN_LIFETIME.total_seconds()), **common)
    if refresh:
        response.set_cookie(REFRESH_COOKIE, refresh, path=REFRESH_PATH,
                            max_age=int(jwt_settings.REFRESH_TOKEN_LIFETIME.total_seconds()), **common)
    return response


def clear_auth_cookies(response):
    response.delete_cookie(ACCESS_COOKIE, path='/', samesite='Strict')
    response.delete_cookie(REFRESH_COOKIE, path=REFRESH_PATH, samesite='Strict')
    # Cookies legibles por JS de versiones anteriores del frontend
    response.delete_cookie('access_token', path='/')
    response.delete_cookie('refresh_token', path='/')
    return response


def strip_tokens(data):
    """Quita access/refresh del cuerpo de la respuesta (navegador)."""
    if isinstance(data, dict):
        return {k: v for k, v in data.items() if k not in ('access', 'refresh')}
    return data


class CookieJWTAuthentication(JWTAuthentication):
    def authenticate(self, request):
        header = self.get_header(request)
        if header is not None:
            raw = self.get_raw_token(header)
            # "Bearer null" de páginas antiguas: ignorar y usar la cookie
            if raw is not None and raw.decode(errors='ignore').strip().lower() not in _BOGUS:
                validated = self.get_validated_token(raw)
                return self.get_user(validated), validated

        raw = request.COOKIES.get(ACCESS_COOKIE)
        if not raw:
            return None
        if request.method not in _SAFE and not request.headers.get('X-Requested-With'):
            raise exceptions.PermissionDenied('Falta el encabezado X-Requested-With (protección CSRF).')
        validated = self.get_validated_token(raw.encode())
        return self.get_user(validated), validated
