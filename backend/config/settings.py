import os
from pathlib import Path
from decouple import config

# Build paths inside the project
BASE_DIR = Path(__file__).resolve().parent.parent

# SECURITY WARNING: keep the secret key used in production secret!
_SECRET_KEY_DEFAULT = 'vozipomni-insecure-secret-key-change-me'
SECRET_KEY = config('SECRET_KEY', default=_SECRET_KEY_DEFAULT)

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = config('DEBUG', default=False, cast=bool)

# Validar SECRET_KEY en producción
if not DEBUG and SECRET_KEY == _SECRET_KEY_DEFAULT:
    raise RuntimeError(
        'SECRET_KEY is set to the insecure default value. '
        'Set a strong SECRET_KEY in your .env file before running in production. '
        'Generate one with: python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"'
    )

ALLOWED_HOSTS = [host.strip() for host in config('ALLOWED_HOSTS', default='localhost,127.0.0.1').split(',') if host.strip()]
# Agregar automáticamente la IP del servidor (inyectada por deploy.sh como VOZIPOMNI_IPV4)
_server_ip = config('VOZIPOMNI_IPV4', default='')
if _server_ip and _server_ip not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(_server_ip)

# Application definition
INSTALLED_APPS = [
    # Monitoring (debe ir primero)
    'django_prometheus',
    
    # Local apps (debe ir primero para modelo de usuario personalizado)
    'apps.users',
    
    # Django apps
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    
    # Third party apps
    'rest_framework',
    'rest_framework.authtoken',
    'rest_framework_simplejwt',
    'rest_framework_simplejwt.token_blacklist',
    'corsheaders',
    'channels',
    'django_filters',
    'drf_spectacular',
    'drf_spectacular_sidecar',
    'django_celery_beat',
    'django_celery_results',
    
    # Local apps (resto de apps)
    'apps.campaigns',
    'apps.agents',
    'apps.contacts',
    'apps.telephony',
    'apps.reports',
    'apps.queues',
    'apps.recordings',
    'apps.api',
    'apps.audit',
    'apps.messaging',
    'apps.chatbot',
]

MIDDLEWARE = [
    'django_prometheus.middleware.PrometheusBeforeMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'corsheaders.middleware.CorsMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'django_prometheus.middleware.PrometheusAfterMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'
ASGI_APPLICATION = 'config.asgi.application'

# Database
# Use DATABASE_URL if provided (from docker-compose env), otherwise individual vars
_db_url = os.environ.get('DATABASE_URL', '')
if _db_url:
    import re as _re
    _m = _re.match(r'postgresql://([^:]+):([^@]+)@([^:]+):([^/]+)/(.+)', _db_url)
    if _m:
        _DB_USER, _DB_PASS, _DB_HOST, _DB_PORT, _DB_NAME = _m.groups()
    else:
        _DB_NAME = config('DB_NAME', default='vozipomni')
        _DB_USER = config('DB_USER', default='vozipomni_user')
        # Compatibilidad: acepta contraseñas existentes
        _DB_PASS = config('DB_PASSWORD', default='')
        if not _DB_PASS:
            _DB_PASS = config('POSTGRES_PASSWORD', default='')
        _DB_HOST = config('DB_HOST', default='postgres')
        _DB_PORT = config('DB_PORT', default='5432')
else:
    _DB_NAME = config('DB_NAME', default='vozipomni')
    _DB_USER = config('DB_USER', default='vozipomni_user')
    # Compatibilidad: acepta contraseñas existentes o de POSTGRES_PASSWORD
    _DB_PASS = config('DB_PASSWORD', default='')
    if not _DB_PASS:
        _DB_PASS = config('POSTGRES_PASSWORD', default='')
    _DB_HOST = config('DB_HOST', default='postgres')
    _DB_PORT = config('DB_PORT', default='5432')

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': _DB_NAME,
        'USER': _DB_USER,
        'PASSWORD': _DB_PASS,
        'HOST': _DB_HOST,
        'PORT': _DB_PORT,
        'CONN_MAX_AGE': 600,
        'OPTIONS': {
            'connect_timeout': 10,
        }
    }
}

# Password validation
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

# Internationalization
LANGUAGE_CODE = 'es-co'
TIME_ZONE = 'America/Bogota'
USE_I18N = True
USE_TZ = True

# Static files (CSS, JavaScript, Images)
STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'static'
STATICFILES_DIRS = []

# Media files
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

# Recordings
RECORDINGS_ROOT = BASE_DIR / 'recordings'

# Archivos privados (reportes generados, exportaciones): nunca bajo MEDIA_ROOT
PRIVATE_STORAGE_ROOT = Path(config('PRIVATE_STORAGE_ROOT', default=str(BASE_DIR / 'private')))

# Descargas protegidas (core/files.py): con nginx delante, Django solo autoriza y nginx
# envía el archivo desde una ubicación `internal` (X-Accel-Redirect).
USE_X_ACCEL_REDIRECT = config('USE_X_ACCEL_REDIRECT', default=not DEBUG, cast=bool)
PROTECTED_FILE_ROOTS = {
    str(MEDIA_ROOT): '/_protected/media/',
    str(PRIVATE_STORAGE_ROOT): '/_protected/private/',
    '/var/spool/asterisk/monitor': '/_protected/recordings/',
    '/app/recordings': '/_protected/legacy-recordings/',
    '/var/spool/asterisk/voicemail': '/_protected/voicemail/',
}

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Custom User Model
AUTH_USER_MODEL = 'users.User'

# Redis Configuration
REDIS_URL = config('REDIS_URL', default='redis://localhost:6379/0')


def _redis_db(url: str, db: int) -> str:
    """Misma URL de Redis con otra base: 'redis://:pw@redis:6379/0' → 'redis://:pw@redis:6379/<db>'."""
    base, _, _ = url.rpartition('/')
    return f'{base}/{db}' if base.startswith('redis') else url


# Caché compartida entre procesos (gunicorn, daphne, celery): throttles, bloqueos y locks.
# Bases de Redis: 0 = broker y channels, 1 = resultados, 2 = caché.
CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.redis.RedisCache',
        'LOCATION': config('CACHE_URL', default=_redis_db(REDIS_URL, 2)),
        'KEY_PREFIX': 'vcx',
        'TIMEOUT': 300,
        'OPTIONS': {'socket_connect_timeout': 2, 'socket_timeout': 2},
    }
}

# Asterisk Configuration
ASTERISK_HOST = config('ASTERISK_HOST', default='asterisk')
ASTERISK_AMI_PORT = config('ASTERISK_AMI_PORT', default=5038, cast=int)
ASTERISK_AMI_USER = config('ASTERISK_AMI_USER', default='admin')
ASTERISK_AMI_PASSWORD = config('ASTERISK_AMI_PASSWORD', default='')
ASTERISK_CONFIG_DIR = config('ASTERISK_CONFIG_DIR', default='/var/lib/asterisk/dynamic')
if not DEBUG and not ASTERISK_AMI_PASSWORD:
    import warnings
    warnings.warn('ASTERISK_AMI_PASSWORD no está definido: la conexión a AMI fallará.', RuntimeWarning)

# TURN (coturn con use-auth-secret): el backend emite credenciales temporales por agente.
# Sin TURN_SECRET los navegadores solo usan STUN.
TURN_SECRET = config('TURN_SECRET', default='')
TURN_HOST = config('TURN_HOST', default='')          # vacío = host con el que se abrió la web
TURN_PORT = config('TURN_PORT', default=3478, cast=int)
TURN_CREDENTIAL_TTL = config('TURN_CREDENTIAL_TTL', default=12 * 3600, cast=int)
# Ticket firmado para abrir el WebSocket SIP (/sip/ws); nginx lo valida con auth_request
SIP_WS_TICKET_TTL = config('SIP_WS_TICKET_TTL', default=24 * 3600, cast=int)

# Celery Configuration
CELERY_BROKER_URL = REDIS_URL
CELERY_RESULT_BACKEND = 'django-db'
CELERY_CACHE_BACKEND = 'django-cache'
CELERY_ACCEPT_CONTENT = ['json']
CELERY_TASK_SERIALIZER = 'json'
CELERY_RESULT_SERIALIZER = 'json'
CELERY_TIMEZONE = TIME_ZONE
CELERY_BEAT_SCHEDULER = 'django_celery_beat.schedulers:DatabaseScheduler'
CELERY_TASK_TRACK_STARTED = True
CELERY_TASK_TIME_LIMIT = 30 * 60  # 30 minutos

# Tareas periódicas predeterminadas
from celery.schedules import crontab
CELERY_BEAT_SCHEDULE = {
    # ── Callbacks ────────────────────────────────────────────────────────────
    'process-pending-callbacks': {
        'task': 'apps.telephony.tasks.process_pending_callbacks',
        'schedule': 60.0,   # cada 60 segundos
    },
    # ── Dialer ───────────────────────────────────────────────────────────────
    'process-pending-calls': {
        'task': 'campaigns.process_pending_calls',
        'schedule': 60.0,   # verifica campañas activas cada minuto
    },
    # ── Métricas Prometheus ───────────────────────────────────────────────────
    'update-prometheus-metrics': {
        'task': 'apps.agents.tasks.update_prometheus_metrics',
        'schedule': 60.0,   # cada minuto
    },
    # ── Estadísticas de agentes ───────────────────────────────────────────────
    'update-agent-statistics': {
        'task': 'apps.agents.tasks.update_agent_statistics',
        'schedule': 60.0,   # cada minuto
    },
    # ── Reset diario de métricas (medianoche) ─────────────────────────────────
    'reset-daily-agent-metrics': {
        'task': 'apps.agents.tasks.reset_daily_agent_metrics',
        'schedule': crontab(hour=0, minute=1),  # 00:01 cada día
    },
    # ── Limpieza de historial huérfano ────────────────────────────────────────
    'close-agent-status-history': {
        'task': 'apps.agents.tasks.close_agent_status_history',
        'schedule': crontab(hour='*/6', minute=0),  # cada 6 horas
    },
    # ── Detección de llamadas colgadas sin heartbeat ──────────────────────────
    'detect-orphan-calls': {
        'task': 'apps.telephony.tasks.detect_orphan_calls',
        'schedule': 300.0,  # cada 5 minutos
    },
    # ── Salud de Asterisk ─────────────────────────────────────────────────────
    'check-asterisk-health': {
        'task': 'apps.telephony.tasks.check_asterisk_health',
        'schedule': 120.0,  # cada 2 minutos
    },
    # ── Sincronización de config Asterisk ────────────────────────────────────
    'sync-telephony-config': {
        'task': 'apps.telephony.tasks.sync_all_telephony_config_to_redis',
        'schedule': crontab(minute='*/5'),  # cada 5 minutos
    },
    # ── Antifraude telefónico ────────────────────────────────────────────────
    'check-fraud-alerts': {
        'task': 'apps.telephony.tasks.check_fraud_alerts',
        'schedule': 120.0,
    },
    'reset-extension-rate-counters': {
        'task': 'apps.telephony.tasks.reset_extension_rate_counters',
        'schedule': crontab(hour=3, minute=15),
    },
    # ── Grabaciones sin vincular ─────────────────────────────────────────────
    'scan-unlinked-recordings': {
        'task': 'recordings.scan_unlinked_recordings',
        'schedule': crontab(minute='*/15'),  # cada 15 minutos
    },
    # ── Reportes programados (diario/semanal/mensual) ────────────────────────
    'run-scheduled-reports': {
        'task': 'apps.reports.tasks.run_scheduled_reports',
        'schedule': crontab(hour=1, minute=30),  # 01:30 cada día
    },
    # ── Plantillas de WhatsApp (estado de aprobación en Meta) ────────────────
    # ── Canal email (IMAP) y envíos masivos programados ──────────────────────
    'poll-email-accounts': {
        'task': 'apps.messaging.tasks.poll_email_accounts',
        'schedule': 60.0,
    },
    'dispatch-scheduled-broadcasts': {
        'task': 'apps.messaging.tasks.dispatch_scheduled_broadcasts',
        'schedule': 60.0,
    },
    'sync-whatsapp-templates': {
        'task': 'apps.messaging.tasks.sync_all_whatsapp_templates',
        'schedule': crontab(minute=0, hour='*/2'),  # cada 2 horas
    },
    # ── Retención de grabaciones ─────────────────────────────────────────────
    'cleanup-old-recordings': {
        'task': 'recordings.cleanup_old_recordings',
        'schedule': crontab(hour=2, minute=0),  # 02:00 cada día
    },
    # ── Bot de autoatención: expirar sesiones inactivas ──────────────────────
    'chatbot-expire-sessions': {
        'task': 'chatbot.expire_sessions',
        'schedule': 300.0,  # cada 5 minutos
    },
    'chatbot-sync-glpi-knowledge': {
        'task': 'chatbot.sync_glpi_knowledge',
        'schedule': crontab(hour=1, minute=30),  # 01:30 cada día
    },
}

# Channels (WebSocket)
CHANNEL_LAYERS = {
    'default': {
        'BACKEND': 'channels_redis.core.RedisChannelLayer',
        'CONFIG': {
            'hosts': [REDIS_URL],
            'capacity': 1500,
            'expiry': 10,
        },
    },
}

# REST Framework
REST_FRAMEWORK = {
    # nginx es el único proxy: DRF toma la IP real del último salto de
    # X-Forwarded-For y no la que envía el cliente (evita saltarse el throttle)
    'NUM_PROXIES': 1,
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'apps.users.api_keys.ApiKeyAuthentication',
        'core.auth_cookies.CookieJWTAuthentication',
        'rest_framework.authentication.SessionAuthentication',
    ],
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.IsAuthenticated',
    ],
    'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
    'PAGE_SIZE': 50,
    'DEFAULT_FILTER_BACKENDS': [
        'django_filters.rest_framework.DjangoFilterBackend',
        'rest_framework.filters.SearchFilter',
        'rest_framework.filters.OrderingFilter',
    ],
    'DEFAULT_SCHEMA_CLASS': 'drf_spectacular.openapi.AutoSchema',
    'DATETIME_FORMAT': '%Y-%m-%d %H:%M:%S',
    'DATE_FORMAT': '%Y-%m-%d',
    # Rate limiting — protege login y endpoints públicos contra fuerza bruta
    'DEFAULT_THROTTLE_CLASSES': [
        # Del proyecto: dejan pasar la petición si Redis (la caché) no responde
        'core.throttling.AnonRateThrottle',
        'core.throttling.UserRateThrottle',
    ],
    'DEFAULT_THROTTLE_RATES': {
        'anon': '20/minute',   # IPs sin autenticar
        'user': '200/minute',  # usuarios autenticados
        'login': '5/minute',   # solo para el endpoint de login
        'token_refresh': '30/minute',  # renovación de sesión (por IP)
        'password_reset': '5/hour',  # recuperación de contraseña
        'webchat': '60/minute',      # API pública del widget de chat web (por IP)
    }
}

# ── Email (recuperación de contraseña, reportes programados) ────────────────
EMAIL_HOST = config('EMAIL_HOST', default='')
EMAIL_PORT = config('EMAIL_PORT', default=587, cast=int)
EMAIL_USE_TLS = config('EMAIL_USE_TLS', default=True, cast=bool)
EMAIL_USE_SSL = config('EMAIL_USE_SSL', default=False, cast=bool)
EMAIL_HOST_USER = config('EMAIL_HOST_USER', default='')
EMAIL_HOST_PASSWORD = config('EMAIL_HOST_PASSWORD', default='')
DEFAULT_FROM_EMAIL = config('DEFAULT_FROM_EMAIL', default=EMAIL_HOST_USER or 'no-reply@vozipomni.local')
# Sin servidor SMTP configurado, los correos se escriben en el log (no se pierden en silencio)
EMAIL_BACKEND = (
    'django.core.mail.backends.smtp.EmailBackend' if EMAIL_HOST
    else 'django.core.mail.backends.console.EmailBackend'
)
EMAIL_TIMEOUT = 15

# URL pública del frontend (enlaces en correos). Por defecto la IP del servidor.
FRONTEND_URL = config(
    'FRONTEND_URL',
    default=f"https://{config('VOZIPOMNI_IPV4', default='localhost')}",
)

# URL pública base para webhooks de terceros (Meta/WhatsApp). Debe ser HTTPS con
# certificado válido y dominio accesible desde internet.
PUBLIC_BASE_URL = config('PUBLIC_BASE_URL', default='')

# WhatsApp Cloud API
WHATSAPP_GRAPH_API_VERSION = config('WHATSAPP_GRAPH_API_VERSION', default='v21.0')

# JWT Configuration
from datetime import timedelta
SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(hours=8),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=7),
    'ROTATE_REFRESH_TOKENS': True,
    'BLACKLIST_AFTER_ROTATION': True,
    'UPDATE_LAST_LOGIN': True,
    'AUTH_HEADER_TYPES': ('Bearer',),
    'AUTH_TOKEN_CLASSES': ('rest_framework_simplejwt.tokens.AccessToken',),
}

# CORS Configuration — comportamiento y cabeceras permitidas
# Los orígenes permitidos se definen al final del archivo (sección única autoritativa)
CORS_ALLOW_CREDENTIALS = True
CORS_ALLOW_METHODS = [
    'DELETE',
    'GET',
    'OPTIONS',
    'PATCH',
    'POST',
    'PUT',
]
CORS_ALLOW_HEADERS = [
    'accept',
    'accept-encoding',
    'authorization',
    'content-type',
    'dnt',
    'origin',
    'user-agent',
    'x-csrftoken',
    'x-requested-with',
]

# Configuración adicional para depuración
CORS_PREFLIGHT_MAX_AGE = 86400  # 24 horas

# Asterisk Configuration (dict para acceso unificado)
ASTERISK_CONFIG = {
    'HOST': ASTERISK_HOST,
    'AMI_PORT': ASTERISK_AMI_PORT,
    'AMI_USERNAME': ASTERISK_AMI_USER,
    'AMI_PASSWORD': ASTERISK_AMI_PASSWORD,
    'SIP_PORT': 5060,
    'WEBRTC_PORT': 8088,
    'RTP_START': 10000,
    'RTP_END': 10100,
}

# PJSIP Configuration Path
# Ruta donde se generará automáticamente el archivo pjsip_wizard.conf
# con las configuraciones de troncales creadas desde la interfaz web
PJSIP_CONFIG_PATH = config('PJSIP_CONFIG_PATH', default=f'{ASTERISK_CONFIG_DIR}/pjsip_wizard.conf')

# API Documentation
SPECTACULAR_SETTINGS = {
    'TITLE': 'VozipCX Contact Center API',
    'DESCRIPTION': 'API REST para el sistema de Contact Center VozipCX',
    'VERSION': '1.0.0',
    'SERVE_INCLUDE_SCHEMA': False,
    'COMPONENT_SPLIT_REQUEST': True,
    # /api/schema/ y /api/docs/ solo para administradores (anónimo → 401)
    'SERVE_PERMISSIONS': ['core.permissions.IsAdminUser'],
    # Archivos de Swagger UI desde /static/ (sin CDN: la Content-Security-Policy solo permite 'self')
    'SWAGGER_UI_DIST': 'SIDECAR',
    'SWAGGER_UI_FAVICON_HREF': 'SIDECAR',
    'REDOC_DIST': 'SIDECAR',
}

# Logging
from core.logging_config import get_logging_config
import os

LOG_LEVEL = config('LOG_LEVEL', default='INFO')
LOG_FILE = config('LOG_FILE', default='/app/logs/vozipomni.log' if not DEBUG else None)

LOGGING = get_logging_config(
    log_level=LOG_LEVEL,
    log_file=LOG_FILE
)

# Field Encryption Key (for EncryptedCharField)
# Generate with: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
FIELD_ENCRYPTION_KEY = config('FIELD_ENCRYPTION_KEY', default=None)

# Si no hay clave configurada, generar una temporal para desarrollo/migraciones
# NOTA: En producción, SIEMPRE configure FIELD_ENCRYPTION_KEY en .env
if not FIELD_ENCRYPTION_KEY and not DEBUG:
    raise RuntimeError(
        'FIELD_ENCRYPTION_KEY is required when DEBUG=False. '
        'Generate one with cryptography.fernet.Fernet.generate_key().'
    )
if not FIELD_ENCRYPTION_KEY:
    import sys
    # Solo mostrar advertencia si es el servidor principal (no migraciones/comandos)
    is_management_command = len(sys.argv) > 1 and sys.argv[1] in [
        'migrate', 'makemigrations', 'collectstatic', 'shell', 'check', 
        'showmigrations', 'dbshell', 'createsuperuser', 'flush'
    ]
    
    if not DEBUG and not is_management_command:
        import warnings
        warnings.warn(
            "FIELD_ENCRYPTION_KEY not set. Encrypted fields will not work properly. "
            "Generate one with: python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\""
        )
    
    # Generar clave temporal para que las operaciones no fallen
    from cryptography.fernet import Fernet
    FIELD_ENCRYPTION_KEY = Fernet.generate_key().decode()

# Security Settings for Production
if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    SECURE_SSL_REDIRECT = config('SECURE_SSL_REDIRECT', default=True, cast=bool)
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_BROWSER_XSS_FILTER = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    X_FRAME_OPTIONS = 'DENY'
    # HSTS lo envía nginx (una sola fuente). Django no lo duplica salvo que se pida.
    SECURE_HSTS_SECONDS = config('SECURE_HSTS_SECONDS', default=0, cast=int)
    SECURE_HSTS_INCLUDE_SUBDOMAINS = False
    SECURE_HSTS_PRELOAD = False

# Orígenes confiables para CSRF (admin de Django por HTTPS): dominio e IP del servidor
_csrf_hosts = [h for h in [config('VOZIPOMNI_DOMAIN', default=''), config('VOZIPOMNI_IPV4', default=''), config('NAT_IPV4', default='')] if h]
CSRF_TRUSTED_ORIGINS = [f'https://{h}' for h in _csrf_hosts] + [
    o.strip() for o in config('CSRF_TRUSTED_ORIGINS', default='').split(',') if o.strip()
]

# CORS Configuration — fuente única autoritativa de orígenes permitidos
CORS_ORIGIN_ALLOW_ALL = config('CORS_ALLOW_ALL', default=False, cast=bool)
# Si CORS_ALLOW_ALL=False, configurar orígenes permitidos
if not CORS_ORIGIN_ALLOW_ALL:
    _cors_origins = config('CORS_ORIGINS', default='').strip()
    if _cors_origins:
        CORS_ALLOWED_ORIGINS = [origin.strip() for origin in _cors_origins.split(',') if origin.strip()]
    elif DEBUG:
        # Desarrollo: incluir puertos típicos de Nuxt/Vite
        CORS_ALLOWED_ORIGINS = [
            'http://localhost',
            'http://localhost:3000',
            'http://localhost:8080',
            'http://127.0.0.1',
            'http://127.0.0.1:3000',
        ]
    else:
        # Producción sin CORS_ORIGINS configurado: solo la IP del servidor
        CORS_ALLOWED_ORIGINS = [
            'http://localhost',
            'http://127.0.0.1',
            f'http://{_server_ip}' if _server_ip else 'http://localhost',
            f'https://{_server_ip}' if _server_ip else 'https://localhost',
        ]

# ── CRM integrado (Laravel CRM en /crm; deploy.sh --with-crm) ──────────────
CRM_ENABLED = config('CRM_ENABLED', default=False, cast=bool)
CRM_INTERNAL_URL = config('CRM_INTERNAL_URL', default='http://crm:8080')
CRM_SSO_SECRET = config('CRM_SSO_SECRET', default='')
CRM_API_TOKEN = config('CRM_API_TOKEN', default='')
VOZIPOMNI_PUBLIC_URL = config('VOZIPOMNI_PUBLIC_URL', default='')

# Inicio de sesión: usuarios locales y, si está activo en Ajustes, LDAP / Active Directory
AUTHENTICATION_BACKENDS = [
    'django.contrib.auth.backends.ModelBackend',
    'apps.users.external_auth.LDAPBackend',
]
