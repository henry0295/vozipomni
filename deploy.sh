#!/bin/bash
################################################################################
# VozipCX Contact Center — Deploy Script
# Version: 3.0.0
#
# Uso rápido (una línea, recomendado):
#   curl -sL https://raw.githubusercontent.com/henry0295/vozipomni/main/deploy.sh | sudo bash -s -- X.X.X.X
#
# Servidor detrás de NAT (IP pública distinta a la de la NIC):
#   curl -sL https://raw.githubusercontent.com/henry0295/vozipomni/main/deploy.sh | sudo bash -s -- X.X.X.X_PRIVADA --nat X.X.X.X_PUBLICA
#   sudo bash deploy.sh 192.168.101.228 --nat 190.159.139.176
#
# Reinstalar desde cero (borra volúmenes, .env, credenciales):
#   curl -sL https://raw.githubusercontent.com/henry0295/vozipomni/main/deploy.sh | sudo bash -s -- --clean X.X.X.X
#
# Con dominio (OPCIONAL) y certificado Let's Encrypt:
#   sudo bash deploy.sh X.X.X.X --domain pbx.ejemplo.com --email admin@ejemplo.com
#   (Sin --domain se usa certificado autofirmado para la IP, ideal para on-premise.
#    El dominio queda guardado en .env; para quitarlo: --domain none)
#
# Alternativas:
#   export VOZIPOMNI_IPV4=X.X.X.X
#   curl -sL https://raw.githubusercontent.com/henry0295/vozipomni/main/deploy.sh | sudo -E bash
#
#   sudo VOZIPOMNI_IPV4=X.X.X.X bash deploy.sh
#   sudo bash deploy.sh --clean X.X.X.X
#
# Variables opcionales:
#   VOZIPOMNI_IPV4  — IP privada del servidor / IP de la NIC (REQUERIDO, o pasar como argumento $1)
#   NAT_IPV4        — IP pública real si el servidor está detrás de NAT (o pasar con --nat)
#   VOZIPOMNI_DOMAIN  — Dominio público para Let's Encrypt (opcional, o pasar con --domain)
#   LETSENCRYPT_EMAIL — Email para avisos de Let's Encrypt (opcional, o pasar con --email)
#   TZ              — Zona horaria (default: America/Bogota)
#   INSTALL_DIR     — Directorio de instalación (default: /opt/vozipomni)
#   BRANCH          — Rama Git a desplegar (default: main)
#
# Mejoras v3.0.0:
#   • Service Layer completo (CampaignService, AgentService, ContactService)
#   • Event-Driven Architecture (desacoplamiento de módulos)
#   • Circuit Breaker y Retry Logic (resiliencia)
#   • Métricas Prometheus (observabilidad)
#   • Logging Estructurado JSON
#   • Encriptación de contraseñas SIP
#   • Optimización de queries (90% reducción)
#   • Índices de base de datos
#   • Tests unitarios
#   • Docstrings completos
#
################################################################################

set -Eeuo pipefail

# ─── Manejo de errores ───────────────────────────────────────────────────────
on_error() {
    local exit_code=$?
    local line_no=${BASH_LINENO[0]}
    echo ""
    echo "╔════════════════════════════════════════════════════════════╗"
    echo "║  ERROR: deploy.sh falló en la línea $line_no (código: $exit_code)"
    echo "║  Revise los logs arriba para más detalles.               ║"
    echo "╚════════════════════════════════════════════════════════════╝"
    echo ""
    echo "Sugerencias:"
    echo "  1. Verifique que VOZIPOMNI_IPV4 esté configurado correctamente"
    echo "  2. Verifique su conexión a internet"
    echo "  3. Revise: ${COMPOSE_CMD:-docker compose} -f docker-compose.prod.yml logs"
    echo "  4. Reintente: sudo bash deploy.sh"
    echo ""

    if [ -f "$INSTALL_DIR/docker-compose.prod.yml" ]; then
        echo "Estado actual de contenedores:"
        ${COMPOSE_CMD:-docker compose} -f "$INSTALL_DIR/docker-compose.prod.yml" ps 2>/dev/null || true
        echo ""
        echo "Últimos logs del backend:"
        ${COMPOSE_CMD:-docker compose} -f "$INSTALL_DIR/docker-compose.prod.yml" logs --tail=80 backend 2>/dev/null || docker logs --tail=80 vozipomni_backend 2>/dev/null || true
        echo ""
    fi

    exit $exit_code
}
trap on_error ERR

# ─── Colors ──────────────────────────────────────────────────────────────────
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
BOLD='\033[1m'
NC='\033[0m'

# ─── Parsear argumentos (--clean, --update, --nat, --domain, --email, IP) ──
CLEAN_INSTALL=false
UPDATE_ONLY=false
NEXT_IS_NAT=false
NEXT_IS_DOMAIN=false
NEXT_IS_EMAIL=false
# Dominio opcional (Let's Encrypt). También se acepta por variable de entorno.
VOZIPOMNI_DOMAIN="${VOZIPOMNI_DOMAIN:-}"
LETSENCRYPT_EMAIL="${LETSENCRYPT_EMAIL:-}"
# Argumentos originales: permiten relanzar el deploy.sh nuevo tras el git pull del update
ORIG_ARGS=("$@")
# Si una opción que espera valor (--nat/--domain/--email) va seguida de otra
# opción o queda al final, se avisa y se descarta (antes el valor siguiente
# caía en la opción equivocada, p.ej. "--domain --email x@y.com").
warn_missing_value() {
    local flag=""
    [ "$NEXT_IS_NAT" = true ] && flag="--nat"
    [ "$NEXT_IS_DOMAIN" = true ] && flag="--domain"
    [ "$NEXT_IS_EMAIL" = true ] && flag="--email"
    if [ -n "$flag" ]; then
        echo -e "\033[1;33m[WARN]\033[0m Falta el valor después de $flag: se ignora" >&2
    fi
    NEXT_IS_NAT=false; NEXT_IS_DOMAIN=false; NEXT_IS_EMAIL=false
}
for arg in "$@"; do
    case "$arg" in
        -*) warn_missing_value ;;
    esac
    case "$arg" in
        --clean|-c)
            CLEAN_INSTALL=true
            ;;
        --update|-u)
            UPDATE_ONLY=true
            ;;
        --nat|-n)
            NEXT_IS_NAT=true
            ;;
        --domain)
            NEXT_IS_DOMAIN=true
            ;;
        --email)
            NEXT_IS_EMAIL=true
            ;;
        --with-crm)
            WITH_CRM=true
            ;;
        --without-crm)
            WITH_CRM=false
            ;;
        --help|-h)
            echo "Uso: deploy.sh [--clean|--update] <IP_PRIVADA> [--nat <IP_PUBLICA>] [--domain <DOMINIO> [--email <EMAIL>]]"
            echo ""
            echo "  IP_PRIVADA      IP del servidor / IP de la NIC (requerido)"
            echo "  --nat IP        IP pública real (cuando el servidor está detrás de NAT)"
            echo "  --domain FQDN   Dominio público (opcional): obtiene certificado Let's Encrypt."
            echo "  --with-crm      Instala el CRM integrado (Laravel CRM) en https://<servidor>/crm"
            echo "  --without-crm   Desactiva el CRM integrado (conserva sus datos)"
            echo "                  Sin dominio se usa certificado autofirmado para la IP (on-premise)."
            echo "                  Queda guardado en .env; use '--domain none' para quitarlo."
            echo "  --email EMAIL   Email para avisos de Let's Encrypt (opcional, recomendado)"
            echo "  --clean         Borrar instalación existente (volúmenes, .env, credenciales)"
            echo "  --update        Actualizar instalación existente sin borrar datos"
            echo "  --help          Mostrar esta ayuda"
            echo ""
            echo "Ejemplos:"
            echo "  sudo bash deploy.sh 190.159.139.176                       # IP pública directa"
            echo "  sudo bash deploy.sh 192.168.101.228 --nat 190.159.139.176 # Servidor NAT"
            echo "  sudo bash deploy.sh --update 192.168.101.228 --nat 190.159.139.176"
            echo "  sudo bash deploy.sh 190.159.139.176 --domain pbx.ejemplo.com --email admin@ejemplo.com"
            exit 0
            ;;
        *)
            if [ "$NEXT_IS_NAT" = true ]; then
                export NAT_IPV4="$arg"
                NEXT_IS_NAT=false
            elif [ "$NEXT_IS_DOMAIN" = true ]; then
                VOZIPOMNI_DOMAIN="$arg"
                NEXT_IS_DOMAIN=false
            elif [ "$NEXT_IS_EMAIL" = true ]; then
                LETSENCRYPT_EMAIL="$arg"
                NEXT_IS_EMAIL=false
            # Si parece una IP, usarla como VOZIPOMNI_IPV4
            elif [[ "$arg" =~ ^[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}$ ]]; then
                export VOZIPOMNI_IPV4="$arg"
            fi
            ;;
    esac
done
warn_missing_value

# ─── Variables ───────────────────────────────────────────────────────────────
INSTALL_DIR="${INSTALL_DIR:-/opt/vozipomni}"
BRANCH="${BRANCH:-main}"
TZ="${TZ:-America/Bogota}"
COMPOSE_CMD=""
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
FRESH_ENV=false
# Dominio / Let's Encrypt (solo se usan si hay dominio; sin dominio el flujo no cambia)
DOMAIN_REMOVED=false
PREVIOUS_DOMAIN=""
LETSENCRYPT_OK=false
# Webroot ACME: nginx sirve /.well-known/acme-challenge/ desde aquí, así la
# emisión y la renovación no necesitan detener nginx (no se cortan llamadas).
ACME_WEBROOT="${INSTALL_DIR:-/opt/vozipomni}/docker/nginx/acme"
LETSENCRYPT_DIR="${LETSENCRYPT_DIR:-/etc/letsencrypt}"
CERTBOT_BIN=""

# ─── Funciones ───────────────────────────────────────────────────────────────
log_info()    { echo -e "${BLUE}[INFO]${NC} $1"; }
log_success() { echo -e "${GREEN}[OK]${NC} $1"; }
log_warning() { echo -e "${YELLOW}[WARN]${NC} $1"; }
log_error()   { echo -e "${RED}[ERROR]${NC} $1"; }

# Usa docker inspect para verificar healthcheck — más confiable que compose ps
wait_container_healthy() {
    local container="$1"
    local timeout="${2:-120}"
    local elapsed=0
    log_info "Esperando healthcheck de $container (max ${timeout}s)..."
    while [ "$elapsed" -lt "$timeout" ]; do
        local status
        status=$(docker inspect --format='{{if .State.Health}}{{.State.Health.Status}}{{else}}no-healthcheck{{end}}' "$container" 2>/dev/null || echo "not-found")
        case "$status" in
            healthy)
                echo ""
                log_success "$container healthy (${elapsed}s)"
                return 0
                ;;
            *)
                # No abortar en unhealthy: el contenedor puede recuperarse
                # tras un restart (ej. PostgreSQL primera inicialización).
                # Solo fallamos al agotar el timeout.
                printf "  [%3ds/%ds] %s: %s\r" "$elapsed" "$timeout" "$container" "$status"
                ;;
        esac
        sleep 3
        elapsed=$((elapsed + 3))
    done
    echo ""
    log_error "Timeout: $container no alcanzó healthy en ${timeout}s"
    docker logs --tail=15 "$container" 2>/dev/null || true
    return 1
}

# Sincronizar contraseña PostgreSQL entre .env y volumen existente
sync_postgres_password() {
    log_info "Verificando credenciales de PostgreSQL..."
    local db_pass db_user
    db_pass=$(grep '^POSTGRES_PASSWORD=' "$INSTALL_DIR/.env" 2>/dev/null | head -1 | cut -d= -f2-)
    db_user=$(grep '^POSTGRES_USER=' "$INSTALL_DIR/.env" 2>/dev/null | head -1 | cut -d= -f2-)
    db_user="${db_user:-vozipomni_user}"

    if [ -z "$db_pass" ]; then
        log_warning "No se pudo leer POSTGRES_PASSWORD del .env — omitiendo verificación"
        return 0
    fi

    # Probar la contraseña por TCP (-h 127.0.0.1), igual que el backend. Por el
    # socket local la imagen oficial usa "trust" y acepta cualquier contraseña,
    # así que esa prueba siempre daba OK aunque no coincidiera (A-4).
    pg_password_ok() {
        $COMPOSE_CMD -f docker-compose.prod.yml exec -T \
            -e PGPASSWORD="$db_pass" \
            postgres psql -h 127.0.0.1 -U "$db_user" -d vozipomni -c "SELECT 1" &>/dev/null
    }

    if pg_password_ok; then
        log_success "Credenciales de PostgreSQL sincronizadas ✓"
        return 0
    fi

    log_warning "Contraseña del .env no coincide con PostgreSQL"
    log_info "Intentando sincronizar contraseña sin perder datos..."

    # Intentar actualizar contraseña usando conexión por socket local (no requiere password)
    if $COMPOSE_CMD -f docker-compose.prod.yml exec -T postgres \
        psql -U "$db_user" -d vozipomni -c "ALTER USER \"$db_user\" WITH PASSWORD '$db_pass';" &>/dev/null \
        && pg_password_ok; then
        log_success "Contraseña de PostgreSQL actualizada desde socket local ✓"
        return 0
    fi

    # Si falla, intentar con superusuario postgres (algunas instalaciones lo tienen)
    if $COMPOSE_CMD -f docker-compose.prod.yml exec -T postgres \
        psql -U postgres -c "ALTER USER \"$db_user\" WITH PASSWORD '$db_pass';" &>/dev/null \
        && pg_password_ok; then
        log_success "Contraseña actualizada usando superusuario postgres ✓"
        return 0
    fi

    # Último recurso: resetear volumen (PIERDE DATOS)
    log_error "No se pudo sincronizar la contraseña automáticamente"
    log_warning "═══════════════════════════════════════════════════════════"
    log_warning "  OPCIONES:"
    log_warning "  1) Manual: docker compose exec postgres psql -U $db_user -d vozipomni"
    log_warning "             Luego: ALTER USER $db_user WITH PASSWORD 'tu_password';"
    log_warning "  2) Resetear PostgreSQL (BORRA TODOS LOS DATOS)"
    log_warning "═══════════════════════════════════════════════════════════"

    if [ -t 0 ]; then
        read -r -p "¿Resetear PostgreSQL y BORRAR datos? [s/N]: " confirm
        if [[ ! "$confirm" =~ ^[sS]$ ]]; then
            log_error "Deploy cancelado. Sincronice la contraseña manualmente."
            exit 1
        fi
    else
        log_error "Modo no-interactivo: no se puede resetear PostgreSQL automáticamente"
        log_error "Ejecute manualmente: bash fix-db-password.sh"
        exit 1
    fi

    log_info "Reseteando PostgreSQL (borrando volumen)..."
    docker stop vozipomni_postgres 2>/dev/null || true
    docker rm -f vozipomni_postgres 2>/dev/null || true
    docker volume ls -q 2>/dev/null | grep -i vozipomni | grep -i postgres | while read -r v; do
        docker volume rm -f "$v" 2>/dev/null || true
    done || true

    $COMPOSE_CMD -f docker-compose.prod.yml up -d postgres 2>&1

    if ! wait_container_healthy "vozipomni_postgres" 120; then
        log_error "PostgreSQL no recuperó después del reset"
        $COMPOSE_CMD -f docker-compose.prod.yml logs --tail=30 postgres
        return 1
    fi
    log_success "PostgreSQL reseteado con credenciales del .env ✓"
}

# Alias para compatibilidad con código existente
verify_postgres_credentials() {
    sync_postgres_password "$@"
}

# ─── Limpiar instalación existente ───────────────────────────────────────────
clean_existing() {
    if [ "$CLEAN_INSTALL" != true ]; then
        return 0
    fi

    log_warning "══════════════════════════════════════════════════════"
    log_warning "  MODO LIMPIO: Se borrará toda la instalación"
    log_warning "  - Contenedores y volúmenes Docker"
    log_warning "  - Archivos .env y credenciales"
    log_warning "  - Base de datos, grabaciones, archivos media"
    log_warning "══════════════════════════════════════════════════════"
    echo ""

    # Si es interactivo, pedir confirmación
    if [ -t 0 ]; then
        read -r -p "¿Está seguro? Esto es IRREVERSIBLE [s/N]: " confirm
        if [[ ! "$confirm" =~ ^[sS]$ ]]; then
            log_info "Cancelado por el usuario"
            exit 0
        fi
    else
        log_info "Modo no-interactivo detectado, continuando limpieza..."
    fi

    # Detectar compose antes de usarlo
    local COMPOSE=""
    if docker compose version &>/dev/null; then
        COMPOSE="docker compose"
    elif command -v docker-compose &>/dev/null; then
        COMPOSE="docker-compose"
    fi

    # Parar todos los contenedores relacionados con vozipomni
    log_info "Deteniendo y eliminando contenedores..."
    docker ps -a --format '{{.Names}}' 2>/dev/null | grep -i vozipomni | while read -r ctr; do
        docker stop "$ctr" 2>/dev/null || true
        docker rm -f "$ctr" 2>/dev/null || true
    done || true

    # Parar y borrar con docker-compose si existe
    if [ -n "$COMPOSE" ] && [ -f "$INSTALL_DIR/docker-compose.prod.yml" ]; then
        log_info "Deteniendo servicios con docker-compose..."
        (cd "$INSTALL_DIR" 2>/dev/null && $COMPOSE -f docker-compose.prod.yml down -v --remove-orphans) 2>/dev/null || true
    fi

    # CRÍTICO: Borrar volúmenes MÚLTIPLES VECES para asegurar eliminación
    log_info "Eliminando volúmenes Docker del proyecto..."
    for i in {1..3}; do
        docker volume ls --format '{{.Name}}' 2>/dev/null | grep -i vozipomni | while read -r vol; do
            docker volume rm -f "$vol" 2>/dev/null || true
        done || true
        sleep 1
    done

    # Verificar que los volúmenes se eliminaron
    local remaining_vols=$(docker volume ls --format '{{.Name}}' 2>/dev/null | grep -i vozipomni | wc -l | tr -d ' ' || echo "0")
    remaining_vols=${remaining_vols:-0}
    if [ "$remaining_vols" -gt 0 ] 2>/dev/null; then
        log_warning "Algunos volúmenes no se pudieron eliminar. Intentando con prune..."
        docker volume prune -f 2>/dev/null || true
    fi

    # Borrar imágenes del proyecto
    log_info "Borrando imágenes Docker del proyecto..."
    docker images --format '{{.Repository}}:{{.Tag}}' 2>/dev/null | grep -i vozipomni | while read -r img; do
        docker rmi -f "$img" 2>/dev/null || true
    done || true

    # Borrar archivos de configuración
    if [ -d "$INSTALL_DIR" ]; then
        log_info "Limpiando archivos de configuración..."
        rm -f "$INSTALL_DIR/.env" \
              "$INSTALL_DIR/.env.backup_"* \
              "$INSTALL_DIR/backend/.env" \
              "$INSTALL_DIR/credentials.txt" 2>/dev/null || true
        rm -rf "$INSTALL_DIR/logs/"* 2>/dev/null || true
    fi

    # Salir del directorio de instalación antes de eliminarlo
    cd /tmp 2>/dev/null || cd /

    # Limpiar completamente el directorio de instalación
    log_info "Eliminando directorio de instalación..."
    rm -rf "$INSTALL_DIR" 2>/dev/null || true

    # Verificación final
    log_info "Verificando limpieza..."
    local remaining_containers=$(docker ps -a --format '{{.Names}}' 2>/dev/null | grep -i vozipomni | wc -l | tr -d ' ' || echo "0")
    local remaining_volumes=$(docker volume ls --format '{{.Name}}' 2>/dev/null | grep -i vozipomni | wc -l | tr -d ' ' || echo "0")
    remaining_containers=${remaining_containers:-0}
    remaining_volumes=${remaining_volumes:-0}
    
    if [ "$remaining_containers" -gt 0 ] 2>/dev/null || [ "$remaining_volumes" -gt 0 ] 2>/dev/null; then
        log_warning "Limpieza incompleta: $remaining_containers contenedores, $remaining_volumes volúmenes restantes"
    else
        log_success "Limpieza completa verificada: 0 contenedores, 0 volúmenes"
    fi

    log_success "Instalación anterior eliminada completamente"
    echo ""
}

banner() {
    echo ""
    echo -e "${BLUE}╔════════════════════════════════════════════════════════════╗${NC}"
    echo -e "${BLUE}║                                                            ║${NC}"
    echo -e "${BLUE}║        VozipCX Contact Center — Deploy v3.0.0              ║${NC}"
    echo -e "${BLUE}║                                                            ║${NC}"
    echo -e "${BLUE}║   Django · Nuxt 3 · Asterisk · Kamailio · RTPEngine        ║${NC}"
    echo -e "${BLUE}║                                                            ║${NC}"
    echo -e "${BLUE}║                                                            ║${NC}"
    echo -e "${BLUE}╚════════════════════════════════════════════════════════════╝${NC}"
    echo ""
}

# ─── 1. Verificar prerequisitos ─────────────────────────────────────────────
check_prerequisites() {
    log_info "Verificando prerequisitos..."

    # Root
    if [[ $EUID -ne 0 ]]; then
        log_error "Este script debe ejecutarse como root o con sudo"
        exit 1
    fi

    # IP
    if [ -z "${VOZIPOMNI_IPV4:-}" ]; then
        log_error "Variable VOZIPOMNI_IPV4 no está configurada"
        echo ""
        echo "Uso (recomendado):"
        echo "  curl -sL https://raw.githubusercontent.com/henry0295/vozipomni/main/deploy.sh | sudo bash -s -- X.X.X.X"
        echo ""
        echo "Alternativas:"
        echo "  export VOZIPOMNI_IPV4=X.X.X.X"
        echo "  curl -sL .../deploy.sh | sudo -E bash"
        echo ""
        echo "  sudo VOZIPOMNI_IPV4=X.X.X.X bash deploy.sh"
        echo ""
        exit 1
    fi

    # Validar formato IP
    if ! [[ $VOZIPOMNI_IPV4 =~ ^[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}$ ]]; then
        log_error "Formato de IP inválido: $VOZIPOMNI_IPV4"
        exit 1
    fi

    log_success "IP del servidor: $VOZIPOMNI_IPV4"
    [ -n "${NAT_IPV4:-}" ] && log_info "NAT IP: $NAT_IPV4"
    resolve_domain_config
    log_success "Zona horaria: $TZ"
}

# ─── 1.1. Dominio opcional (Let's Encrypt) ──────────────────────────────────
# Lee KEY del .env sin hacer source (no ejecuta su contenido). Vacío si no existe.
env_file_value() {
    local key="$1" file="${2:-$INSTALL_DIR/.env}"
    [ -f "$file" ] || return 0
    grep "^${key}=" "$file" 2>/dev/null | tail -1 | cut -d= -f2- || true
}

# Fija KEY=VALUE en el .env (reemplaza la línea o la agrega)
# CRM integrado: secretos (solo se generan si faltan) y perfil de Compose
configure_crm_env() {
    local env_file="$INSTALL_DIR/.env"
    [ -f "$env_file" ] || return 0
    if [ "${WITH_CRM:-}" = true ]; then
        local k
        for k in CRM_DB_PASSWORD CRM_DB_ROOT_PASSWORD CRM_SSO_SECRET CRM_API_TOKEN; do
            grep -q "^${k}=." "$env_file" || set_env_value "$k" "$(openssl rand -hex 24)"
        done
        grep -q "^CRM_APP_KEY=." "$env_file" || set_env_value CRM_APP_KEY "base64:$(openssl rand -base64 32)"
        set_env_value CRM_ENABLED true
        set_env_value COMPOSE_PROFILES crm
        chmod 600 "$env_file"
        log_success "CRM integrado activado: https://${VOZIPOMNI_DOMAIN:-${VOZIPOMNI_IPV4:-<servidor>}}/crm"
    elif [ "${WITH_CRM:-}" = false ]; then
        set_env_value CRM_ENABLED false
        sed -i '/^COMPOSE_PROFILES=crm$/d' "$env_file"
        log_info "CRM integrado desactivado (los datos se conservan en el volumen crm_db_data)"
    fi
    return 0
}

set_env_value() {
    local key="$1" value="$2" file="$INSTALL_DIR/.env"
    [ -f "$file" ] || return 0
    if grep -q "^${key}=" "$file" 2>/dev/null; then
        sed -i "s|^${key}=.*|${key}=${value}|" "$file"
    else
        printf '%s=%s\n' "$key" "$value" >> "$file"
    fi
}

# Determina el dominio a usar. Prioridad: --domain / VOZIPOMNI_DOMAIN > dominio guardado en .env.
# Nunca aborta: un dominio o email inválido se ignora con una advertencia.
resolve_domain_config() {
    local domain email
    # Dominio con el que quedó la instalación anterior: si cambia o se quita,
    # se borra su certificado para que certbot no siga intentando renovarlo.
    PREVIOUS_DOMAIN=""
    if [ "$CLEAN_INSTALL" != true ]; then
        PREVIOUS_DOMAIN=$(env_file_value VOZIPOMNI_DOMAIN)
    fi
    domain=$(printf '%s' "${VOZIPOMNI_DOMAIN:-}" | tr '[:upper:]' '[:lower:]' | tr -d '[:space:]')
    domain="${domain%.}"
    email=$(printf '%s' "${LETSENCRYPT_EMAIL:-}" | tr -d '[:space:]')

    # --domain none: quitar el dominio guardado y volver al certificado autofirmado
    if [ "$domain" = "none" ]; then
        VOZIPOMNI_DOMAIN=""
        LETSENCRYPT_EMAIL=""
        DOMAIN_REMOVED=true
        log_info "Dominio deshabilitado (--domain none): se usará certificado autofirmado para la IP"
        return 0
    fi

    if [ -n "$domain" ] && ! [[ "$domain" =~ ^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$ ]]; then
        log_warning "Dominio inválido '$domain': se ignora (se usará el dominio guardado en .env, si existe)"
        domain=""
    fi

    # Sin --domain: reutilizar el dominio guardado en .env (no aplica en --clean, que borra .env)
    if [ -z "$domain" ] && [ "$CLEAN_INSTALL" != true ]; then
        domain=$(env_file_value VOZIPOMNI_DOMAIN)
        if [ -n "$domain" ]; then
            if [[ "$domain" =~ ^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$ ]]; then
                log_info "Usando dominio guardado en .env: $domain"
            else
                log_warning "Dominio guardado en .env inválido ('$domain'): se ignora"
                domain=""
            fi
        fi
    fi
    if [ -n "$domain" ] && [ -z "$email" ] && [ "$CLEAN_INSTALL" != true ]; then
        email=$(env_file_value LETSENCRYPT_EMAIL)
    fi

    VOZIPOMNI_DOMAIN="$domain"
    LETSENCRYPT_EMAIL=""
    # Sin dominio: flujo on-premise de siempre (autofirmado para la IP)
    [ -n "$domain" ] || return 0

    if [ -n "$email" ]; then
        # Solo caracteres seguros: el valor se escribe con sed en .env y ese .env
        # se carga luego con "source" (un & | ; $ ` permitiría inyectar comandos).
        if [[ "$email" =~ ^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}$ ]]; then
            LETSENCRYPT_EMAIL="$email"
        else
            log_warning "Email inválido '$email': se ignora"
        fi
    fi
    log_success "Dominio: $VOZIPOMNI_DOMAIN (Let's Encrypt)"
    [ -z "$LETSENCRYPT_EMAIL" ] && log_warning "Sin --email: Let's Encrypt no podrá avisar de vencimientos"
    return 0
}

# Valores de ALLOWED_HOSTS / CORS_ORIGINS. Sin dominio son exactamente los de siempre.
env_allowed_hosts() {
    echo "${VOZIPOMNI_DOMAIN:+${VOZIPOMNI_DOMAIN},}$VOZIPOMNI_IPV4,localhost,127.0.0.1"
}
env_cors_origins() {
    echo "${VOZIPOMNI_DOMAIN:+https://${VOZIPOMNI_DOMAIN},http://${VOZIPOMNI_DOMAIN},}http://$VOZIPOMNI_IPV4,https://$VOZIPOMNI_IPV4"
}

# Guarda (o quita con --domain none) el dominio en .env para próximas ejecuciones
persist_domain_env() {
    local env_file="$INSTALL_DIR/.env"
    [ -f "$env_file" ] || return 0
    if [ -n "${VOZIPOMNI_DOMAIN:-}" ]; then
        set_env_value VOZIPOMNI_DOMAIN "$VOZIPOMNI_DOMAIN"
        [ -n "${LETSENCRYPT_EMAIL:-}" ] && set_env_value LETSENCRYPT_EMAIL "$LETSENCRYPT_EMAIL"
        chmod 600 "$env_file"
    elif [ "$DOMAIN_REMOVED" = true ]; then
        sed -i '/^VOZIPOMNI_DOMAIN=/d;/^LETSENCRYPT_EMAIL=/d' "$env_file"
    fi
    return 0
}

# ─── 2. Preparar sistema ────────────────────────────────────────────────────
prepare_system() {
    log_info "Preparando sistema operativo..."

    # Silenciar kernel (veth/bridge messages)
    if [ -f /proc/sys/kernel/printk ]; then
        echo "1 4 1 7" > /proc/sys/kernel/printk
    else
        dmesg -n 1 2>/dev/null || true
    fi

    # Persistir
    mkdir -p /etc/sysctl.d
    cat > /etc/sysctl.d/10-vozipomni.conf <<'SYSCTL'
# VozipCX: Silenciar kernel + optimizaciones VoIP
kernel.printk = 1 4 1 7
net.core.rmem_max = 16777216
net.core.wmem_max = 16777216
net.core.rmem_default = 262144
net.core.wmem_default = 262144
net.core.somaxconn = 65535
net.ipv4.tcp_max_syn_backlog = 65535
net.ipv4.tcp_tw_reuse = 1
net.ipv4.tcp_fin_timeout = 15
net.ipv4.tcp_keepalive_time = 300
net.ipv4.ip_forward = 1
net.ipv4.conf.all.forwarding = 1
vm.swappiness = 10
vm.overcommit_memory = 1
fs.file-max = 2097152
SYSCTL
    sysctl -p /etc/sysctl.d/10-vozipomni.conf 2>/dev/null || true

    # Límites del sistema
    cat > /etc/security/limits.d/99-vozipomni.conf <<'LIMITS'
* soft nofile 65536
* hard nofile 65536
* soft nproc  65536
* hard nproc  65536
LIMITS

    # SELinux
    if command -v getenforce &>/dev/null; then
        if [ "$(getenforce 2>/dev/null)" = "Enforcing" ]; then
            setenforce 0 2>/dev/null || true
            sed -i 's/^SELINUX=enforcing/SELINUX=permissive/' /etc/selinux/config 2>/dev/null || true
            log_info "SELinux → Permissive"
        fi
    fi

    # Docker daemon
    mkdir -p /etc/docker
    if [ ! -f /etc/docker/daemon.json ]; then
        cat > /etc/docker/daemon.json <<'DAEMON'
{
  "log-driver": "json-file",
  "log-opts": { "max-size": "10m", "max-file": "3" },
  "storage-driver": "overlay2",
  "live-restore": true,
  "default-ulimits": { "nofile": { "Name": "nofile", "Hard": 65536, "Soft": 65536 } }
}
DAEMON
    fi

    log_success "Sistema preparado"
}

# ─── 1.5. Instalar dependencias base del sistema ────────────────────────────
# Instala de una sola vez todas las herramientas que usa este script y que pueden
# faltar en imágenes mínimas (Rocky/Alma/RHEL 9 minimal, Amazon Linux 2023,
# Debian/Ubuntu cloud, openSUSE). Solo instala lo que falta (idempotente).
install_base_dependencies() {
    log_info "Verificando dependencias base del sistema..."

    local DISTRO_ID="unknown" PKG_MGR=""
    if [ -f /etc/os-release ]; then
        DISTRO_ID=$(. /etc/os-release && echo "${ID:-unknown}")
    fi

    if command -v dnf &>/dev/null; then
        PKG_MGR="dnf"
    elif command -v yum &>/dev/null; then
        PKG_MGR="yum"
    elif command -v apt-get &>/dev/null; then
        PKG_MGR="apt-get"
    elif command -v zypper &>/dev/null; then
        PKG_MGR="zypper"
    else
        log_warning "Gestor de paquetes no soportado para dependencias base (distribución: $DISTRO_ID)"
        log_warning "Asegúrese de tener instalados: git curl openssl gpg sed gawk grep procps util-linux ca-certificates"
        return 0
    fi

    # Binario requerido → paquete por gestor (formato: "binario:rpm:deb:suse")
    # Solo se instala el paquete si el binario no existe. Así no se toca curl-minimal
    # ni coreutils-single en RHEL minimal (instalar curl/coreutils completos crea conflictos).
    local required_map=(
        "git:git:git:git"
        "curl:curl:curl:curl"
        "openssl:openssl:openssl:openssl"
        "gpg:gnupg2:gnupg:gpg2"
        "sed:sed:sed:sed"
        "awk:gawk:gawk:gawk"
        "grep:grep:grep:grep"
        "sysctl:procps-ng:procps:procps"
        "dmesg:util-linux:util-linux:util-linux"
    )
    # Opcionales: si fallan no se aborta el deploy
    local optional_map=(
        "iptables:iptables:iptables:iptables"
    )
    # Amazon Linux 2023 empaqueta iptables como iptables-nft
    local DISTRO_VERSION=""
    if [ -f /etc/os-release ]; then
        DISTRO_VERSION=$(. /etc/os-release && echo "${VERSION_ID:-}")
    fi
    if [ "$DISTRO_ID" = "amzn" ] && [[ "$DISTRO_VERSION" == 2023* ]]; then
        optional_map=("iptables:iptables-nft:iptables:iptables")
    fi
    if [ "$PKG_MGR" = "apt-get" ]; then
        required_map+=("lsb_release::lsb-release:")
    fi

    local idx=1
    case "$PKG_MGR" in
        dnf|yum) idx=1 ;;
        apt-get) idx=2 ;;
        zypper)  idx=3 ;;
    esac

    local required_pkgs=() optional_pkgs=() parts=() entry bin pkg
    for entry in "${required_map[@]}"; do
        IFS=':' read -r -a parts <<< "$entry"
        bin="${parts[0]}"; pkg="${parts[$idx]:-}"
        if [ -n "$pkg" ] && ! command -v "$bin" &>/dev/null; then
            required_pkgs+=("$pkg")
        fi
    done
    for entry in "${optional_map[@]}"; do
        IFS=':' read -r -a parts <<< "$entry"
        bin="${parts[0]}"; pkg="${parts[$idx]:-}"
        if [ -n "$pkg" ] && ! command -v "$bin" &>/dev/null; then
            optional_pkgs+=("$pkg")
        fi
    done

    # Certificados raíz (necesarios para curl/git por HTTPS)
    if [ ! -s /etc/pki/tls/certs/ca-bundle.crt ] && [ ! -s /etc/ssl/certs/ca-certificates.crt ] \
        && [ ! -s /etc/ssl/ca-bundle.pem ]; then
        required_pkgs+=("ca-certificates")
    fi

    # Plugin config-manager (lo usa la instalación de Docker para agregar el repo)
    if [ "$PKG_MGR" = "dnf" ] && ! dnf config-manager --help &>/dev/null; then
        optional_pkgs+=("dnf-plugins-core")
    elif [ "$PKG_MGR" = "yum" ] && ! command -v yum-config-manager &>/dev/null; then
        optional_pkgs+=("yum-utils")
    fi

    if [ ${#required_pkgs[@]} -eq 0 ] && [ ${#optional_pkgs[@]} -eq 0 ]; then
        log_success "Dependencias base ya instaladas"
        return 0
    fi

    # Comando de instalación no interactivo según el gestor
    local install_cmd=()
    case "$PKG_MGR" in
        dnf)     install_cmd=(dnf install -y) ;;
        yum)     install_cmd=(yum install -y) ;;
        apt-get) install_cmd=(apt-get install -y) ;;
        zypper)  install_cmd=(zypper --non-interactive install) ;;
    esac
    if [ "$PKG_MGR" = "apt-get" ]; then
        export DEBIAN_FRONTEND=noninteractive
        # Si falla, no abortar: la verificación posterior muestra un mensaje claro
        apt-get update -y || log_warning "apt-get update falló, intentando instalar de todas formas"
    fi

    # ${arr[@]+...} evita "unbound variable" con arrays vacíos en bash < 4.4 (set -u)
    log_info "Instalando dependencias base: ${required_pkgs[*]+${required_pkgs[*]}} ${optional_pkgs[*]+${optional_pkgs[*]}}"
    if [ ${#required_pkgs[@]} -gt 0 ]; then
        # No abortar aquí (trap ERR): la verificación de abajo reporta qué faltó
        "${install_cmd[@]}" "${required_pkgs[@]}" || true
    fi
    for pkg in ${optional_pkgs[@]+"${optional_pkgs[@]}"}; do
        "${install_cmd[@]}" "$pkg" || log_warning "No se pudo instalar $pkg (opcional, continuando)"
    done

    # Verificar que lo requerido quedó instalado
    local missing=()
    for entry in "${required_map[@]}"; do
        IFS=':' read -r -a parts <<< "$entry"
        bin="${parts[0]}"; pkg="${parts[$idx]:-}"
        if [ -n "$pkg" ] && ! command -v "$bin" &>/dev/null; then
            missing+=("$bin")
        fi
    done
    if [ ${#missing[@]} -gt 0 ]; then
        log_error "No se pudieron instalar: ${missing[*]}. Instálelos manualmente y reintente."
        exit 1
    fi

    log_success "Dependencias base instaladas"
}

# ─── 3. Instalar Docker (soporte universal de distribuciones) ────────────────
install_docker() {
    if command -v docker &>/dev/null; then
        log_success "Docker ya instalado: $(docker --version 2>/dev/null | head -1)"
    else
        log_info "Instalando Docker..."

        # Detectar distribución
        local DISTRO_ID="unknown" DISTRO_LIKE=""
        if [ -f /etc/os-release ]; then
            . /etc/os-release
            DISTRO_ID="${ID:-unknown}"
            DISTRO_LIKE="${ID_LIKE:-}"
        fi

        case "$DISTRO_ID" in
            rocky|almalinux|centos|ol)
                log_info "Distribución detectada: $DISTRO_ID — Usando repositorio CentOS Docker"
                dnf remove -y docker docker-client docker-client-latest docker-common \
                    docker-latest docker-latest-logrotate docker-logrotate docker-engine 2>/dev/null || true
                dnf install -y yum-utils
                yum-config-manager --add-repo https://download.docker.com/linux/centos/docker-ce.repo
                dnf install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
                ;;
            rhel)
                log_info "Distribución detectada: RHEL"
                dnf remove -y docker docker-client docker-client-latest docker-common \
                    docker-latest docker-latest-logrotate docker-logrotate docker-engine 2>/dev/null || true
                dnf install -y yum-utils
                yum-config-manager --add-repo https://download.docker.com/linux/rhel/docker-ce.repo 2>/dev/null || \
                    yum-config-manager --add-repo https://download.docker.com/linux/centos/docker-ce.repo
                dnf install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
                ;;
            fedora)
                log_info "Distribución detectada: Fedora"
                dnf remove -y docker docker-client docker-client-latest docker-common \
                    docker-latest docker-latest-logrotate docker-logrotate docker-engine 2>/dev/null || true
                dnf install -y dnf-plugins-core
                dnf config-manager --add-repo https://download.docker.com/linux/fedora/docker-ce.repo
                dnf install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
                ;;
            ubuntu|linuxmint|pop)
                log_info "Distribución detectada: $DISTRO_ID — Usando repositorio Ubuntu Docker"
                apt-get remove -y docker docker-engine docker.io containerd runc 2>/dev/null || true
                apt-get update -y
                apt-get install -y ca-certificates curl gnupg lsb-release
                install -m 0755 -d /etc/apt/keyrings
                curl -fsSL https://download.docker.com/linux/ubuntu/gpg | gpg --dearmor -o /etc/apt/keyrings/docker.gpg --yes
                chmod a+r /etc/apt/keyrings/docker.gpg
                local UBUNTU_CODENAME_VAL
                if [ "$DISTRO_ID" = "ubuntu" ]; then
                    UBUNTU_CODENAME_VAL="${VERSION_CODENAME:-$(lsb_release -cs 2>/dev/null || echo focal)}"
                else
                    UBUNTU_CODENAME_VAL="${UBUNTU_CODENAME:-$(grep UBUNTU_CODENAME /etc/os-release 2>/dev/null | cut -d= -f2 || echo focal)}"
                fi
                echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu $UBUNTU_CODENAME_VAL stable" | \
                    tee /etc/apt/sources.list.d/docker.list > /dev/null
                apt-get update -y
                apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
                ;;
            debian)
                log_info "Distribución detectada: Debian"
                apt-get remove -y docker docker-engine docker.io containerd runc 2>/dev/null || true
                apt-get update -y
                apt-get install -y ca-certificates curl gnupg lsb-release
                install -m 0755 -d /etc/apt/keyrings
                curl -fsSL https://download.docker.com/linux/debian/gpg | gpg --dearmor -o /etc/apt/keyrings/docker.gpg --yes
                chmod a+r /etc/apt/keyrings/docker.gpg
                echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/debian ${VERSION_CODENAME:-bullseye} stable" | \
                    tee /etc/apt/sources.list.d/docker.list > /dev/null
                apt-get update -y
                apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
                ;;
            amzn)
                log_info "Distribución detectada: Amazon Linux"
                yum remove -y docker docker-client docker-client-latest docker-common \
                    docker-latest docker-latest-logrotate docker-logrotate docker-engine 2>/dev/null || true
                amazon-linux-extras install docker -y 2>/dev/null || yum install -y docker
                ;;
            opensuse*|sles)
                log_info "Distribución detectada: openSUSE/SLES"
                zypper remove -y docker docker-client docker-client-latest 2>/dev/null || true
                zypper install -y docker docker-compose
                ;;
            arch|manjaro)
                log_info "Distribución detectada: Arch/Manjaro"
                pacman -Sy --noconfirm docker docker-compose
                ;;
            alpine)
                log_info "Distribución detectada: Alpine"
                apk add --no-cache docker docker-compose
                ;;
            *)
                # Fallback por ID_LIKE
                if echo "$DISTRO_LIKE" | grep -qiE "rhel|centos|fedora"; then
                    log_warning "Distribución '$DISTRO_ID' no reconocida pero basada en RHEL — Usando repositorio CentOS"
                    dnf install -y yum-utils 2>/dev/null || yum install -y yum-utils
                    yum-config-manager --add-repo https://download.docker.com/linux/centos/docker-ce.repo
                    dnf install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin 2>/dev/null || \
                        yum install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
                elif echo "$DISTRO_LIKE" | grep -qiE "debian|ubuntu"; then
                    log_warning "Distribución '$DISTRO_ID' no reconocida pero basada en Debian — Usando repositorio Ubuntu"
                    apt-get update -y
                    apt-get install -y ca-certificates curl gnupg
                    install -m 0755 -d /etc/apt/keyrings
                    curl -fsSL https://download.docker.com/linux/ubuntu/gpg | gpg --dearmor -o /etc/apt/keyrings/docker.gpg --yes
                    echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu focal stable" | \
                        tee /etc/apt/sources.list.d/docker.list > /dev/null
                    apt-get update -y
                    apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
                else
                    log_error "Distribución '$DISTRO_ID' no soportada. Instale Docker manualmente:"
                    echo "  https://docs.docker.com/engine/install/"
                    exit 1
                fi
                ;;
        esac

        log_success "Docker instalado correctamente"
    fi

    # Habilitar y arrancar Docker
    systemctl enable docker --now 2>/dev/null || true
    systemctl start docker 2>/dev/null || true

    # Reiniciar Docker con daemon.json optimizado
    systemctl restart docker 2>/dev/null || true

    # Verificar que Docker funciona
    if ! docker info &>/dev/null; then
        log_error "Docker no se pudo iniciar correctamente"
        exit 1
    fi

    log_success "Docker listo: $(docker --version)"

    # Detectar compose
    if docker compose version &>/dev/null; then
        COMPOSE_CMD="docker compose"
    elif command -v docker-compose &>/dev/null; then
        COMPOSE_CMD="docker-compose"
    else
        # Instalar docker-compose standalone como fallback
        log_warning "docker compose plugin no encontrado, instalando docker-compose standalone..."
        curl -SL "https://github.com/docker/compose/releases/latest/download/docker-compose-$(uname -s)-$(uname -m)" \
            -o /usr/local/bin/docker-compose
        chmod +x /usr/local/bin/docker-compose
        COMPOSE_CMD="docker-compose"
    fi
    log_info "Usando: $COMPOSE_CMD ($($COMPOSE_CMD version 2>/dev/null || echo 'versión desconocida'))"
}

# ─── 4. Clonar repositorio ──────────────────────────────────────────────────
clone_repo() {
    # Asegurarse de estar en un directorio válido
    cd /tmp 2>/dev/null || cd /
    
    if [ -d "$INSTALL_DIR/.git" ]; then
        log_info "Actualizando repositorio existente..."
        cd "$INSTALL_DIR"
        git fetch origin
        git checkout "$BRANCH" 2>/dev/null || true
        # Descartar cambios locales para que git pull no falle
        # El entrypoint de Asterisk escribe la clave AMI y la IP en estos archivos montados:
        # se descartan (se regeneran al arrancar) para no guardarlos en un stash (M-2)
        git checkout -- docker/asterisk/configs 2>/dev/null || true
        git stash 2>/dev/null || true
        git pull origin "$BRANCH"
    else
        log_info "Clonando repositorio (rama: $BRANCH)..."
        # Asegurar que el directorio padre existe
        mkdir -p "$(dirname "$INSTALL_DIR")"
        git clone -b "$BRANCH" https://github.com/henry0295/vozipomni.git "$INSTALL_DIR"
        cd "$INSTALL_DIR"
    fi
    log_success "Repositorio listo en $INSTALL_DIR"
}

# ─── 5. Generar credenciales y .env ─────────────────────────────────────────
# Agrega al .env un secreto aleatorio si falta o está vacío (no toca valores existentes)
ensure_env_secret() {
    local name="$1" length="${2:-32}" env_file="$INSTALL_DIR/.env" value
    [ -f "$env_file" ] || return 0
    if ! grep -q "^${name}=" "$env_file" || [ -z "$(grep "^${name}=" "$env_file" | head -1 | cut -d= -f2-)" ]; then
        value=$(openssl rand -base64 64 | tr -d '=+/\n' | cut -c1-"$length")
        sed -i "/^${name}=/d" "$env_file"
        printf '\n%s=%s\n' "$name" "$value" >> "$env_file"
        chmod 600 "$env_file"
        log_success "$name generado en .env"
    fi
}

generate_env() {
    # Si es instalación limpia, SIEMPRE generar credenciales nuevas
    if [ "$CLEAN_INSTALL" = true ]; then
        log_info "Modo limpio detectado: generando credenciales nuevas..."
        # Saltar al bloque de generación nueva
    # Si ya existe .env, reutilizar credenciales existentes (volúmenes de DB/Redis persisten)
    elif [ -f "$INSTALL_DIR/.env" ]; then
        log_info "Archivo .env existente encontrado, reutilizando credenciales..."
        # Extraer credenciales del .env existente
        # (el dominio ya se resolvió en check_prerequisites: el source no debe pisarlo)
        local _domain="${VOZIPOMNI_DOMAIN:-}" _le_email="${LETSENCRYPT_EMAIL:-}"
        source "$INSTALL_DIR/.env" 2>/dev/null || true
        VOZIPOMNI_DOMAIN="$_domain"
        LETSENCRYPT_EMAIL="$_le_email"
        DB_PASSWORD="${POSTGRES_PASSWORD:-}"
        REDIS_PASSWORD="${REDIS_PASSWORD:-}"
        SECRET_KEY="${SECRET_KEY:-}"
        # El .env guarda ASTERISK_AMI_PASSWORD; antes backend/.env quedaba con la clave AMI vacía
        AMI_PASSWORD="${ASTERISK_AMI_PASSWORD:-}"
        ensure_env_secret TURN_SECRET 32

        # Si faltan credenciales críticas, regenerar
        if [ -z "$DB_PASSWORD" ] || [ -z "$SECRET_KEY" ]; then
            log_warning "Credenciales incompletas en .env existente, regenerando..."
            cp "$INSTALL_DIR/.env" "$INSTALL_DIR/.env.backup_${TIMESTAMP}"
        else
            # Solo actualizar la IP si cambió
            sed -i "s|^VOZIPOMNI_IPV4=.*|VOZIPOMNI_IPV4=$VOZIPOMNI_IPV4|" "$INSTALL_DIR/.env"
            sed -i "s|^ALLOWED_HOSTS=.*|ALLOWED_HOSTS=$(env_allowed_hosts)|" "$INSTALL_DIR/.env"
            sed -i "s|^CORS_ORIGINS=.*|CORS_ORIGINS=$(env_cors_origins)|" "$INSTALL_DIR/.env"
            persist_domain_env
            configure_crm_env

            # Actualizar backend/.env con credenciales existentes y nueva IP
            cat > "$INSTALL_DIR/backend/.env" <<EOF
SECRET_KEY=$SECRET_KEY
DEBUG=False
ALLOWED_HOSTS=$(env_allowed_hosts)
CORS_ALLOWED_ORIGINS=$(env_cors_origins)
DB_NAME=vozipomni
DB_USER=vozipomni_user
DB_PASSWORD=$DB_PASSWORD
DB_HOST=$VOZIPOMNI_IPV4
DB_PORT=5432
REDIS_HOST=$VOZIPOMNI_IPV4
REDIS_PORT=6379
REDIS_PASSWORD=$REDIS_PASSWORD
ASTERISK_HOST=$VOZIPOMNI_IPV4
ASTERISK_AMI_USER=admin
ASTERISK_AMI_PASSWORD=$AMI_PASSWORD
ASTERISK_CONFIG_DIR=/var/lib/asterisk/dynamic
ASTERISK_PUBLIC_IP=$VOZIPOMNI_IPV4
CELERY_BROKER_URL=redis://:$REDIS_PASSWORD@$VOZIPOMNI_IPV4:6379/0
CELERY_RESULT_BACKEND=redis://:$REDIS_PASSWORD@$VOZIPOMNI_IPV4:6379/1
EOF

            # Recuperar contraseña admin de credentials.txt (si existe)
            SAVED_ADMIN_PW=""
            if [ -f "$INSTALL_DIR/credentials.txt" ]; then
                SAVED_ADMIN_PW=$(grep '^Password:' "$INSTALL_DIR/credentials.txt" 2>/dev/null | head -1 | awk '{print $2}') || true
            fi
            # Nunca usar "admin" como contraseña por defecto
            ADMIN_PASSWORD="${SAVED_ADMIN_PW:-${ADMIN_PASSWORD:-$(openssl rand -base64 16 | tr -d '=+/' | cut -c1-12)}}"

            log_success "Credenciales existentes reutilizadas (IP actualizada: $VOZIPOMNI_IPV4)"
            return 0
        fi
    fi

    # === Primera instalación: generar credenciales nuevas ===
    log_info "Generando credenciales nuevas..."

    DB_PASSWORD=$(openssl rand -base64 32 | tr -d "=+/" | cut -c1-25)
    REDIS_PASSWORD=$(openssl rand -base64 32 | tr -d "=+/" | cut -c1-25)
    SECRET_KEY=$(openssl rand -base64 50 | tr -d "=+/")
    AMI_PASSWORD=$(openssl rand -base64 24 | tr -d "=+/" | cut -c1-20)
    ADMIN_PASSWORD=$(openssl rand -base64 16 | tr -d "=+/" | cut -c1-12)
    FIELD_ENCRYPTION_KEY=$(openssl rand -base64 32 | tr '+/' '-_' | tr -d '\n')
    GRAFANA_PASSWORD=$(openssl rand -base64 24 | tr -d "=+/" | cut -c1-20)
    TURN_SECRET=$(openssl rand -base64 48 | tr -d "=+/" | cut -c1-32)

    cat > "$INSTALL_DIR/.env" <<EOF
# VozipCX — Producción (Generado: $(date))
# network_mode: host → todos los hosts apuntan a VOZIPOMNI_IPV4

VOZIPOMNI_IPV4=$VOZIPOMNI_IPV4
NAT_IPV4=${NAT_IPV4:-}
TZ=$TZ

POSTGRES_DB=vozipomni
POSTGRES_USER=vozipomni_user
POSTGRES_PASSWORD=$DB_PASSWORD

REDIS_PASSWORD=$REDIS_PASSWORD

SECRET_KEY=$SECRET_KEY
DEBUG=False
ALLOWED_HOSTS=$(env_allowed_hosts)
CORS_ORIGINS=$(env_cors_origins)
GUNICORN_WORKERS=4
GUNICORN_TIMEOUT=120

CELERY_LOG_LEVEL=info
CELERY_CONCURRENCY=4

ASTERISK_AMI_USER=admin
ASTERISK_AMI_PASSWORD=$AMI_PASSWORD
FIELD_ENCRYPTION_KEY=$FIELD_ENCRYPTION_KEY
GRAFANA_PASSWORD=$GRAFANA_PASSWORD

# TURN (coturn): secreto para credenciales temporales del softphone
TURN_SECRET=$TURN_SECRET
# 1 = aceptar teléfonos SIP de la red local en Kamailio (por defecto solo WebRTC)
KAMAILIO_TRUST_LAN=0

NUXT_PUBLIC_API_BASE=/api
NUXT_PUBLIC_WS_BASE=/ws
NUXT_PUBLIC_APP_NAME=VozipCX

WS_PORT=8765
NGINX_HTTP_PORT=80
NGINX_HTTPS_PORT=443
EOF

    chmod 600 "$INSTALL_DIR/.env"
    persist_domain_env
    configure_crm_env

    # Backend .env
    cat > "$INSTALL_DIR/backend/.env" <<EOF
SECRET_KEY=$SECRET_KEY
DEBUG=False
ALLOWED_HOSTS=$(env_allowed_hosts)
CORS_ORIGINS=$(env_cors_origins)
DB_NAME=vozipomni
DB_USER=vozipomni_user
DB_PASSWORD=$DB_PASSWORD
DB_HOST=$VOZIPOMNI_IPV4
DB_PORT=5432
REDIS_HOST=$VOZIPOMNI_IPV4
REDIS_PORT=6379
REDIS_PASSWORD=$REDIS_PASSWORD
ASTERISK_HOST=$VOZIPOMNI_IPV4
ASTERISK_AMI_USER=admin
ASTERISK_AMI_PASSWORD=$AMI_PASSWORD
FIELD_ENCRYPTION_KEY=$FIELD_ENCRYPTION_KEY
ASTERISK_CONFIG_DIR=/var/lib/asterisk/dynamic
ASTERISK_PUBLIC_IP=$VOZIPOMNI_IPV4
CELERY_BROKER_URL=redis://:$REDIS_PASSWORD@$VOZIPOMNI_IPV4:6379/0
CELERY_RESULT_BACKEND=redis://:$REDIS_PASSWORD@$VOZIPOMNI_IPV4:6379/1
EOF

    # Guardar credenciales (con dominio se muestra https://dominio; sin dominio, la IP como siempre)
    local web_base="http://$VOZIPOMNI_IPV4"
    [ -n "${VOZIPOMNI_DOMAIN:-}" ] && web_base="https://$VOZIPOMNI_DOMAIN"
    cat > "$INSTALL_DIR/credentials.txt" <<EOF
════════════════════════════════════════════════════════════
         VozipCX Contact Center — Credenciales
════════════════════════════════════════════════════════════
Fecha: $(date)
Servidor: $VOZIPOMNI_IPV4

WEB:          $web_base
Admin Django: $web_base/admin
API REST:     $web_base/api

Usuario: admin
Password: $ADMIN_PASSWORD

PostgreSQL: vozipomni_user / $DB_PASSWORD (puerto 5432)
Redis:      $REDIS_PASSWORD (puerto 6379)
AMI:        admin / $AMI_PASSWORD (puerto 5038)
════════════════════════════════════════════════════════════
EOF
    chmod 600 "$INSTALL_DIR/credentials.txt"

    FRESH_ENV=true
    log_success "Credenciales generadas y .env creado"
}

# ─── 6. Configurar firewall + Seguridad ─────────────────────────────────────
configure_firewall() {
    log_info "Configurando firewall y restricciones de seguridad..."

    # Puertos públicos (accesibles desde internet)
    # 8080 (WebSocket de Kamailio) ya no se publica: solo escucha en 127.0.0.1 detrás de nginx.
    # 5060: Kamailio rechaza y banea orígenes no autorizados. 3478: TURN (coturn).
    local PUBLIC_PORTS="22/tcp 80/tcp 443/tcp 5060/tcp 5060/udp 3478/tcp 3478/udp 5161/udp 5162/udp"  # 5161/5162: troncales SIP de Asterisk
    # Relay TURN
    local TURN_RELAY_PORTS="49152:49200/udp"
    
    # Puertos RTP (solo para VoIP providers - se puede restringir por IP más adelante)
    local RTP_PORTS="10000:23300/udp"  # Asterisk 10000-20000 + RTPEngine 23000-23300

    if command -v ufw &>/dev/null; then
        # Configurar UFW
        for port in $PUBLIC_PORTS; do
            ufw allow "$port" 2>/dev/null || true
        done
        ufw allow $RTP_PORTS 2>/dev/null || true
        ufw allow $TURN_RELAY_PORTS 2>/dev/null || true
        ufw delete allow 8080/tcp 2>/dev/null || true
        ufw delete allow 5061/tcp 2>/dev/null || true
        
        # Denegar acceso externo a servicios internos
        ufw deny 5432/tcp comment 'PostgreSQL - solo localhost' 2>/dev/null || true
        ufw deny 6379/tcp comment 'Redis - solo localhost' 2>/dev/null || true
        ufw deny 5038/tcp comment 'AMI - solo localhost' 2>/dev/null || true
        
        ufw --force enable 2>/dev/null || true
        log_success "Firewall UFW configurado con restricciones de seguridad"
        
    elif command -v firewall-cmd &>/dev/null && firewall-cmd --state >/dev/null 2>&1; then
        # Configurar firewalld (solo si el daemon está corriendo; si está instalado
        # pero detenido, firewall-cmd falla en silencio y no se abriría ningún puerto)
        for port in $PUBLIC_PORTS; do
            firewall-cmd --permanent --add-port="$port" 2>/dev/null || true
        done
        # firewalld usa "inicio-fin" para rangos (no "inicio:fin")
        firewall-cmd --permanent --add-port="${RTP_PORTS/:/-}" 2>/dev/null || true
        firewall-cmd --permanent --add-port="${TURN_RELAY_PORTS/:/-}" 2>/dev/null || true
        firewall-cmd --permanent --remove-port=8080/tcp 2>/dev/null || true
        firewall-cmd --permanent --remove-port=5061/tcp 2>/dev/null || true
        firewall-cmd --reload 2>/dev/null || true
        log_success "Firewall firewalld configurado"
        
    elif command -v iptables &>/dev/null; then
        # Configurar iptables directamente
        log_info "Configurando iptables..."
        
        # Agrega la regla a INPUT solo si no existe (idempotente: sin duplicados al re-ejecutar)
        ipt_ensure() {
            iptables -C INPUT "$@" 2>/dev/null || iptables -A INPUT "$@" 2>/dev/null || true
        }

        # Permitir tráfico loopback (siempre la PRIMERA regla de INPUT)
        iptables -C INPUT -i lo -j ACCEPT 2>/dev/null || iptables -I INPUT 1 -i lo -j ACCEPT 2>/dev/null || true
        
        # Permitir conexiones establecidas
        ipt_ensure -m state --state ESTABLISHED,RELATED -j ACCEPT
        
        # Permitir puertos públicos
        ipt_ensure -p tcp --dport 22 -j ACCEPT
        ipt_ensure -p tcp --dport 80 -j ACCEPT
        ipt_ensure -p tcp --dport 443 -j ACCEPT
        ipt_ensure -p tcp --dport 5060 -j ACCEPT
        ipt_ensure -p udp --dport 5060 -j ACCEPT
        ipt_ensure -p tcp --dport 3478 -j ACCEPT
        ipt_ensure -p udp --dport 3478 -j ACCEPT
        ipt_ensure -p udp --dport 5161 -j ACCEPT
        ipt_ensure -p udp --dport 5162 -j ACCEPT
        ipt_ensure -p udp --dport 49152:49200 -j ACCEPT
        
        # RTP
        ipt_ensure -p udp --dport 10000:23300 -j ACCEPT
        
        # BLOQUEAR puertos internos desde externa
        ipt_ensure -p tcp --dport 5432 ! -s 127.0.0.1 -j DROP
        ipt_ensure -p tcp --dport 6379 ! -s 127.0.0.1 -j DROP
        ipt_ensure -p tcp --dport 5038 ! -s 127.0.0.1 -j DROP

        # Tráfico desde las redes Docker (backend -> AMI/Redis en la IP del host)
        ipt_ensure -i docker0 -j ACCEPT
        ipt_ensure -i br-+ -j ACCEPT
        # ICMP (ping, PMTU)
        ipt_ensure -p icmp -j ACCEPT
        # Todo lo demás se descarta (M-7): sin esto quedaban expuestos 8088/8089,
        # 8765, 22222 y otros puertos internos. SSH (22) ya está aceptado arriba.
        if [ "${VOZIPOMNI_FIREWALL_DEFAULT_DROP:-true}" = true ]; then
            ipt_ensure -j DROP
        fi
        
        # Persistir reglas (best effort: un fallo solo advierte, nunca aborta el deploy)
        if command -v apt-get &>/dev/null; then
            # Debian/Ubuntu: iptables-persistent restaura /etc/iptables/rules.v4 al arrancar
            if ! command -v netfilter-persistent &>/dev/null; then
                echo "iptables-persistent iptables-persistent/autosave_v4 boolean true" | debconf-set-selections 2>/dev/null || true
                echo "iptables-persistent iptables-persistent/autosave_v6 boolean true" | debconf-set-selections 2>/dev/null || true
                DEBIAN_FRONTEND=noninteractive apt-get install -y iptables-persistent 2>/dev/null \
                    || log_warning "No se pudo instalar iptables-persistent (las reglas no persistirán tras reiniciar)"
            fi
            mkdir -p /etc/iptables 2>/dev/null || true
            if iptables-save > /etc/iptables/rules.v4 2>/dev/null; then
                log_success "Reglas iptables guardadas en /etc/iptables/rules.v4"
            else
                log_warning "No se pudieron guardar las reglas iptables en /etc/iptables/rules.v4"
            fi
        elif command -v dnf &>/dev/null || command -v yum &>/dev/null; then
            # RHEL-like (Rocky/Alma/RHEL/Amazon Linux): iptables-services restaura /etc/sysconfig/iptables
            # firewalld instalado pero detenido (p.ej. arrastrado por otro paquete) arrancaría
            # al reiniciar con solo SSH abierto y bloquearía la plataforma: deshabilitarlo.
            if systemctl is-enabled --quiet firewalld 2>/dev/null; then
                systemctl disable firewalld 2>/dev/null \
                    && log_info "firewalld (inactivo) deshabilitado: se usa iptables-services" \
                    || log_warning "No se pudo deshabilitar firewalld; al reiniciar podría bloquear puertos"
            fi
            if [ ! -f /usr/lib/systemd/system/iptables.service ] && [ ! -f /etc/systemd/system/iptables.service ]; then
                if command -v dnf &>/dev/null; then
                    dnf install -y iptables-services 2>/dev/null \
                        || log_warning "No se pudo instalar iptables-services (las reglas no persistirán tras reiniciar)"
                else
                    yum install -y iptables-services 2>/dev/null \
                        || log_warning "No se pudo instalar iptables-services (las reglas no persistirán tras reiniciar)"
                fi
            fi
            mkdir -p /etc/sysconfig 2>/dev/null || true
            if iptables-save > /etc/sysconfig/iptables 2>/dev/null; then
                log_success "Reglas iptables guardadas en /etc/sysconfig/iptables"
                systemctl enable iptables 2>/dev/null \
                    || log_warning "No se pudo habilitar el servicio iptables (las reglas no persistirán tras reiniciar)"
            else
                log_warning "No se pudieron guardar las reglas iptables en /etc/sysconfig/iptables"
            fi
        elif command -v netfilter-persistent &>/dev/null; then
            netfilter-persistent save 2>/dev/null || log_warning "No se pudieron persistir las reglas iptables"
        else
            log_warning "No se encontró un mecanismo para persistir iptables (las reglas no persistirán tras reiniciar)"
        fi
        
        log_success "iptables configurado con restricciones de seguridad"
    else
        log_warning "No se detectó firewall. CRÍTICO: Configure puertos manualmente"
    fi
}

# ─── 6.1. Configurar fail2ban para proteger AMI ────────────────────────────
configure_fail2ban() {
    log_info "Configurando fail2ban para protección AMI..."
    
    # Verificar si fail2ban está instalado
    if ! command -v fail2ban-client &>/dev/null; then
        log_info "Instalando fail2ban..."
        if [ -f /etc/debian_version ]; then
            DEBIAN_FRONTEND=noninteractive apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y fail2ban 2>/dev/null || true
        elif [ -f /etc/redhat-release ]; then
            # En RHEL-like fail2ban suele estar en EPEL
            if command -v dnf &>/dev/null; then
                # Rocky/Alma traen epel-release en extras; RHEL necesita el RPM de Fedora
                dnf install -y epel-release 2>/dev/null || \
                    dnf install -y "https://dl.fedoraproject.org/pub/epel/epel-release-latest-$(. /etc/os-release && echo "${VERSION_ID%%.*}").noarch.rpm" 2>/dev/null || true
                dnf makecache -q 2>/dev/null || true
                # Solo fail2ban-server: el metapaquete "fail2ban" arrastra firewalld
                # (lo habilita al arrancar y choca con las reglas iptables ya guardadas)
                dnf install -y fail2ban-server 2>/dev/null || true
            elif command -v yum &>/dev/null; then
                yum install -y epel-release 2>/dev/null || true
                yum makecache -q 2>/dev/null || true
                yum install -y fail2ban-server 2>/dev/null || true
            fi
        else
            log_warning "No se pudo instalar fail2ban automáticamente"
            return 0
        fi
    fi

    # Si no quedó instalado, continuar deploy sin fail2ban (no bloquear instalación)
    if ! command -v fail2ban-client &>/dev/null; then
        log_warning "fail2ban no disponible en repositorios del sistema. Continuando sin fail2ban (recomendado: habilitar EPEL e instalar manualmente)."
        return 0
    fi

    # Asegurar estructura de configuración
    mkdir -p /etc/fail2ban/filter.d /etc/fail2ban/jail.d
    
    # Crear filtro para AMI
    cat > /etc/fail2ban/filter.d/asterisk-ami.conf <<'FAIL2BAN_FILTER'
[Definition]
failregex = .*Failed attempt from <HOST>.*
            .*Invalid username or password for .* from <HOST>.*
            .*Authentication failed from <HOST>.*
ignoreregex =
FAIL2BAN_FILTER
    
    # Asterisk escribe sus logs en ./logs/asterisk (bind mount): el archivo debe
    # existir antes de arrancar fail2ban o la cárcel no carga (M-6)
    mkdir -p "$INSTALL_DIR/logs/asterisk" && touch "$INSTALL_DIR/logs/asterisk/messages"
    chown -R 1000:1000 "$INSTALL_DIR/logs/asterisk" 2>/dev/null || true

    # Configurar jail para AMI
    cat > /etc/fail2ban/jail.d/asterisk-ami.conf <<'FAIL2BAN_JAIL'
[asterisk-ami]
enabled = true
port = 5038
filter = asterisk-ami
logpath = /opt/vozipomni/logs/asterisk/messages
maxretry = 3
findtime = 600
bantime = 3600
action = iptables-allports[name=AMI, protocol=all]
FAIL2BAN_JAIL
    
    # Reiniciar fail2ban
    systemctl enable fail2ban 2>/dev/null || true
    systemctl restart fail2ban 2>/dev/null || true
    
    if systemctl is-active --quiet fail2ban; then
        log_success "fail2ban configurado y activo para protección AMI"
    else
        log_warning "fail2ban instalado pero no se pudo iniciar"
    fi
}

# ─── 6.4. Let's Encrypt (solo si hay dominio) ──────────────────────────────
# Todas estas funciones devuelven 0/1 y nunca abortan: ante cualquier fallo el
# deploy continúa con el certificado autofirmado de siempre.

# 0 si el certificado es autofirmado (emisor == sujeto)
cert_is_self_signed() {
    local cert="$1" subject issuer
    subject=$(openssl x509 -noout -subject -nameopt RFC2253 -in "$cert" 2>/dev/null) || return 0
    issuer=$(openssl x509 -noout -issuer -nameopt RFC2253 -in "$cert" 2>/dev/null) || return 0
    [ "${subject#*=}" = "${issuer#*=}" ]
}

# 0 si el certificado es válido >1 día, NO es autofirmado y cubre el dominio
cert_valid_for_domain() {
    local cert="$1" domain="$2" text
    [ -s "$cert" ] || return 1
    openssl x509 -checkend 86400 -noout -in "$cert" >/dev/null 2>&1 || return 1
    cert_is_self_signed "$cert" && return 1
    text=$(openssl x509 -noout -text -in "$cert" 2>/dev/null) || return 1
    printf '%s\n' "$text" | grep -Eq "DNS:${domain//./\\.}(,|[[:space:]]|$)"
}

# Instala certbot si falta y deja su ruta en CERTBOT_BIN
install_certbot() {
    if command -v certbot &>/dev/null; then
        CERTBOT_BIN="$(command -v certbot)"
        return 0
    fi
    if [ -x /opt/certbot/bin/certbot ]; then
        CERTBOT_BIN=/opt/certbot/bin/certbot
        return 0
    fi

    log_info "Instalando certbot..."
    local distro_id="" major=""
    if [ -f /etc/os-release ]; then
        distro_id=$(. /etc/os-release && echo "${ID:-}") || distro_id=""
        major=$(. /etc/os-release && echo "${VERSION_ID%%.*}") || major=""
    fi

    if command -v apt-get &>/dev/null; then
        DEBIAN_FRONTEND=noninteractive apt-get install -y certbot 2>/dev/null \
            || { DEBIAN_FRONTEND=noninteractive apt-get update -y 2>/dev/null \
                 && DEBIAN_FRONTEND=noninteractive apt-get install -y certbot 2>/dev/null; } || true
    elif command -v dnf &>/dev/null; then
        if [ "$distro_id" != "amzn" ] && ! rpm -q epel-release &>/dev/null; then
            # Rocky/Alma traen epel-release en extras; RHEL necesita el RPM de Fedora
            dnf install -y epel-release 2>/dev/null \
                || dnf install -y "https://dl.fedoraproject.org/pub/epel/epel-release-latest-${major}.noarch.rpm" 2>/dev/null || true
        fi
        dnf install -y certbot 2>/dev/null || true
    elif command -v yum &>/dev/null; then
        if ! rpm -q epel-release &>/dev/null; then
            yum install -y epel-release 2>/dev/null || true
        fi
        yum install -y certbot 2>/dev/null || true
    fi

    if command -v certbot &>/dev/null; then
        CERTBOT_BIN="$(command -v certbot)"
        return 0
    fi

    # Respaldo (p.ej. Amazon Linux 2023 sin paquete certbot): entorno virtual de Python
    if command -v python3 &>/dev/null; then
        log_info "certbot no está en los repositorios; instalando con pip en /opt/certbot..."
        if python3 -m venv /opt/certbot 2>/dev/null \
            && /opt/certbot/bin/pip install -q --upgrade pip 2>/dev/null \
            && /opt/certbot/bin/pip install -q certbot 2>/dev/null \
            && [ -x /opt/certbot/bin/certbot ]; then
            CERTBOT_BIN=/opt/certbot/bin/certbot
            return 0
        fi
    fi

    log_warning "No se pudo instalar certbot"
    return 1
}

# 0 si el dominio resuelve (registro A) a una IP de este servidor
domain_points_here() {
    local domain="$1" resolved="" public_ip="" ip candidate
    if command -v getent &>/dev/null; then
        resolved=$(getent ahostsv4 "$domain" 2>/dev/null | awk '{print $1}' | sort -u) || resolved=""
    fi
    if [ -z "$resolved" ] && command -v dig &>/dev/null; then
        resolved=$(dig +short A "$domain" 2>/dev/null | grep -E '^[0-9]+(\.[0-9]+){3}$' | sort -u) || resolved=""
    fi
    if [ -z "$resolved" ] && command -v host &>/dev/null; then
        resolved=$(host -t A "$domain" 2>/dev/null | awk '/has address/ {print $NF}' | sort -u) || resolved=""
    fi
    if [ -z "$resolved" ]; then
        log_warning "El dominio $domain no resuelve en DNS (falta el registro A)"
        return 1
    fi

    # IPs aceptadas: --nat, la IP del servidor y la IP pública detectada
    public_ip=$(curl -s --max-time 5 https://checkip.amazonaws.com 2>/dev/null | tr -d '[:space:]') || public_ip=""
    for ip in $resolved; do
        for candidate in "${NAT_IPV4:-}" "${VOZIPOMNI_IPV4:-}" "$public_ip"; do
            if [ -n "$candidate" ] && [ "$ip" = "$candidate" ]; then
                log_success "DNS correcto: $domain → $ip"
                return 0
            fi
        done
    done
    log_warning "El dominio $domain apunta a: $(echo $resolved | tr ' ' ',') — no coincide con este servidor"
    log_warning "  IPs esperadas: ${NAT_IPV4:-}${NAT_IPV4:+,}${VOZIPOMNI_IPV4:-}${public_ip:+,}${public_ip}"
    return 1
}

# 0 si el contenedor nginx está corriendo
nginx_container_running() {
    command -v docker &>/dev/null || return 1
    local names
    names=$(docker ps --format '{{.Names}}' 2>/dev/null) || return 1
    printf '%s\n' "$names" | grep -qx vozipomni_nginx
}

# Copia el certificado de Let's Encrypt a los nombres que espera nginx
copy_letsencrypt_cert() {
    local domain="$1" ssl_dir="$2" live="$LETSENCRYPT_DIR/live/$1"
    [ -s "$live/fullchain.pem" ] && [ -s "$live/privkey.pem" ] || return 1
    cp -L "$live/fullchain.pem" "$ssl_dir/vozipomni.crt.tmp" 2>/dev/null || return 1
    cp -L "$live/privkey.pem" "$ssl_dir/vozipomni.key.tmp" 2>/dev/null || { rm -f "$ssl_dir/vozipomni.crt.tmp"; return 1; }
    chmod 644 "$ssl_dir/vozipomni.crt.tmp" && chmod 600 "$ssl_dir/vozipomni.key.tmp" || return 1
    mv -f "$ssl_dir/vozipomni.key.tmp" "$ssl_dir/vozipomni.key" && mv -f "$ssl_dir/vozipomni.crt.tmp" "$ssl_dir/vozipomni.crt" || return 1
    return 0
}

# Cambia la renovación del certificado a webroot (nginx sigue sirviendo).
# Si el certificado se emitió en modo standalone (primera instalación, nginx aún
# no corría), certbot guardaría "standalone" y en cada renovación habría que
# detener nginx, cortando las llamadas WebRTC activas.
use_webroot_for_renewal() {
    local domain="$1" conf="$LETSENCRYPT_DIR/renewal/$1.conf"
    [ -f "$conf" ] || return 0
    if grep -q '^authenticator = webroot' "$conf" && grep -q '^\[\[webroot_map\]\]' "$conf"; then
        return 0
    fi
    cp -p "$conf" "$conf.bak-vozipomni" 2>/dev/null || true
    # Quitar parámetros de webroot/standalone previos y fijar el autenticador
    sed -i -e '/^webroot_path = /d' -e '/^\[\[webroot_map\]\]/,$d' "$conf" 2>/dev/null || return 1
    if grep -q '^authenticator = ' "$conf"; then
        sed -i "s|^authenticator = .*|authenticator = webroot\nwebroot_path = ${ACME_WEBROOT},|" "$conf" || return 1
    else
        sed -i "s|^\[renewalparams\]|[renewalparams]\nauthenticator = webroot\nwebroot_path = ${ACME_WEBROOT},|" "$conf" || return 1
    fi
    # [[webroot_map]] es subsección de [renewalparams], que es la última sección del archivo
    printf '[[webroot_map]]\n%s = %s\n' "$domain" "$ACME_WEBROOT" >> "$conf" || return 1
    log_success "Renovación de $domain configurada por webroot (sin detener nginx)"
    return 0
}

# Borra el certificado de un dominio que ya no se usa (cambio o --domain none),
# para que la renovación automática no siga fallando con un dominio viejo.
remove_old_domain_cert() {
    local old="${PREVIOUS_DOMAIN:-}"
    [ -n "$old" ] && [ "$old" != "${VOZIPOMNI_DOMAIN:-}" ] || return 0
    [[ "$old" =~ ^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$ ]] || return 0
    [ -e "$LETSENCRYPT_DIR/renewal/$old.conf" ] || return 0
    local bin="${CERTBOT_BIN:-$(command -v certbot 2>/dev/null || true)}"
    if [ -n "$bin" ] && "$bin" delete --non-interactive --cert-name "$old" >/dev/null 2>&1; then
        log_info "Certificado del dominio anterior ($old) eliminado"
    else
        log_warning "No se pudo eliminar el certificado de $old. Hágalo con: certbot delete --cert-name $old"
    fi
    return 0
}

# Ganchos de renovación + temporizador (idempotente). Los ganchos leen el dominio
# del .env en cada renovación: si se quita el dominio, dejan de actuar.
install_renewal_hooks() {
    local hooks="$LETSENCRYPT_DIR/renewal-hooks" env_file="$INSTALL_DIR/.env"
    local ssl_dir="$INSTALL_DIR/docker/nginx/ssl"
    mkdir -p "$hooks/deploy" 2>/dev/null || { log_warning "No se pudieron crear los ganchos de renovación"; return 1; }

    # Versiones anteriores detenían nginx en cada renovación (pre/post): se eliminan
    rm -f "$hooks/pre/vozipomni.sh" "$hooks/post/vozipomni.sh" 2>/dev/null || true

    # deploy: copia el certificado renovado y recarga nginx (reload no corta conexiones)
    {
        echo '#!/bin/sh'
        echo '# Generado por deploy.sh de VozipCX'
        echo "ENV_FILE='$env_file'"
        echo "SSL_DIR='$ssl_dir'"
        cat <<'HOOK'
DOMAIN=$(grep '^VOZIPOMNI_DOMAIN=' "$ENV_FILE" 2>/dev/null | tail -1 | cut -d= -f2-)
[ -n "$DOMAIN" ] || exit 0
[ "$(basename "${RENEWED_LINEAGE:-}")" = "$DOMAIN" ] || exit 0
cp -L "$RENEWED_LINEAGE/fullchain.pem" "$SSL_DIR/vozipomni.crt" || exit 1
cp -L "$RENEWED_LINEAGE/privkey.pem" "$SSL_DIR/vozipomni.key" || exit 1
chmod 644 "$SSL_DIR/vozipomni.crt"
chmod 600 "$SSL_DIR/vozipomni.key"
docker exec vozipomni_nginx nginx -s reload >/dev/null 2>&1 || true
exit 0
HOOK
    } > "$hooks/deploy/vozipomni.sh" 2>/dev/null || return 1
    chmod 755 "$hooks/deploy/vozipomni.sh" 2>/dev/null || true

    use_webroot_for_renewal "${VOZIPOMNI_DOMAIN:-}" || log_warning "No se pudo pasar la renovación a webroot; revise $LETSENCRYPT_DIR/renewal/${VOZIPOMNI_DOMAIN:-}.conf"

    # Temporizador de renovación: el del paquete, o cron como respaldo
    local timer=""
    for timer in certbot-renew.timer certbot.timer; do
        if systemctl cat "$timer" >/dev/null 2>&1; then
            if systemctl enable --now "$timer" >/dev/null 2>&1; then
                log_success "Renovación automática activa ($timer)"
                return 0
            fi
        fi
    done
    if [ -d /etc/cron.d ]; then
        printf '%s\n' "# Generado por deploy.sh de VozipCX: renovación de Let's Encrypt" \
            "17 3,15 * * * root ${CERTBOT_BIN:-certbot} renew -q" > /etc/cron.d/vozipomni-certbot 2>/dev/null \
            && chmod 644 /etc/cron.d/vozipomni-certbot 2>/dev/null \
            && { log_success "Renovación automática activa (cron: /etc/cron.d/vozipomni-certbot)"; return 0; }
    fi
    log_warning "No se pudo programar la renovación automática. Programe: ${CERTBOT_BIN:-certbot} renew -q"
    return 1
}

# Obtiene (o reutiliza) el certificado Let's Encrypt del dominio y lo deja en ssl_dir.
# 0 = certificado válido instalado; 1 = usar autofirmado (ya se advirtió el motivo).
setup_letsencrypt_cert() {
    local ssl_dir="$1" domain="${VOZIPOMNI_DOMAIN:-}" live
    [ -n "$domain" ] || return 1
    live="$LETSENCRYPT_DIR/live/$domain"
    log_info "Configurando certificado Let's Encrypt para $domain..."

    # 1) Ya hay un certificado vigente en /etc/letsencrypt: solo copiarlo
    if cert_valid_for_domain "$live/fullchain.pem" "$domain"; then
        if copy_letsencrypt_cert "$domain" "$ssl_dir"; then
            log_success "Certificado Let's Encrypt vigente reutilizado ($live)"
            install_certbot >/dev/null 2>&1 || true
            install_renewal_hooks || true
            return 0
        fi
    fi
    # 2) El certificado de nginx ya es válido para el dominio (p.ej. copiado a mano)
    if cert_valid_for_domain "$ssl_dir/vozipomni.crt" "$domain" && [ -s "$ssl_dir/vozipomni.key" ]; then
        log_success "Certificado válido para $domain encontrado, reutilizando..."
        if install_certbot; then install_renewal_hooks || true; fi
        return 0
    fi

    # 3) Solicitar uno nuevo
    if ! install_certbot; then
        log_warning "Sin certbot no se puede obtener el certificado de $domain"
        return 1
    fi
    if ! domain_points_here "$domain"; then
        log_warning "Corrija el registro DNS A de $domain y vuelva a ejecutar deploy.sh"
        return 1
    fi

    local args=(certonly --non-interactive --agree-tos --preferred-challenges http
                --cert-name "$domain" -d "$domain" --keep-until-expiring)
    if [ -n "${LETSENCRYPT_EMAIL:-}" ]; then
        args+=(--email "$LETSENCRYPT_EMAIL")
    else
        log_warning "Registrando en Let's Encrypt sin email (no recibirá avisos de vencimiento)"
        args+=(--register-unsafely-without-email)
    fi

    mkdir -p "$ACME_WEBROOT/.well-known/acme-challenge" 2>/dev/null || true
    chmod 755 "$ACME_WEBROOT" "$ACME_WEBROOT/.well-known" "$ACME_WEBROOT/.well-known/acme-challenge" 2>/dev/null || true

    local rc=0
    if nginx_container_running; then
        # nginx ya sirve el puerto 80: webroot, sin detenerlo (no se cortan llamadas)
        log_info "Solicitando certificado por webroot (nginx sigue en servicio)..."
        "$CERTBOT_BIN" "${args[@]}" --webroot -w "$ACME_WEBROOT" || rc=$?
        if [ "$rc" -ne 0 ]; then
            # El contenedor puede ser de una versión anterior sin la ruta ACME:
            # solo durante el deploy se acepta detener nginx unos segundos.
            log_warning "Webroot falló (nginx de una versión anterior sin la ruta ACME?). Reintentando en modo standalone..."
            rc=0
            local nginx_stopped=false
            if docker stop vozipomni_nginx >/dev/null 2>&1; then
                nginx_stopped=true
            else
                log_warning "No se pudo detener vozipomni_nginx; certbot podría no acceder al puerto 80"
            fi
            "$CERTBOT_BIN" "${args[@]}" --standalone || rc=$?
            if [ "$nginx_stopped" = true ]; then
                docker start vozipomni_nginx >/dev/null 2>&1 || log_warning "No se pudo volver a arrancar vozipomni_nginx"
            fi
        fi
    else
        # Primera instalación: nginx aún no corre, el puerto 80 está libre
        "$CERTBOT_BIN" "${args[@]}" --standalone || rc=$?
    fi

    if [ "$rc" -ne 0 ]; then
        log_warning "certbot falló (código $rc). Verifique que el puerto 80 sea accesible desde Internet"
        return 1
    fi
    if ! copy_letsencrypt_cert "$domain" "$ssl_dir"; then
        log_warning "No se encontró el certificado emitido en $live"
        return 1
    fi
    log_success "✓ Certificado Let's Encrypt obtenido para $domain"
    install_renewal_hooks || true
    return 0
}

# ─── 6.5. Configuración Automática de HTTPS ────────────────────────────────
setup_https_automatic() {
    log_info "Configurando HTTPS automáticamente..."
    cd "$INSTALL_DIR"
    
    # Crear directorio SSL
    local SSL_DIR="$INSTALL_DIR/docker/nginx/ssl"
    mkdir -p "$SSL_DIR"

    # Usar la IP del sistema
    local SERVER_IP="${VOZIPOMNI_IPV4:-127.0.0.1}"

    # Webroot ACME montado en nginx (/var/www/certbot); se crea siempre para que
    # Docker no lo cree como directorio root al montar el volumen.
    mkdir -p "$ACME_WEBROOT" 2>/dev/null || true

    # Dominio cambiado o quitado: borrar el certificado del dominio anterior
    remove_old_domain_cert

    # Con dominio: intentar Let's Encrypt. Si falla, se sigue con el autofirmado de siempre.
    LETSENCRYPT_OK=false
    if [ -n "${VOZIPOMNI_DOMAIN:-}" ]; then
        if setup_letsencrypt_cert "$SSL_DIR"; then
            LETSENCRYPT_OK=true
        else
            log_warning "No se obtuvo certificado para ${VOZIPOMNI_DOMAIN}: se usará certificado autofirmado para la IP ${SERVER_IP}"
        fi
    fi

    # credentials.txt se escribe antes de conocer el resultado: si no hubo
    # certificado para el dominio, no anunciar https://dominio (no sería válido)
    if [ -n "${VOZIPOMNI_DOMAIN:-}" ] && [ "$LETSENCRYPT_OK" != true ] && [ -f "$INSTALL_DIR/credentials.txt" ]; then
        sed -i "s|https://${VOZIPOMNI_DOMAIN}|https://${SERVER_IP}|g" "$INSTALL_DIR/credentials.txt" 2>/dev/null || true
    fi

    if [ "$LETSENCRYPT_OK" != true ]; then
    # Verificar si ya existen certificados válidos
    if [ -f "$SSL_DIR/vozipomni.crt" ] && [ -f "$SSL_DIR/vozipomni.key" ]; then
        log_info "Certificados SSL ya existen, verificando validez..."
        if [ "$DOMAIN_REMOVED" = true ] && ! cert_is_self_signed "$SSL_DIR/vozipomni.crt"; then
            log_info "Dominio quitado: reemplazando el certificado del dominio por uno autofirmado..."
        elif openssl x509 -checkend 86400 -noout -in "$SSL_DIR/vozipomni.crt" 2>/dev/null; then
            log_success "Certificados SSL válidos encontrados, reutilizando..."
            return 0
        else
            log_warning "Certificados existentes expirados o inválidos, regenerando..."
        fi
    fi
    
    # Generar certificados autofirmados
    log_info "Generando certificados SSL autofirmados (válidos 365 días)..."
    
    # Generar certificado con OpenSSL
    if command -v openssl &>/dev/null; then
        openssl req -x509 -nodes -days 365 -newkey rsa:2048 \
            -keyout "$SSL_DIR/vozipomni.key" \
            -out "$SSL_DIR/vozipomni.crt" \
            -subj "/C=CO/ST=Bogota/L=Bogota/O=VozipCX/OU=IT/CN=${SERVER_IP}" \
            -addext "subjectAltName=IP:${SERVER_IP},DNS:localhost,DNS:vozipomni.local" \
            2>/dev/null
        
        if [ $? -eq 0 ]; then
            # Establecer permisos correctos
            chmod 644 "$SSL_DIR/vozipomni.crt"
            chmod 600 "$SSL_DIR/vozipomni.key"
            
            log_success "✓ Certificados SSL generados"
            log_info "  Certificado: $SSL_DIR/vozipomni.crt"
            log_info "  Clave privada: $SSL_DIR/vozipomni.key"
            log_info "  Válido para: IP:${SERVER_IP}, DNS:localhost"
        else
            log_error "Error al generar certificados SSL"
            return 1
        fi
    else
        # openssl se instala en install_base_dependencies; no debería llegar aquí
        log_error "OpenSSL no está instalado (debió instalarse con las dependencias base)"
        return 1
    fi
    fi  # fin del bloque autofirmado (LETSENCRYPT_OK != true)
    
    # Aplicar configuración HTTPS a nginx
    log_info "Configurando Nginx para HTTPS..."
    
    local NGINX_CONF="$INSTALL_DIR/docker/nginx/default.prod.conf"
    local NGINX_HTTPS_CONF="$INSTALL_DIR/docker/nginx/default.https.conf"
    
    if [ -f "$NGINX_HTTPS_CONF" ]; then
        if [ -f "$NGINX_CONF" ] && [ "$(cksum < "$NGINX_HTTPS_CONF")" = "$(cksum < "$NGINX_CONF")" ]; then
            # Ya aplicada: no reescribir ni acumular backups en cada --update
            log_success "✓ Configuración HTTPS de Nginx ya aplicada"
        else
            # Hacer backup de la configuración actual
            if [ -f "$NGINX_CONF" ]; then
                cp "$NGINX_CONF" "$NGINX_CONF.backup-$(date +%Y%m%d-%H%M%S)"
            fi

            # Aplicar configuración HTTPS
            cp "$NGINX_HTTPS_CONF" "$NGINX_CONF"
            log_success "✓ Configuración HTTPS aplicada a Nginx"
        fi
    else
        log_warning "Archivo de configuración HTTPS no encontrado, usando configuración por defecto"
    fi
    
    # Actualizar variables de entorno para usar HTTPS
    log_info "Actualizando variables de entorno para HTTPS..."
    
    if [ -f "$INSTALL_DIR/.env" ]; then
        # Actualizar URLs para usar HTTPS/WSS
        sed -i "s|http://${SERVER_IP}|https://${SERVER_IP}|g" "$INSTALL_DIR/.env" 2>/dev/null || \
            sed -i '' "s|http://${SERVER_IP}|https://${SERVER_IP}|g" "$INSTALL_DIR/.env" 2>/dev/null
        
        sed -i "s|ws://${SERVER_IP}|wss://${SERVER_IP}|g" "$INSTALL_DIR/.env" 2>/dev/null || \
            sed -i '' "s|ws://${SERVER_IP}|wss://${SERVER_IP}|g" "$INSTALL_DIR/.env" 2>/dev/null
        
        log_success "✓ Variables de entorno actualizadas para HTTPS"
    fi
    
    log_success "HTTPS configurado correctamente"
    if [ "$LETSENCRYPT_OK" = true ]; then
        log_success "Certificado Let's Encrypt válido: https://${VOZIPOMNI_DOMAIN}"
        return 0
    fi
    log_info ""
    log_info "╔════════════════════════════════════════════════════════════╗"
    log_info "║  ⚠️  CERTIFICADO AUTOFIRMADO                               ║"
    log_info "╚════════════════════════════════════════════════════════════╝"
    log_info ""
    log_info "El navegador mostrará advertencia de seguridad."
    log_info "Esto es NORMAL para certificados autofirmados."
    log_info ""
    log_info "Para continuar:"
    log_info "  1. Click en 'Avanzado'"
    log_info "  2. Click en 'Continuar a ${SERVER_IP} (sitio no seguro)'"
    log_info ""
    log_info "El sistema funcionará normalmente después de aceptar."
    log_info ""
}

# ─── 6.9. Ajustar límites de CPU al hardware ────────────────────────────────
# Docker rechaza crear un contenedor con "cpus" mayor que los CPUs del host
# ("range of CPUs is from 0.01 to N"). docker-compose.prod.yml lee los límites
# desde CPU_LIMIT_* en .env; aquí se fijan como min(valor deseado, nproc).
configure_cpu_limits() {
    local env_file="$INSTALL_DIR/.env" host_cpus name wanted value host_mem_mb mem_cap
    [ -f "$env_file" ] || return 0
    host_cpus=$(nproc 2>/dev/null || getconf _NPROCESSORS_ONLN 2>/dev/null || echo 1)
    log_info "CPUs disponibles: $host_cpus — ajustando límites de CPU de los contenedores"
    for pair in CPU_LIMIT_POSTGRES:2.0 CPU_LIMIT_REDIS:1.0 CPU_LIMIT_BACKEND:2.0 \
                CPU_LIMIT_CELERY:2.0 CPU_LIMIT_ASTERISK:4.0 CPU_LIMIT_TRANSCRIBER:2.0; do
        name="${pair%%:*}"
        wanted="${pair#*:}"
        value=$(awk -v w="$wanted" -v h="$host_cpus" 'BEGIN { printf "%.2f", (w > h ? h : w) }')
        sed -i "/^${name}=/d" "$env_file"
        printf '%s=%s\n' "$name" "$value" >> "$env_file"
    done

    # Memoria (g): cada límite se recorta a la mitad de la RAM del host, para que
    # el límite del contenedor actúe antes que el OOM killer del sistema.
    host_mem_mb=$(awk '/^MemTotal:/ { printf "%d", $2 / 1024 }' /proc/meminfo 2>/dev/null || echo 0)
    if [ "${host_mem_mb:-0}" -gt 0 ] 2>/dev/null; then
        mem_cap=$(( host_mem_mb / 2 ))
        [ "$mem_cap" -lt 512 ] && mem_cap=512
        log_info "RAM: ${host_mem_mb} MB — límite máximo por contenedor: ${mem_cap} MB"
        for pair in MEM_LIMIT_POSTGRES:2048 MEM_LIMIT_REDIS:1024 MEM_LIMIT_BACKEND:2048 \
                    MEM_LIMIT_CELERY:1024 MEM_LIMIT_ASTERISK:4096 MEM_LIMIT_TRANSCRIBER:2048; do
            name="${pair%%:*}"
            wanted="${pair#*:}"
            value=$(( wanted < mem_cap ? wanted : mem_cap ))
            sed -i "/^${name}=/d" "$env_file"
            printf '%s=%sM\n' "$name" "$value" >> "$env_file"
        done
        [ "$host_mem_mb" -lt 3800 ] && log_warning "El servidor tiene menos de 4 GB de RAM: se recomiendan 8 GB en producción"
    fi
    chmod 600 "$env_file"
}

# Rotación de logs del host (nginx y asterisk montados en ./logs) — M-8
configure_logrotate() {
    [ -d /etc/logrotate.d ] || { command -v dnf &>/dev/null && dnf install -y logrotate >/dev/null 2>&1; } || true
    [ -d /etc/logrotate.d ] || { log_warning "logrotate no disponible: los logs de $INSTALL_DIR/logs no rotarán"; return 0; }
    cat > /etc/logrotate.d/vozipomni <<LOGROTATE 2>/dev/null || { log_warning "No se pudo configurar logrotate"; return 0; }
# Generado por deploy.sh de VozipCX
$INSTALL_DIR/logs/nginx/*.log $INSTALL_DIR/logs/asterisk/messages $INSTALL_DIR/logs/asterisk/*.log /var/log/vozipomni-backup.log {
    daily
    rotate 14
    compress
    delaycompress
    missingok
    notifempty
    copytruncate
    su root root
}
LOGROTATE
    log_success "Rotación diaria de logs configurada (/etc/logrotate.d/vozipomni, 14 días)"
    # Aviso de disco
    local free_gb
    free_gb=$(df -BG --output=avail / 2>/dev/null | tail -1 | tr -dc '0-9')
    if [ -n "$free_gb" ] && [ "$free_gb" -lt 10 ]; then
        log_warning "Quedan solo ${free_gb} GB libres en /: las grabaciones pueden llenar el disco"
    fi
    return 0
}

# ─── 7. Build & Deploy ──────────────────────────────────────────────────────
deploy_services() {
    log_info "Desplegando servicios..."
    cd "$INSTALL_DIR"
    configure_cpu_limits

    # Parar servicios anteriores si existen
    $COMPOSE_CMD -f docker-compose.prod.yml down --remove-orphans 2>/dev/null || true

    # Build
    log_info "Construyendo imágenes Docker (esto puede tardar varios minutos)..."
    $COMPOSE_CMD -f docker-compose.prod.yml build 2>&1

    # Asegurar que init.sql sea un archivo regular.
    # Docker crea un directorio si el archivo fuente no existía al montar
    # el bind mount por primera vez → PostgreSQL falla al leerlo.
    local INIT_SQL="$INSTALL_DIR/docker/postgresql/init.sql"
    if [ -d "$INIT_SQL" ]; then
        log_warning "init.sql es un directorio (artefacto de Docker), recreando como archivo..."
        rm -rf "$INIT_SQL"
    fi
    if [ ! -f "$INIT_SQL" ]; then
        mkdir -p "$(dirname "$INIT_SQL")"
        cat > "$INIT_SQL" <<'INITSQL'
-- Inicialización de la base de datos VozipCX
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pg_trgm";
SET timezone = 'America/Bogota';
CREATE SCHEMA IF NOT EXISTS reports;
CREATE SCHEMA IF NOT EXISTS analytics;
GRANT ALL ON SCHEMA public TO vozipomni_user;
GRANT ALL ON SCHEMA reports TO vozipomni_user;
GRANT ALL ON SCHEMA analytics TO vozipomni_user;
INITSQL
        log_info "init.sql recreado"
    fi

    # ─── Fase 1: Data stores ─────────────────────────────────────────────
    log_info "Iniciando PostgreSQL y Redis..."
    $COMPOSE_CMD -f docker-compose.prod.yml up -d postgres redis 2>&1

    if ! wait_container_healthy "vozipomni_postgres" 180; then
        log_error "PostgreSQL no arrancó correctamente"
        $COMPOSE_CMD -f docker-compose.prod.yml logs --tail=30 postgres
        exit 1
    fi

    if ! wait_container_healthy "vozipomni_redis" 60; then
        log_warning "Redis no reporta healthy — continuando de todos modos"
    fi

    # Verificar SIEMPRE: aunque el .env sea nuevo (p.ej. se borró /opt/vozipomni a
    # mano), el volumen de PostgreSQL de una instalación anterior sobrevive con la
    # contraseña vieja y el backend fallaría con "password authentication failed".
    # La verificación es barata y, si no coincide, actualiza la contraseña sin perder datos.
    verify_postgres_credentials || exit 1

    # ─── Fase 2: Backend ─────────────────────────────────────────────────
    log_info "Iniciando backend..."
    $COMPOSE_CMD -f docker-compose.prod.yml up -d backend 2>&1

    # El backend tiene start_period=120s (migraciones + collectstatic).
    # Esperamos hasta 300s (5 min) para que pase el healthcheck.
    if ! wait_container_healthy "vozipomni_backend" 300; then
        log_warning "Backend aún no reporta healthy — revisando logs:"
        $COMPOSE_CMD -f docker-compose.prod.yml logs --tail=40 backend
        echo ""
        log_info "Reintentando backend..."
        $COMPOSE_CMD -f docker-compose.prod.yml restart backend 2>/dev/null || true
        # Dar 60s extra tras reinicio
        wait_container_healthy "vozipomni_backend" 180 || true
    fi

    # ─── Fase 2.5: Permisos del volumen Asterisk ────────────────────────
    # El volumen asterisk_lib puede quedar con ownership root:root si fue creado
    # por una versión anterior o en un deploy fallido. Asterisk corre como
    # usuario 'asterisk' y necesita escribir astdb.sqlite3 en /var/lib/asterisk.
    log_info "Verificando permisos del volumen Asterisk..."
    ASTERISK_VOL="$(basename "${INSTALL_DIR:-/opt/vozipomni}")_asterisk_lib"
    docker run --rm -v "${ASTERISK_VOL}:/var/lib/asterisk" alpine \
        chmod 775 /var/lib/asterisk 2>/dev/null \
        && log_info "Permisos de /var/lib/asterisk corregidos" \
        || log_warning "No se pudo corregir permisos de asterisk_lib (volumen puede no existir aún)"

    # ─── Fase 3: Resto de servicios ──────────────────────────────────────
    log_info "Iniciando todos los servicios restantes..."
    $COMPOSE_CMD -f docker-compose.prod.yml up -d 2>&1
    

    log_success "Servicios iniciados"
}

# Ejecuta un comando de manage.py en el backend sin abortar el deploy si falla
run_manage_nonfatal() {
    $COMPOSE_CMD -f docker-compose.prod.yml exec -T backend python manage.py "$@" 2>&1 \
        || log_warning "manage.py $1 falló (no bloquea el despliegue)"
    return 0
}
# ─── 8. wait_for_env — Polling HTTP ──────────────────────
wait_for_env() {
    local url="http://localhost:8000/api/health/"
    local WAIT_TIMEOUT=${1:-600}
    local WAIT_INTERVAL=10
    local elapsed=0

    log_info "Esperando que VozipCX esté listo (máx ${WAIT_TIMEOUT}s)..."
    echo ""

    while [ $elapsed -lt $WAIT_TIMEOUT ]; do
        local http_code
        http_code=$(curl -sS -o /dev/null -w "%{http_code}" --connect-timeout 5 "$url" 2>/dev/null || echo "000")

        case $http_code in
            200|301|302|403)
                echo ""
                log_success "Backend respondiendo (HTTP $http_code) — ${elapsed}s"
                return 0
                ;;
            *)
                printf "  [%3ds/%ds] HTTP %s — esperando...\\r" "$elapsed" "$WAIT_TIMEOUT" "$http_code"
                ;;
        esac

        sleep $WAIT_INTERVAL
        elapsed=$((elapsed + WAIT_INTERVAL))
    done

    echo ""
    log_warning "Timeout alcanzado. Verifique: $COMPOSE_CMD -f docker-compose.prod.yml logs backend"
    return 1
}

# ─── 8.5. Preparar entorno antes de migraciones ────────────────────────────
prepare_environment() {
    log_info "Preparando entorno de aplicación..."
    cd "$INSTALL_DIR"
    
    # ─── 1. Crear directorio de logs ────────────────────────────────────────
    log_info "Creando directorio de logs..."
    $COMPOSE_CMD -f docker-compose.prod.yml exec -T backend mkdir -p /app/logs 2>/dev/null || true
    $COMPOSE_CMD -f docker-compose.prod.yml exec -T backend chmod 755 /app/logs 2>/dev/null || true
    $COMPOSE_CMD -f docker-compose.prod.yml exec -T backend chown -R 1000:1000 /app/logs 2>/dev/null || true
    log_success "✓ Directorio de logs creado"
    
    # ─── 2. Generar clave de encriptación ───────────────────────────────────
    log_info "Generando clave de encriptación para contraseñas SIP..."
    local ENCRYPTION_KEY=""
    
    # Intentar generar dentro del contenedor
    ENCRYPTION_KEY=$($COMPOSE_CMD -f docker-compose.prod.yml exec -T backend python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())" 2>/dev/null || echo "")
    
    # Si falla, intentar localmente
    if [ -z "$ENCRYPTION_KEY" ]; then
        log_info "Generando clave localmente..."
        if command -v python3 &>/dev/null; then
            python3 -c "from cryptography.fernet import Fernet" 2>/dev/null || \
                pip3 install -q cryptography 2>/dev/null || true
            ENCRYPTION_KEY=$(python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())" 2>/dev/null || echo "")
        fi
    fi
    
    if [ -n "$ENCRYPTION_KEY" ]; then
        # Agregar a .env principal si no existe
        if ! grep -q "FIELD_ENCRYPTION_KEY" "$INSTALL_DIR/.env"; then
            echo "" >> "$INSTALL_DIR/.env"
            echo "# Encriptación de contraseñas SIP" >> "$INSTALL_DIR/.env"
            echo "FIELD_ENCRYPTION_KEY=$ENCRYPTION_KEY" >> "$INSTALL_DIR/.env"
            log_success "✓ Clave de encriptación agregada a .env"
        else
            log_info "Clave de encriptación ya existe en .env"
        fi
        
        # Agregar a backend/.env
        if [ -f "$INSTALL_DIR/backend/.env" ]; then
            if ! grep -q "FIELD_ENCRYPTION_KEY" "$INSTALL_DIR/backend/.env"; then
                echo "FIELD_ENCRYPTION_KEY=$ENCRYPTION_KEY" >> "$INSTALL_DIR/backend/.env"
                log_success "✓ Clave de encriptación agregada a backend/.env"
            fi
        fi
        
        # Reiniciar backend para cargar la nueva variable
        log_info "Reiniciando backend para cargar configuración..."
        $COMPOSE_CMD -f docker-compose.prod.yml restart backend 2>&1 | grep -v "Container" || true
        
        # Esperar a que backend esté completamente listo (más tiempo)
        log_info "Esperando a que backend cargue la configuración..."
        sleep 5
        for i in {1..30}; do
            if $COMPOSE_CMD -f docker-compose.prod.yml exec -T backend python -c "import os; exit(0 if os.getenv('FIELD_ENCRYPTION_KEY') else 1)" 2>/dev/null; then
                log_success "✓ Backend cargó la configuración correctamente"
                break
            fi
            sleep 2
        done
    else
        log_warning "No se pudo generar clave de encriptación automáticamente"
        log_info "Genere manualmente después con:"
        log_info "  docker compose -f docker-compose.prod.yml exec backend python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\""
    fi
    
    # ─── 3. Crear migraciones pendientes ────────────────────────────────────
    log_info "Verificando migraciones pendientes..."
    $COMPOSE_CMD -f docker-compose.prod.yml exec -T backend python manage.py makemigrations 2>&1 | \
        grep -v "No changes detected" || log_info "Migraciones creadas"
    
    log_success "Entorno preparado correctamente"
}

# ─── 9. Post-deploy ─────────────────────────────────────────────────────────
post_deploy() {
    log_info "Ejecutando migraciones..."
    cd "$INSTALL_DIR"

    # Esperar PostgreSQL
    for i in {1..60}; do
        if $COMPOSE_CMD -f docker-compose.prod.yml exec -T postgres pg_isready -U vozipomni_user -d vozipomni > /dev/null 2>&1; then
            break
        fi
        sleep 2
    done

    $COMPOSE_CMD -f docker-compose.prod.yml exec -T backend python manage.py migrate --noinput 2>/dev/null || \
    $COMPOSE_CMD -f docker-compose.prod.yml run --rm backend python manage.py migrate --noinput
    run_manage_nonfatal check_security_config
    run_manage_nonfatal sync_periodic_tasks

    # Crear superusuario
    log_info "Creando usuario administrador..."
    $COMPOSE_CMD -f docker-compose.prod.yml exec -T backend python manage.py shell <<PYEOF 2>/dev/null || true
from django.contrib.auth import get_user_model
User = get_user_model()
if not User.objects.filter(username='admin').exists():
    u = User.objects.create_superuser('admin', 'admin@vozipomni.local', '${ADMIN_PASSWORD}')
    u.role = 'admin'
    u.save(update_fields=['role'])
    print('Superuser creado')
else:
    # Asegurar que el admin existente tenga rol correcto
    User.objects.filter(username='admin').update(role='admin')
    print('Superuser ya existe')
PYEOF

    log_success "Post-deploy completado"
}

# ─── 9.5. Aplicar Mejoras v3.0.0 ────────────────────────────────────────────
apply_v3_improvements() {
    log_info "════════════════════════════════════════════════════════"
    log_info "  Aplicando Mejoras v3.0.0 (20/20 completadas)"
    log_info "════════════════════════════════════════════════════════"
    cd "$INSTALL_DIR"
    
    # ─── 1. Generar clave de encriptación ───────────────────────────────────
    log_info "Generando clave de encriptación para contraseñas SIP..."
    local ENCRYPTION_KEY=""
    
    # Intentar generar dentro del contenedor
    ENCRYPTION_KEY=$($COMPOSE_CMD -f docker-compose.prod.yml exec -T backend python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())" 2>/dev/null || echo "")
    
    # Si falla, intentar localmente
    if [ -z "$ENCRYPTION_KEY" ]; then
        log_info "Generando clave localmente..."
        if command -v python3 &>/dev/null; then
            # Instalar cryptography si no está
            python3 -c "from cryptography.fernet import Fernet" 2>/dev/null || \
                pip3 install -q cryptography 2>/dev/null || true
            ENCRYPTION_KEY=$(python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())" 2>/dev/null || echo "")
        fi
    fi
    
    if [ -n "$ENCRYPTION_KEY" ]; then
        # Agregar a .env principal si no existe
        if ! grep -q "FIELD_ENCRYPTION_KEY" "$INSTALL_DIR/.env"; then
            cat >> "$INSTALL_DIR/.env" <<ENVCONFIG

# ═══════════════════════════════════════════════════════════════════════════
# Mejoras v3.0.0 - VozipCX Contact Center
# ═══════════════════════════════════════════════════════════════════════════

# Encriptación de contraseñas SIP
FIELD_ENCRYPTION_KEY=$ENCRYPTION_KEY

# Configuraciones del Dialer
DIALER_PREDICTIVE_RATIO=1.5
DIALER_ABANDON_TARGET=0.03
DIALER_MAX_RATIO=3.0
DIALER_MIN_RATIO=1.0
DIALER_PROCESSING_INTERVAL=5
DIALER_MAX_CONCURRENT_CALLS=100

# Configuraciones de Grabaciones
RECORDING_ARCHIVE_DAYS=90
RECORDING_DELETE_DAYS=180
RECORDING_FILE_FORMAT=wav
RECORDING_AUDIO_QUALITY=high
ENVCONFIG
            log_success "✓ Configuración v3.0.0 agregada a .env"
        else
            log_info "Configuración v3.0.0 ya existe en .env"
        fi
        
        # Agregar a backend/.env
        if [ -f "$INSTALL_DIR/backend/.env" ]; then
            if ! grep -q "FIELD_ENCRYPTION_KEY" "$INSTALL_DIR/backend/.env"; then
                echo "FIELD_ENCRYPTION_KEY=$ENCRYPTION_KEY" >> "$INSTALL_DIR/backend/.env"
                log_success "✓ Clave de encriptación agregada a backend/.env"
            fi
        fi
    else
        log_warning "No se pudo generar clave de encriptación automáticamente"
        log_info "Genere manualmente después con:"
        log_info "  python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\""
    fi
    
    # ─── 2. Reiniciar servicios para cargar nueva configuración ─────────────
    log_info "Reiniciando servicios con nueva configuración..."
    $COMPOSE_CMD -f docker-compose.prod.yml restart backend celery_worker celery_beat 2>&1 | grep -v "Container" || true
    
    # Esperar a que backend esté listo
    log_info "Esperando a que backend esté listo..."
    sleep 15
    
    # ─── 3. Aplicar migraciones de mejoras ──────────────────────────────────
    log_info "Aplicando migraciones de mejoras v3.0.0..."
    
    # Aplicar todas las migraciones pendientes
    $COMPOSE_CMD -f docker-compose.prod.yml exec -T backend python manage.py migrate 2>&1 | \
        grep -v "No migrations to apply" | grep -v "^$" || true
    
    log_success "✓ Migraciones aplicadas"
    
    # ─── 4. Encriptar contraseñas SIP existentes ────────────────────────────
    if [ -n "$ENCRYPTION_KEY" ]; then
        log_info "Encriptando contraseñas SIP existentes..."
        $COMPOSE_CMD -f docker-compose.prod.yml exec -T backend python manage.py encrypt_sip_passwords 2>&1 | \
            grep -v "^$" || {
            log_info "Comando encrypt_sip_passwords no disponible (normal en instalación nueva)"
        }
    fi
    
    # ─── 5. Verificar servicios mejorados ───────────────────────────────────
    log_info "Verificando servicios mejorados..."
    
    # Verificar API Swagger
    local api_check=$(curl -s -o /dev/null -w "%{http_code}" "http://localhost/api/docs/" 2>/dev/null || echo "000")
    if [ "$api_check" = "200" ] || [ "$api_check" = "301" ]; then
        log_success "✓ API Swagger disponible"
    else
        log_info "API Swagger: HTTP $api_check (puede tardar unos segundos)"
    fi
    
    # Verificar métricas Prometheus
    local metrics_check=$(curl -s "http://localhost:8000/metrics" 2>/dev/null | grep -c "campaign_" 2>/dev/null || echo "0")
    metrics_check=$(echo "$metrics_check" | tr -d ' \n\r')
    if [ -n "$metrics_check" ] && [ "$metrics_check" -gt 0 ] 2>/dev/null; then
        log_success "✓ Métricas Prometheus activas ($metrics_check métricas de campaña)"
    else
        log_info "Métricas Prometheus: Verificar después"
    fi
    
    # ─── 6. Resumen de mejoras ──────────────────────────────────────────────
    echo ""
    log_success "════════════════════════════════════════════════════════"
    log_success "  Mejoras v3.0.0 Aplicadas Exitosamente"
    log_success "════════════════════════════════════════════════════════"
    echo ""
    echo -e "${GREEN}✅ Mejoras implementadas:${NC}"
    echo "   • Service Layer (CampaignService, AgentService, ContactService)"
    echo "   • Event-Driven Architecture (desacoplamiento de módulos)"
    echo "   • Circuit Breaker y Retry Logic (resiliencia)"
    echo "   • Métricas Prometheus (observabilidad)"
    echo "   • Logging Estructurado JSON"
    echo "   • Encriptación de contraseñas SIP"
    echo "   • Optimización de queries (90% reducción)"
    echo "   • Índices de base de datos"
    echo "   • Tests unitarios"
    echo "   • Docstrings completos"
    echo ""
    echo -e "${BLUE}📚 Documentación:${NC}"
    echo "   • Completa: $INSTALL_DIR/IMPROVEMENTS.md"
    echo "   • Resumen: $INSTALL_DIR/MEJORAS_RESUMEN.md"
    echo "   • Guía rápida: $INSTALL_DIR/QUICK_START_IMPROVEMENTS.md"
    echo ""
    echo -e "${BLUE}🔗 URLs adicionales:${NC}"
    echo "   • API Docs: http://$VOZIPOMNI_IPV4/api/docs/"
    echo "   • Métricas: http://$VOZIPOMNI_IPV4:8000/metrics"
    echo ""
}

# ─── 10. Actualización de instalación existente ────────────────────────────
update_production() {
    log_info "════════════════════════════════════════════════════════"
    log_info "  Modo UPDATE — actualizando instalación existente"
    log_info "  Los datos (BD, grabaciones, .env) NO se borran"
    log_info "════════════════════════════════════════════════════════"

    # Verificar que existe una instalación
    if [ ! -d "$INSTALL_DIR/.git" ]; then
        log_error "No se encontró instalación en $INSTALL_DIR"
        log_error "Ejecuta sin --update para realizar una instalación nueva."
        exit 1
    fi

    cd "$INSTALL_DIR"

    # 1. Detectar compose
    if docker compose version &>/dev/null 2>&1; then
        COMPOSE_CMD="docker compose"
    elif docker-compose version &>/dev/null 2>&1; then
        COMPOSE_CMD="docker-compose"
    else
        log_error "docker compose no encontrado"
        exit 1
    fi
    log_success "Usando: $COMPOSE_CMD"

    # Migrar variables introducidas por versiones nuevas sin regenerar secretos
    # existentes ni alterar el estado de PostgreSQL, Redis o Asterisk.
    ensure_update_secrets() {
        local env_file="$INSTALL_DIR/.env"
        local generated_password
        [ -f "$env_file" ] || { log_error "No existe $env_file"; exit 1; }

        if ! grep -q '^GRAFANA_PASSWORD=' "$env_file" || [ -z "$(grep '^GRAFANA_PASSWORD=' "$env_file" | head -1 | cut -d= -f2-)" ]; then
            generated_password=$(openssl rand -base64 24 | tr -d '=+/' | cut -c1-20)
            printf '\nGRAFANA_PASSWORD=%s\n' "$generated_password" >> "$env_file"
            chmod 600 "$env_file"
            log_success "GRAFANA_PASSWORD generado para instalación existente"
        fi

        # Nuevo en esta versión: secreto de TURN (coturn) para credenciales temporales
        ensure_env_secret TURN_SECRET 32

        for variable in SECRET_KEY POSTGRES_PASSWORD REDIS_PASSWORD ASTERISK_AMI_PASSWORD FIELD_ENCRYPTION_KEY; do
            if ! grep -q "^${variable}=" "$env_file" || [ -z "$(grep "^${variable}=" "$env_file" | head -1 | cut -d= -f2-)" ]; then
                log_error "Falta $variable en $env_file"
                log_error "Defínala manualmente antes de continuar; no se generará automáticamente durante un update."
                exit 1
            fi
        done
    }

    ensure_update_secrets

    # Puertos de TURN (coturn) para instalaciones existentes
    if command -v ufw &>/dev/null && ufw status 2>/dev/null | grep -q "Status: active"; then
        for port in 3478/tcp 3478/udp 49152:49200/udp; do ufw allow "$port" >/dev/null 2>&1 || true; done
        log_success "Firewall: puertos TURN 3478 y 49152-49200/udp abiertos"
    elif command -v firewall-cmd &>/dev/null && firewall-cmd --state >/dev/null 2>&1; then
        for port in 3478/tcp 3478/udp 49152-49200/udp; do firewall-cmd --permanent --add-port="$port" >/dev/null 2>&1 || true; done
        firewall-cmd --reload >/dev/null 2>&1 || true
        log_success "Firewall: puertos TURN 3478 y 49152-49200/udp abiertos"
    fi

    # 1b. Persistir IPs en .env para futuros reinicios (no depender de env vars de shell)
    if [ -f "$INSTALL_DIR/.env" ]; then
        # VOZIPOMNI_IPV4 siempre se actualiza si se pasó como argumento
        if [ -n "${VOZIPOMNI_IPV4:-}" ]; then
            if grep -q "^VOZIPOMNI_IPV4=" "$INSTALL_DIR/.env"; then
                sed -i "s|^VOZIPOMNI_IPV4=.*|VOZIPOMNI_IPV4=${VOZIPOMNI_IPV4}|" "$INSTALL_DIR/.env"
            else
                echo "VOZIPOMNI_IPV4=${VOZIPOMNI_IPV4}" >> "$INSTALL_DIR/.env"
            fi
            log_success "VOZIPOMNI_IPV4=${VOZIPOMNI_IPV4} guardado en .env"
        fi
        # NAT_IPV4 solo si se pasó --nat
        if [ -n "${NAT_IPV4:-}" ]; then
            if grep -q "^NAT_IPV4=" "$INSTALL_DIR/.env"; then
                sed -i "s|^NAT_IPV4=.*|NAT_IPV4=${NAT_IPV4}|" "$INSTALL_DIR/.env"
            else
                echo "NAT_IPV4=${NAT_IPV4}" >> "$INSTALL_DIR/.env"
            fi
            log_success "NAT_IPV4=${NAT_IPV4} guardado en .env"
        fi
        # CRM integrado (--with-crm / --without-crm)
        configure_crm_env
        # Dominio: solo si hay uno (pasado o guardado) o se quitó con --domain none
        if [ -n "${VOZIPOMNI_DOMAIN:-}" ] || [ "$DOMAIN_REMOVED" = true ]; then
            persist_domain_env
            if [ -n "${VOZIPOMNI_IPV4:-}" ]; then
                sed -i "s|^ALLOWED_HOSTS=.*|ALLOWED_HOSTS=$(env_allowed_hosts)|" "$INSTALL_DIR/.env"
                sed -i "s|^CORS_ORIGINS=.*|CORS_ORIGINS=$(env_cors_origins)|" "$INSTALL_DIR/.env"
            fi
            log_success "Dominio en .env: ${VOZIPOMNI_DOMAIN:-(ninguno)}"
        fi
    fi

    # 1c. Respaldo de la base ANTES de traer código y migrar (permite volver atrás)
    backup_db_before_update
    # 2. Actualizar código
    log_info "Actualizando código desde GitHub (rama: ${BRANCH:-main})..."
    git fetch origin
    git checkout "${BRANCH:-main}" 2>/dev/null || true
    # Descartar cambios locales para que git pull no falle
    # El entrypoint de Asterisk escribe la clave AMI y la IP en estos archivos montados:
    # se descartan (se regeneran al arrancar) para no guardarlos en un stash (M-2)
    git checkout -- docker/asterisk/configs 2>/dev/null || true
    git stash 2>/dev/null || true
    local deploy_hash_before
    deploy_hash_before=$(git hash-object "$INSTALL_DIR/deploy.sh" 2>/dev/null || echo "")
    git pull origin "${BRANCH:-main}"
    log_success "Código actualizado al último commit: $(git log --oneline -1)"

    # Bash ya tiene en memoria la versión anterior de este script: si el pull trajo un
    # deploy.sh distinto, relanzarlo para aplicar sus pasos nuevos (secretos, puertos, etc.).
    if [ -z "${VOZIPOMNI_DEPLOY_REEXEC:-}" ] && \
       [ "$(git hash-object "$INSTALL_DIR/deploy.sh" 2>/dev/null || echo "")" != "$deploy_hash_before" ]; then
        log_info "deploy.sh cambió con la actualización; relanzando la versión nueva..."
        trap - ERR
        exec env VOZIPOMNI_DEPLOY_REEXEC=1 bash "$INSTALL_DIR/deploy.sh" "${ORIG_ARGS[@]}"
    fi

    # 2b. Certificado del dominio (solo con dominio o --domain none; nunca aborta el update)
    if [ -n "${VOZIPOMNI_DOMAIN:-}" ] || [ "$DOMAIN_REMOVED" = true ]; then
        setup_https_automatic || log_warning "No se pudo actualizar el certificado SSL; se mantiene el actual"
        cd "$INSTALL_DIR"
        if nginx_container_running; then
            docker exec vozipomni_nginx nginx -s reload >/dev/null 2>&1 || true
        fi
    fi

    # 3. Reconstruir imágenes con el nuevo código
    log_info "Reconstruyendo imágenes Docker (sin cache de código)..."
    $COMPOSE_CMD -f docker-compose.prod.yml build \
        --build-arg BUILDKIT_INLINE_CACHE=1 \
        backend daphne frontend celery_worker celery_beat websocket_server dialer_engine nginx asterisk kamailio rtpengine transcriber \
        $(grep -q '^CRM_ENABLED=true' "$INSTALL_DIR/.env" 2>/dev/null && echo crm) 2>&1
    log_success "Imágenes reconstruidas"

    # 4. Reiniciar servicios con nuevas imágenes (up -d reemplaza solo los cambiados)
    log_info "Reiniciando servicios con nuevas imágenes..."
    configure_cpu_limits
    $COMPOSE_CMD -f docker-compose.prod.yml up -d --remove-orphans
    log_success "Servicios actualizados"
    if grep -q '^CRM_ENABLED=true' "$INSTALL_DIR/.env" 2>/dev/null; then
        log_info "CRM integrado: la primera instalación tarda varios minutos (ver: docker logs -f vozipomni_crm)"
    fi

    # 4b. Sincronizar contraseña de PostgreSQL si es necesario
    sync_postgres_password || {
        log_error "No se pudo sincronizar PostgreSQL. Ejecute: bash fix-db-password.sh"
        exit 1
    }

    # 5. Esperar que el backend esté healthy
    wait_container_healthy "vozipomni_backend" 180

    # 6. Aplicar migraciones pendientes
    log_info "Aplicando migraciones pendientes..."
    $COMPOSE_CMD -f docker-compose.prod.yml exec -T backend python manage.py migrate --noinput 2>&1 | \
        grep -v '^$' || true
    log_success "Migraciones aplicadas"
    run_manage_nonfatal check_security_config
    run_manage_nonfatal sync_periodic_tasks

    # 7. Asegurar que el usuario admin existe y tiene rol correcto
    log_info "Verificando usuario admin..."
    $COMPOSE_CMD -f docker-compose.prod.yml exec -T backend python manage.py shell <<PYEOF 2>/dev/null || true
from django.contrib.auth import get_user_model
User = get_user_model()
if not User.objects.filter(username='admin').exists():
    u = User.objects.create_superuser('admin', 'admin@vozipomni.local', 'admin')
    u.role = 'admin'
    u.save(update_fields=['role'])
    print('Usuario admin creado (contraseña: admin - CAMBIAR)')
else:
    # Verificar y corregir rol si es necesario
    updated = User.objects.filter(username='admin').exclude(role='admin').update(role='admin')
    if updated:
        print(f'Rol admin corregido para {updated} usuario(s)')
    else:
        print('Usuario admin OK')
PYEOF

    # 8. Recargar dialplan de Asterisk (recoge cambios en extensions.conf)
    # No debe abortar el deploy: Asterisk puede estar arrancando todavía.
    log_info "Verificando Asterisk antes de recargar dialplan..."
    if ! wait_container_healthy "vozipomni_asterisk" 60; then
        log_warning "Asterisk aún no reporta healthy. Se intentará reload no bloqueante..."
    fi

    log_info "Recargando dialplan de Asterisk..."
    local dialplan_ok=0
    local ast_output=""
    local attempt=1

    while [ "$attempt" -le 3 ]; do
        if ast_output=$($COMPOSE_CMD -f docker-compose.prod.yml exec -T asterisk asterisk -rx 'dialplan reload' 2>&1); then
            log_success "Dialplan recargado"
            dialplan_ok=1
            break
        fi
        log_warning "Intento ${attempt}/3 dialplan reload falló: $(echo "$ast_output" | head -n 1)"
        sleep 2
        attempt=$((attempt + 1))
    done

    if [ "$dialplan_ok" -ne 1 ]; then
        log_warning "Intentando fallback con 'core reload'..."
        attempt=1
        while [ "$attempt" -le 2 ]; do
            if ast_output=$($COMPOSE_CMD -f docker-compose.prod.yml exec -T asterisk asterisk -rx 'core reload' 2>&1); then
                log_success "Core reload ejecutado"
                dialplan_ok=1
                break
            fi
            log_warning "Intento ${attempt}/2 core reload falló: $(echo "$ast_output" | head -n 1)"
            sleep 2
            attempt=$((attempt + 1))
        done
    fi

    if [ "$dialplan_ok" -ne 1 ]; then
        log_warning "No se pudo recargar Asterisk en este momento (continuando deploy)."
    fi

    # 8b. Corregir dtmf_mode de troncales: rfc2833 → rfc4733
    # rfc2833 es el nombre de chan_sip; PJSIP requiere rfc4733. Si una troncal
    # tiene rfc2833 en la BD, el wizard no crea el endpoint y la llamada falla.
    log_info "Verificando dtmf_mode de troncales SIP..."
    $COMPOSE_CMD -f docker-compose.prod.yml exec -T backend python manage.py shell <<'PYEOF' 2>/dev/null || true
from apps.telephony.models import SIPTrunk
updated = SIPTrunk.objects.filter(dtmf_mode='rfc2833').update(dtmf_mode='rfc4733')
if updated:
    print(f'dtmf_mode corregido: rfc2833 → rfc4733 en {updated} troncal(es)')
else:
    print('dtmf_mode OK (todas las troncales usan rfc4733)')
PYEOF

    # 8c. Recargar configuración PJSIP para aplicar cambios de troncales
    # NOTA: No es fatal — un fallo temporal de AMI no debe abortar la actualización.
    # El administrador puede recargar manualmente con:
    #   docker compose -f docker-compose.prod.yml exec backend python manage.py shell
    #   >>> from apps.telephony.pjsip_config_generator import PJSIPConfigGenerator
    #   >>> PJSIPConfigGenerator().save_and_reload()
    log_info "Recargando configuración PJSIP..."
    local pjsip_out=""
    if pjsip_out=$($COMPOSE_CMD -f docker-compose.prod.yml exec -T backend python manage.py shell <<'PYEOF' 2>/dev/null
from apps.telephony.pjsip_config_generator import PJSIPConfigGenerator
gen = PJSIPConfigGenerator()
ok, msg = gen.save_and_reload()
print(f'PJSIP reload: {"OK" if ok else "ERROR"} — {msg}')
PYEOF
); then
        if echo "$pjsip_out" | grep -q 'PJSIP reload: ERROR'; then
            log_warning "$(echo "$pjsip_out" | tail -n 1)"
            log_warning "PJSIP no se pudo recargar ahora (AMI puede estar iniciando)."
            log_warning "Reintente manualmente si las troncales no aparecen registradas:"
            log_warning "  $COMPOSE_CMD -f docker-compose.prod.yml exec backend python manage.py shell -c"
            log_warning "  \"from apps.telephony.pjsip_config_generator import PJSIPConfigGenerator; PJSIPConfigGenerator().save_and_reload()\""
        else
            log_success "$(echo "$pjsip_out" | tail -n 1)"
        fi
    else
        log_warning "No se pudo ejecutar recarga PJSIP (AMI/servicio no listo). Continúa el update."
        log_warning "Recargue manualmente con: bash $INSTALL_DIR/deploy.sh --update $VOZIPOMNI_IPV4"
    fi

    # 9. Recolectar archivos estáticos
    log_info "Recolectando archivos estáticos..."
    $COMPOSE_CMD -f docker-compose.prod.yml exec -T backend python manage.py collectstatic --noinput --clear 2>&1 | \
        tail -1 || true

    echo ""
    log_success "════════════════════════════════════════════════════════"
    log_success "  ¡Actualización completada exitosamente!"
    log_success "════════════════════════════════════════════════════════"
    echo ""
    echo -e "${GREEN}Servicios activos:${NC}"
    $COMPOSE_CMD -f docker-compose.prod.yml ps --format 'table {{.Name}}\t{{.Status}}'
    echo ""
    if [ "$LETSENCRYPT_OK" = true ]; then
        echo -e "Accede a: ${GREEN}https://$VOZIPOMNI_DOMAIN${NC}"
    else
        echo -e "Accede a: ${GREEN}http://$VOZIPOMNI_IPV4${NC}  (o https si tienes SSL)"
    fi
}

# ─── 10. Mostrar resultado ──────────────────────────────────────────────────
show_result() {
    echo ""
    echo -e "${GREEN}╔════════════════════════════════════════════════════════════╗${NC}"
    echo -e "${GREEN}║                                                            ║${NC}"
    echo -e "${GREEN}║       ¡Despliegue de VozipCX v3.0.0 completado!          ║${NC}"
    echo -e "${GREEN}║                                                            ║${NC}"
    echo -e "${GREEN}╚════════════════════════════════════════════════════════════╝${NC}"
    echo ""
    # Con certificado Let's Encrypt se muestra el dominio; si no, las URLs por IP de siempre
    local web_base="http://$VOZIPOMNI_IPV4"
    echo -e "${BLUE}Accede a tu Contact Center:${NC}"
    if [ "$LETSENCRYPT_OK" = true ]; then
        web_base="https://$VOZIPOMNI_DOMAIN"
        echo -e "  → ${GREEN}https://$VOZIPOMNI_DOMAIN${NC}  (certificado Let's Encrypt válido)"
        echo ""
    else
        echo -e "  → ${GREEN}http://$VOZIPOMNI_IPV4${NC}"
        echo ""
        if [ -n "${VOZIPOMNI_DOMAIN:-}" ]; then
            echo -e "${YELLOW}⚠️  No se obtuvo certificado Let's Encrypt para $VOZIPOMNI_DOMAIN (se usa autofirmado).${NC}"
            echo -e "  Revise el DNS y el puerto 80, y vuelva a ejecutar deploy.sh"
            echo ""
        fi
        echo -e "${YELLOW}⚠️  HTTPS con certificado autofirmado:${NC}"
        echo -e "  El navegador mostrará una advertencia; acéptela para continuar."
        echo -e "  Para un certificado válido use un dominio: ${GREEN}sudo bash deploy.sh $VOZIPOMNI_IPV4 --domain su.dominio.com --email admin@su.dominio.com${NC}"
        echo ""
    fi
    echo -e "${BLUE}Credenciales:${NC}"
    echo -e "  Usuario:    ${GREEN}admin${NC}"
    echo -e "  Contraseña: ${GREEN}${ADMIN_PASSWORD}${NC}"
    echo ""
    echo -e "${BLUE}Credenciales completas:${NC} ${GREEN}$INSTALL_DIR/credentials.txt${NC}"
    echo ""
    echo -e "${BLUE}URLs del sistema:${NC}"
    echo -e "  Web:       ${GREEN}$web_base${NC}"
    echo -e "  Admin:     ${GREEN}$web_base/admin${NC}"
    echo -e "  API Docs:  ${GREEN}$web_base/api/docs/${NC}"
    echo -e "  Métricas:  ${GREEN}http://$VOZIPOMNI_IPV4:8000/metrics${NC}"
    echo ""
    echo -e "${BLUE}Comandos útiles:${NC}"
    echo -e "  Estado:    ${GREEN}cd $INSTALL_DIR && $COMPOSE_CMD -f docker-compose.prod.yml ps${NC}"
    echo -e "  Logs:      ${GREEN}cd $INSTALL_DIR && $COMPOSE_CMD -f docker-compose.prod.yml logs -f${NC}"
    echo -e "  Reiniciar: ${GREEN}cd $INSTALL_DIR && $COMPOSE_CMD -f docker-compose.prod.yml restart${NC}"
    echo -e "  Detener:   ${GREEN}cd $INSTALL_DIR && $COMPOSE_CMD -f docker-compose.prod.yml down${NC}"
    echo ""
    echo -e "${BLUE}Servicios:${NC}"
    $COMPOSE_CMD -f docker-compose.prod.yml ps 2>/dev/null || true
    echo ""
    echo -e "${GREEN}✨ Versión 3.0.0 - Todas las mejoras aplicadas${NC}"
    echo ""
}

# =============================================================================
# MAIN
# =============================================================================
# ─── Respaldos ───────────────────────────────────────────────────────────────
# Respaldo diario automático (03:30) con backup-production.sh. Idempotente.
configure_backup_cron() {
    local script="$INSTALL_DIR/backup-production.sh" cron_file="/etc/cron.d/vozipomni-backup"
    if [ ! -f "$script" ]; then
        log_warning "No se encontró $script: no se programan respaldos automáticos"
        return 0
    fi
    if [ ! -d /etc/cron.d ]; then
        log_warning "No existe /etc/cron.d: programe manualmente 'bash $script' a diario"
        return 0
    fi
    printf '%s\n' \
        "# Generado por deploy.sh de VozipCX: respaldo diario" \
        "SHELL=/bin/bash" \
        "PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin" \
        "30 3 * * * root INSTALL_DIR=$INSTALL_DIR bash $script >> /var/log/vozipomni-backup.log 2>&1" \
        > "$cron_file" 2>/dev/null && chmod 644 "$cron_file" 2>/dev/null \
        && log_success "Respaldo diario programado (03:30, $cron_file; destino: /var/backups/vozipomni)" \
        || log_warning "No se pudo programar el respaldo automático"
    # cronie no viene en algunas imágenes mínimas
    if ! command -v crond &>/dev/null && ! command -v cron &>/dev/null; then
        if command -v dnf &>/dev/null; then dnf install -y cronie >/dev/null 2>&1 || true
        elif command -v apt-get &>/dev/null; then DEBIAN_FRONTEND=noninteractive apt-get install -y cron >/dev/null 2>&1 || true
        fi
    fi
    systemctl enable --now crond >/dev/null 2>&1 || systemctl enable --now cron >/dev/null 2>&1 || true
    return 0
}

# pg_dump antes de --update. Si falla, se pregunta (interactivo) o se continúa con aviso.
backup_db_before_update() {
    local dir="/var/backups/vozipomni/pre-update" file
    file="$dir/postgres-$(date +%Y%m%d_%H%M%S).dump"
    mkdir -p "$dir" 2>/dev/null && chmod 700 "$dir" 2>/dev/null || true
    local db_user db_name
    db_user=$(grep '^POSTGRES_USER=' "$INSTALL_DIR/.env" 2>/dev/null | tail -1 | cut -d= -f2-); db_user="${db_user:-vozipomni_user}"
    db_name=$(grep '^POSTGRES_DB=' "$INSTALL_DIR/.env" 2>/dev/null | tail -1 | cut -d= -f2-);   db_name="${db_name:-vozipomni}"
    log_info "Respaldando la base de datos antes de actualizar..."
    if (cd "$INSTALL_DIR" && $COMPOSE_CMD -f docker-compose.prod.yml exec -T postgres \
            pg_dump -U "$db_user" -d "$db_name" --format=custom) > "$file" 2>/dev/null && [ -s "$file" ]; then
        chmod 600 "$file"
        log_success "Respaldo previo: $file"
        log_info "  Restaurar: docker compose -f docker-compose.prod.yml exec -T postgres pg_restore -U $db_user -d $db_name --clean < $file"
        # Conservar los 5 más recientes
        ls -1t "$dir"/postgres-*.dump 2>/dev/null | tail -n +6 | xargs -r rm -f
    else
        rm -f "$file"
        log_warning "No se pudo respaldar la base antes de actualizar (¿PostgreSQL detenido?)"
        if [ -t 0 ]; then
            read -r -p "¿Continuar la actualización sin respaldo? [s/N]: " ans
            [[ "$ans" =~ ^[sS]$ ]] || { log_error "Actualización cancelada"; exit 1; }
        fi
    fi
    return 0
}

main() {
    banner

    # Modo actualización: flujo corto sin borrar datos
    if [ "$UPDATE_ONLY" = true ]; then
        check_prerequisites
        install_base_dependencies
        update_production
        configure_backup_cron
        configure_logrotate
        exit 0
    fi

    check_prerequisites
    echo ""
    install_base_dependencies
    echo ""
    prepare_system
    echo ""
    install_docker
    echo ""
    clean_existing
    clone_repo
    echo ""
    generate_env
    echo ""
    configure_firewall
    echo ""
    configure_fail2ban
    echo ""
    setup_https_automatic
    echo ""
    deploy_services
    echo ""
    wait_for_env 600 || true
    echo ""
    prepare_environment
    echo ""
    post_deploy
    echo ""
    apply_v3_improvements
    echo ""
    configure_backup_cron
    configure_logrotate
    echo ""
    show_result
}

main "$@"
