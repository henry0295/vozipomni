#!/bin/bash
# Respaldo de VozipCX: base de datos, grabaciones, media y configuración.
#
# Uso:  sudo bash /opt/vozipomni/backup-production.sh
# deploy.sh lo programa a diario en /etc/cron.d/vozipomni-backup (03:30).
#
# Variables opcionales (en /opt/vozipomni/.env o en el entorno):
#   BACKUP_DIR             Carpeta local (default /var/backups/vozipomni)
#   BACKUP_RETENTION_DAYS  Días que se conservan los respaldos locales (default 14)
#   BACKUP_REMOTE          Destino remoto opcional:
#                            rsync:  usuario@host:/ruta   (requiere clave SSH)
#                            S3:     s3://bucket/ruta     (requiere aws cli configurado)
#                            rclone: rclone:remoto:ruta   (Google Drive, OneDrive, B2, SFTP...;
#                                    configure antes con: rclone config)
#   BACKUP_PASSPHRASE      Si se define, la copia de .env se cifra con openssl (AES-256)
#
# El .env contiene FIELD_ENCRYPTION_KEY: sin él no se pueden descifrar las claves
# SIP guardadas. Guarde los respaldos en un lugar seguro.
set -Eeuo pipefail

INSTALL_DIR="${INSTALL_DIR:-/opt/vozipomni}"
COMPOSE_FILE="$INSTALL_DIR/docker-compose.prod.yml"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"

env_value() { grep "^$1=" "$INSTALL_DIR/.env" 2>/dev/null | tail -1 | cut -d= -f2- || true; }

BACKUP_DIR="${BACKUP_DIR:-$(env_value BACKUP_DIR)}";               BACKUP_DIR="${BACKUP_DIR:-/var/backups/vozipomni}"
RETENTION="${BACKUP_RETENTION_DAYS:-$(env_value BACKUP_RETENTION_DAYS)}"; RETENTION="${RETENTION:-14}"
REMOTE="${BACKUP_REMOTE:-$(env_value BACKUP_REMOTE)}"
PASSPHRASE="${BACKUP_PASSPHRASE:-$(env_value BACKUP_PASSPHRASE)}"
DB_USER="$(env_value POSTGRES_USER)"; DB_USER="${DB_USER:-vozipomni_user}"
DB_NAME="$(env_value POSTGRES_DB)";   DB_NAME="${DB_NAME:-vozipomni}"

log() { echo "[$(date '+%F %T')] $*"; }

# Alerta en Ajustes > Alertas (correo/webhook) a través del backend
notify() {
    local level="$1" title="$2" msg="$3"
    docker compose -f "$COMPOSE_FILE" exec -T backend \
        python manage.py send_alert --key "backup-$level" --level "$level" --title "$title" --message "$msg" \
        >/dev/null 2>&1 || true
}
WARNINGS=()
warn() { log "AVISO: $*"; WARNINGS+=("$*"); }
on_backup_error() {
    local line="$1"
    log "ERROR: el respaldo falló en la línea $line"
    notify critical "Respaldo fallido" "El respaldo diario de VozipCX falló (línea $line de backup-production.sh). Revise /var/log/vozipomni-backup.log"
}
trap 'on_backup_error $LINENO' ERR

DEST="$BACKUP_DIR/$STAMP"
mkdir -p "$DEST"
chmod 700 "$BACKUP_DIR" "$DEST"
cd "$INSTALL_DIR"

# Nombre real de un volumen del proyecto (vozipomni_<nombre>)
volume_path() {
    local v
    for v in "vozipomni_$1" "$1"; do
        docker volume inspect -f '{{.Mountpoint}}' "$v" 2>/dev/null && return 0
    done
    return 1
}

# 1. Base de datos
log "Respaldando PostgreSQL ($DB_NAME)..."
docker compose -f "$COMPOSE_FILE" exec -T postgres pg_dump -U "$DB_USER" -d "$DB_NAME" --format=custom \
    > "$DEST/postgres.dump"

# 2. Volúmenes con datos: grabaciones reales de Asterisk (spool), grabaciones
#    procesadas, media (adjuntos) y configuración dinámica de Asterisk
for vol in asterisk_spool recordings_volume media_volume private_volume asterisk_configs; do
    if path="$(volume_path "$vol")"; then
        log "Respaldando volumen $vol..."
        tar --create --gzip --file "$DEST/$vol.tar.gz" -C "$path" . 2>/dev/null \
            || warn "no se pudo empaquetar $vol"
    fi
done
# Audios propios de IVR (sounds/custom) y música en espera: viven en asterisk_lib,
# junto a las locuciones del sistema (que no hace falta respaldar)
if path="$(volume_path asterisk_lib)"; then
    parts=()
    for sub in sounds/custom moh; do [ -d "$path/$sub" ] && parts+=("$sub"); done
    if [ ${#parts[@]} -gt 0 ]; then
        log "Respaldando audios propios (${parts[*]})..."
        tar --create --gzip --file "$DEST/asterisk_audios.tar.gz" -C "$path" "${parts[@]}" 2>/dev/null \
            || warn "no se pudieron empaquetar los audios de Asterisk"
    fi
fi

# 3. Configuración: .env (cifrado si hay BACKUP_PASSPHRASE), credenciales y certificados
if [ -n "$PASSPHRASE" ]; then
    export PASSPHRASE_ENV="$PASSPHRASE"
    tar --create --gzip -C "$INSTALL_DIR" .env backend/.env credentials.txt docker/nginx/ssl 2>/dev/null \
        | openssl enc -aes-256-cbc -pbkdf2 -salt -pass env:PASSPHRASE_ENV -out "$DEST/config.tar.gz.enc" \
        || warn "no se pudo cifrar la configuración"
    unset PASSPHRASE_ENV
    # Descifrar: openssl enc -d -aes-256-cbc -pbkdf2 -in config.tar.gz.enc | tar xz
else
    tar --create --gzip --file "$DEST/config.tar.gz" -C "$INSTALL_DIR" .env backend/.env credentials.txt docker/nginx/ssl 2>/dev/null \
        || warn "configuración respaldada parcialmente"
fi
chmod 600 "$DEST"/* 2>/dev/null || true

# 4. Copia remota opcional
if [ -n "$REMOTE" ]; then
    case "$REMOTE" in
        s3://*)
            if command -v aws >/dev/null 2>&1; then
                log "Copiando a $REMOTE/$STAMP ..."
                aws s3 cp --recursive --only-show-errors "$DEST" "$REMOTE/$STAMP" || warn "falló la copia a S3 ($REMOTE)"
            else
                warn "BACKUP_REMOTE es S3 pero aws cli no está instalado"
            fi ;;
        rclone:*)
            if command -v rclone >/dev/null 2>&1; then
                log "Copiando a ${REMOTE#rclone:}/$STAMP ..."
                rclone copy --quiet "$DEST" "${REMOTE#rclone:}/$STAMP" || warn "falló la copia rclone (${REMOTE#rclone:})"
                # Retención remota igual a la local
                rclone delete --quiet --min-age "${RETENTION}d" "${REMOTE#rclone:}" 2>/dev/null || true
                rclone rmdirs --quiet --leave-root "${REMOTE#rclone:}" 2>/dev/null || true
            else
                warn "BACKUP_REMOTE usa rclone pero rclone no está instalado (dnf install -y rclone)"
            fi ;;
        *)
            if command -v rsync >/dev/null 2>&1; then
                log "Copiando a $REMOTE ..."
                rsync -a "$DEST" "$REMOTE/" || warn "falló la copia rsync ($REMOTE)"
            else
                warn "rsync no está instalado"
            fi ;;
    esac
fi

# 5. Retención local
find "$BACKUP_DIR" -mindepth 1 -maxdepth 1 -type d -mtime +"$RETENTION" -exec rm -rf {} + 2>/dev/null || true

log "Respaldo completo en $DEST (retención local: $RETENTION días)"
du -sh "$DEST" 2>/dev/null || true
if [ -z "$REMOTE" ]; then
    warn "sin BACKUP_REMOTE: el respaldo solo está en este servidor (si falla el disco se pierde)"
fi
if [ ${#WARNINGS[@]} -gt 0 ]; then
    notify warning "Respaldo con avisos" "$(printf '%s; ' "${WARNINGS[@]}")"
fi
