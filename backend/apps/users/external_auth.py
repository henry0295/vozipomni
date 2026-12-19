"""
Inicio de sesión con directorio de la empresa (opcional):

- LDAP / Active Directory: el usuario entra con su usuario y contraseña de red.
  Se valida con un bind directo (sin cuenta de servicio) y el rol se asigna según
  los grupos (memberOf).
- SSO OIDC (Microsoft Entra ID, Google Workspace, Keycloak, Okta…): botón
  «Ingresar con …» en el login, flujo authorization code + PKCE.

Configuración en Ajustes > Inicio de sesión (SystemSettings: 'ldap' y 'oidc').
Los secretos (client_secret) se guardan cifrados con FIELD_ENCRYPTION_KEY.
"""
import base64
import hashlib
import logging
import secrets

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.backends import BaseBackend

logger = logging.getLogger(__name__)

ROLES = {'admin', 'supervisor', 'analyst', 'agent'}


# ── cifrado de secretos guardados en SystemSettings ──────────────────────────

def _fernet():
    from cryptography.fernet import Fernet
    key = getattr(settings, 'FIELD_ENCRYPTION_KEY', '') or ''
    if not key:
        return None
    return Fernet(key.encode() if isinstance(key, str) else key)


def encrypt_secret(value):
    f = _fernet()
    return ('enc:' + f.encrypt(value.encode()).decode()) if (f and value) else value


def decrypt_secret(value):
    if not value or not str(value).startswith('enc:'):
        return value or ''
    f = _fernet()
    try:
        return f.decrypt(value[4:].encode()).decode() if f else ''
    except Exception:
        logger.warning('No se pudo descifrar un secreto de autenticación externa')
        return ''


def _config(section):
    from .system_settings import SystemSettings
    return SystemSettings.load().get(section) or {}


def _role_for(groups, mapping, default):
    """mapping: {"admin": ["CN=TI,..." | "grupo-ti"], ...}. Gana el rol de mayor privilegio."""
    normalized = {str(g).lower() for g in groups or []}
    short = {g.split(',')[0].removeprefix('cn=') for g in normalized}
    for role in ('admin', 'supervisor', 'analyst', 'agent'):
        for g in (mapping or {}).get(role) or []:
            g = str(g).strip().lower()
            if g and (g in normalized or g in short):
                return role
    return default if default in ROLES else None


def provision_user(username, *, email='', first_name='', last_name='', role=None, source='', cfg=None):
    """Crea o actualiza el usuario local. Devuelve None si no hay rol o no se permite crear."""
    User = get_user_model()
    cfg = cfg or {}
    username = (username or '').strip().lower()[:150]
    if not username:
        return None
    user = User.objects.filter(username__iexact=username).first()
    if not user and email:
        user = User.objects.filter(email__iexact=email).first()
    if not user:
        if not cfg.get('auto_create', True) or not role:
            logger.info('[%s] Usuario %s sin cuenta local y sin alta automática', source, username)
            return None
        user = User(username=username, role=role)
        user.set_unusable_password()
    if not user.is_active:
        return None
    if email:
        user.email = email
    if first_name:
        user.first_name = first_name[:150]
    if last_name:
        user.last_name = last_name[:150]
    # El rol se sincroniza en cada ingreso salvo para superusuarios locales
    if role and cfg.get('sync_role', True) and not user.is_superuser:
        user.role = role
    user.save()
    return user


# ── LDAP / Active Directory ─────────────────────────────────────────────────

class LDAPBackend(BaseBackend):
    """Backend de Django: authenticate(username, password) contra LDAP si está activo."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        cfg = _config('ldap')
        if not cfg.get('enabled') or not username or not password:
            return None
        return ldap_authenticate(cfg, username, password)

    def get_user(self, user_id):
        return get_user_model().objects.filter(pk=user_id, is_active=True).first()


def ldap_authenticate(cfg, username, password):
        try:
            from ldap3 import ALL, SUBTREE, Connection, Server, Tls
            from ldap3.utils.conv import escape_filter_chars
        except ImportError:
            logger.error('[LDAP] Falta la librería ldap3')
            return None
        username = username.strip()
        if any(c in username for c in '()*\\\x00') or len(username) > 120:
            return None
        bind_user = (cfg.get('bind_template') or '{username}').replace('{username}', username)
        try:
            import ssl
            tls = Tls(validate=ssl.CERT_REQUIRED if cfg.get('verify_cert', True) else ssl.CERT_NONE)
            server = Server(cfg.get('server', ''), port=int(cfg.get('port') or (636 if cfg.get('use_ssl') else 389)),
                            use_ssl=bool(cfg.get('use_ssl')), tls=tls, get_info=ALL, connect_timeout=5)
            conn = Connection(server, user=bind_user, password=password, receive_timeout=10, raise_exceptions=False)
            if cfg.get('start_tls') and not cfg.get('use_ssl'):
                conn.open()
                conn.start_tls()
            if not conn.bind():
                logger.info('[LDAP] Bind rechazado para %s', username)
                return None
            attrs = {'mail': '', 'givenName': '', 'sn': '', 'memberOf': []}
            base = cfg.get('search_base') or ''
            if base:
                attr = cfg.get('user_attribute') or 'sAMAccountName'
                conn.search(base, f'({attr}={escape_filter_chars(username)})', SUBTREE,
                            attributes=['mail', 'givenName', 'sn', 'memberOf'], size_limit=1)
                if conn.entries:
                    e = conn.entries[0]
                    attrs = {k: (e[k].values if k == 'memberOf' else (e[k].value or ''))
                             for k in attrs if k in e.entry_attributes}
            conn.unbind()
        except Exception as e:
            logger.warning('[LDAP] Error autenticando %s: %s', username, e)
            return None
        groups = attrs.get('memberOf') or []
        required = (cfg.get('required_group') or '').strip().lower()
        if required and not any(required == g.lower() or g.lower().startswith(f'cn={required},') for g in groups):
            logger.info('[LDAP] %s no pertenece al grupo requerido', username)
            return None
        role = _role_for(groups, cfg.get('group_roles'), cfg.get('default_role') or 'agent')
        local = username.split('@')[0].split('\\')[-1]
        return provision_user(local, email=attrs.get('mail') or '', first_name=attrs.get('givenName') or '',
                              last_name=attrs.get('sn') or '', role=role, source='LDAP', cfg=cfg)


def test_ldap(cfg, username, password):
    """Prueba desde Ajustes (con la configuración del formulario, sin guardarla): (ok, detalle)."""
    if not username or not password:
        return False, 'Indique un usuario y contraseña de prueba'
    user = ldap_authenticate({**(_config('ldap') or {}), **(cfg or {})}, username, password)
    if user:
        return True, f'Correcto: {user.username} con rol {user.role}'
    return False, 'No se pudo validar (revise servidor, plantilla de usuario, grupos o la contraseña). Detalle en el log del backend.'


# ── OIDC ────────────────────────────────────────────────────────────────────

def oidc_config():
    cfg = dict(_config('oidc'))
    cfg['client_secret'] = decrypt_secret(cfg.get('client_secret', ''))
    return cfg


def _discovery(issuer):
    import requests
    from django.core.cache import cache
    key = f'oidc:disc:{issuer}'
    data = cache.get(key)
    if not data:
        resp = requests.get(issuer.rstrip('/') + '/.well-known/openid-configuration', timeout=10)
        resp.raise_for_status()
        data = resp.json()
        cache.set(key, data, 3600)
    return data


def pkce_pair():
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
    return verifier, challenge


def authorize_url(cfg, redirect_uri, state, nonce, challenge):
    from urllib.parse import urlencode
    disc = _discovery(cfg['issuer'])
    params = {'response_type': 'code', 'client_id': cfg['client_id'], 'redirect_uri': redirect_uri,
              'scope': cfg.get('scopes') or 'openid email profile', 'state': state, 'nonce': nonce,
              'code_challenge': challenge, 'code_challenge_method': 'S256'}
    return disc['authorization_endpoint'] + '?' + urlencode(params)


def exchange_code(cfg, code, redirect_uri, verifier, nonce):
    """Canje del código en canal servidor-servidor (TLS) y validación del id_token."""
    import jwt
    import requests
    disc = _discovery(cfg['issuer'])
    resp = requests.post(disc['token_endpoint'], timeout=15, data={
        'grant_type': 'authorization_code', 'code': code, 'redirect_uri': redirect_uri,
        'client_id': cfg['client_id'], 'client_secret': cfg['client_secret'], 'code_verifier': verifier,
    })
    if resp.status_code >= 400:
        raise ValueError(f'El proveedor rechazó el código: {resp.text[:200]}')
    tokens = resp.json()
    id_token = tokens.get('id_token')
    if not id_token:
        raise ValueError('El proveedor no devolvió id_token')
    jwks = jwt.PyJWKClient(disc['jwks_uri'], cache_keys=True)
    key = jwks.get_signing_key_from_jwt(id_token).key
    claims = jwt.decode(id_token, key, algorithms=['RS256', 'RS384', 'RS512', 'ES256', 'PS256'],
                        audience=cfg['client_id'], options={'verify_iss': False}, leeway=60)
    iss = str(claims.get('iss', '')).rstrip('/')
    if iss != str(disc.get('issuer', cfg['issuer'])).rstrip('/'):
        # Entra ID multi-tenant usa {tenantid} en el issuer del discovery
        if '{tenantid}' not in str(disc.get('issuer', '')):
            raise ValueError('Emisor del token inválido')
    if claims.get('nonce') != nonce:
        raise ValueError('nonce inválido')
    if tokens.get('access_token') and disc.get('userinfo_endpoint') and not claims.get('email'):
        try:
            info = requests.get(disc['userinfo_endpoint'], timeout=10,
                                headers={'Authorization': f"Bearer {tokens['access_token']}"}).json()
            claims = {**info, **claims}
        except Exception:
            pass
    return claims


def user_from_claims(cfg, claims):
    email = (claims.get('email') or claims.get('preferred_username') or claims.get('upn') or '').strip().lower()
    if not email:
        raise ValueError('El proveedor no envió el correo del usuario')
    domains = [d.strip().lower().lstrip('@') for d in (cfg.get('allowed_domains') or '').split(',') if d.strip()]
    if domains and email.split('@')[-1] not in domains:
        raise ValueError('El dominio del correo no está autorizado')
    groups = claims.get(cfg.get('groups_claim') or 'groups') or []
    if isinstance(groups, str):
        groups = [groups]
    role = _role_for(groups, cfg.get('group_roles'), cfg.get('default_role') or 'agent')
    return provision_user(email.split('@')[0] if cfg.get('username_from_email', True) else email,
                          email=email, first_name=claims.get('given_name') or '',
                          last_name=claims.get('family_name') or '', role=role, source='OIDC', cfg=cfg)
