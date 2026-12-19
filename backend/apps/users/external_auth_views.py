"""
GET  /api/auth/sso/config/      (público)  → botón «Ingresar con …» en el login
GET  /api/auth/oidc/login/                 → redirige al proveedor (navegación)
GET  /api/auth/oidc/callback/              → canje del código, cookies de sesión y vuelta a /sso
GET/PUT /api/system/auth/                  → configuración LDAP/OIDC (administradores)
POST /api/system/auth/ldap-test/           → prueba de LDAP con un usuario
"""
import logging
import secrets
from urllib.parse import quote

from django.http import HttpResponseRedirect
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

from core.auth_cookies import set_auth_cookies
from core.permissions import IsAdminUser

from . import external_auth as ea
from .system_settings import SystemSettings

logger = logging.getLogger(__name__)
_STATE_KEY = 'vozipcx_oidc'


def _redirect_uri(request):
    return request.build_absolute_uri('/api/auth/oidc/callback/')


def _fail(message):
    return HttpResponseRedirect('/login?sso_error=' + quote(message[:200]))


class SsoConfigView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        oidc = SystemSettings.load().get('oidc') or {}
        ldap = SystemSettings.load().get('ldap') or {}
        enabled = bool(oidc.get('enabled') and oidc.get('issuer') and oidc.get('client_id'))
        return Response({
            'oidc': {'enabled': enabled, 'label': oidc.get('button_label') or 'Ingresar con la cuenta de la empresa',
                     'only': bool(enabled and oidc.get('disable_password_login'))},
            'ldap': {'enabled': bool(ldap.get('enabled')), 'hint': ldap.get('login_hint') or ''},
        })


class OidcLoginView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        cfg = ea.oidc_config()
        if not (cfg.get('enabled') and cfg.get('issuer') and cfg.get('client_id')):
            return _fail('El inicio de sesión con la empresa no está configurado')
        verifier, challenge = ea.pkce_pair()
        state, nonce = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
        try:
            url = ea.authorize_url(cfg, _redirect_uri(request), state, nonce, challenge)
        except Exception as e:
            logger.warning('[OIDC] discovery falló: %s', e)
            return _fail('No se pudo contactar al proveedor de identidad')
        request.session[_STATE_KEY] = {'state': state, 'nonce': nonce, 'verifier': verifier}
        return HttpResponseRedirect(url)


class OidcCallbackView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        saved = request.session.pop(_STATE_KEY, None) or {}
        if request.query_params.get('error'):
            return _fail(request.query_params.get('error_description') or request.query_params['error'])
        if not saved or not secrets.compare_digest(saved.get('state', ''), request.query_params.get('state', '')):
            return _fail('La sesión de inicio expiró, intente de nuevo')
        cfg = ea.oidc_config()
        try:
            claims = ea.exchange_code(cfg, request.query_params.get('code', ''), _redirect_uri(request),
                                      saved['verifier'], saved['nonce'])
            user = ea.user_from_claims(cfg, claims)
        except Exception as e:
            logger.warning('[OIDC] ingreso fallido: %s', e)
            return _fail(str(e) if isinstance(e, ValueError) else 'No se pudo validar la identidad')
        if not user:
            return _fail('Su usuario no tiene acceso a VozipCX. Contacte al administrador.')
        refresh = RefreshToken.for_user(user)
        from django.contrib.auth.models import update_last_login
        update_last_login(None, user)
        response = HttpResponseRedirect('/sso')
        return set_auth_cookies(response, request, str(refresh.access_token), str(refresh))


SECRET_FIELDS = {'client_secret'}


class AuthSettingsView(APIView):
    permission_classes = [IsAdminUser]

    def get(self, request):
        data = SystemSettings.load()
        oidc = dict(data.get('oidc') or {})
        oidc['client_secret_set'] = bool(oidc.pop('client_secret', ''))
        return Response({'ldap': data.get('ldap') or {}, 'oidc': oidc,
                         'redirect_uri': _redirect_uri(request)})

    def put(self, request):
        ldap = request.data.get('ldap')
        oidc = request.data.get('oidc')
        update = {}
        if isinstance(ldap, dict):
            update['ldap'] = {k: ldap.get(k) for k in (
                'enabled', 'server', 'port', 'use_ssl', 'start_tls', 'verify_cert', 'bind_template', 'search_base',
                'user_attribute', 'required_group', 'group_roles', 'default_role', 'auto_create', 'sync_role',
                'login_hint') if k in ldap}
        if isinstance(oidc, dict):
            cur = SystemSettings.load().get('oidc') or {}
            clean = {k: oidc.get(k) for k in (
                'enabled', 'issuer', 'client_id', 'scopes', 'button_label', 'allowed_domains', 'groups_claim',
                'group_roles', 'default_role', 'auto_create', 'sync_role', 'username_from_email',
                'disable_password_login') if k in oidc}
            secret = (oidc.get('client_secret') or '').strip()
            clean['client_secret'] = ea.encrypt_secret(secret) if secret else cur.get('client_secret', '')
            if clean.get('issuer'):
                clean['issuer'] = str(clean['issuer']).strip().rstrip('/')
                if not clean['issuer'].startswith('https://'):
                    return Response({'detail': 'El emisor (issuer) debe empezar por https://'}, status=400)
            update['oidc'] = clean
        for section in update.values():
            if section.get('default_role') and section['default_role'] not in ea.ROLES | {''}:
                return Response({'detail': 'Rol por defecto inválido'}, status=400)
        SystemSettings.save_data(update)
        return self.get(request)


class LdapTestView(APIView):
    permission_classes = [IsAdminUser]

    def post(self, request):
        ok, detail = ea.test_ldap(request.data.get('ldap') or {}, request.data.get('username') or '',
                                  request.data.get('password') or '')
        return Response({'ok': ok, 'detail': detail}, status=200 if ok else 400)
