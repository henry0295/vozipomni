#!/bin/sh
# Se ejecuta en cada arranque del contenedor (serversideup /etc/entrypoint.d/).
#
# No se usa `laravelcrm:install`: con APP_ENV=production el instalador omite la
# publicación y las migraciones. Se hacen aquí los mismos pasos, idempotentes:
#   1. Publicar config, migraciones (con su orden fijo 2024_01_01_0000NN) y assets
#   2. Dejar UNA sola migración de tablas de permisos: la del CRM (orden 1). Una
#      publicada aparte por Spatie lleva la fecha de hoy y se ejecutaría DESPUÉS de
#      las que modifican la tabla roles → "Table 'roles' doesn't exist".
#   3. migrate, semillas (roles, permisos, etapas) la primera vez y laravelcrm:update
set -e
cd /var/www/html

MARK=storage/.vozipcx_crm_seeded
mkdir -p storage/app/public storage/framework/cache storage/framework/sessions storage/framework/views storage/logs

echo "[crm] Esperando la base de datos ${DB_HOST}:${DB_PORT:-3306}..."
i=0
until php -r 'try { new PDO("mysql:host=".getenv("DB_HOST").";port=".(getenv("DB_PORT") ?: 3306).";dbname=".getenv("DB_DATABASE"), getenv("DB_USERNAME"), getenv("DB_PASSWORD")); exit(0); } catch (Exception $e) { exit(1); }'; do
    i=$((i + 1))
    if [ "$i" -ge 60 ]; then
        echo "[crm] ERROR: la base de datos no responde"; exit 1
    fi
    sleep 3
done

PROVIDER='VentureDrake\LaravelCrm\LaravelCrmServiceProvider'
php artisan config:clear --no-interaction >/dev/null 2>&1 || true
[ -f config/laravel-crm.php ] || php artisan vendor:publish --provider="$PROVIDER" --tag=config --no-interaction
php artisan vendor:publish --provider="$PROVIDER" --tag=migrations --no-interaction
php artisan vendor:publish --provider="$PROVIDER" --tag=assets --force --no-interaction

# Una sola migración de permisos, la del CRM con orden 1
for f in database/migrations/*_create_permission_tables.php; do
    [ -e "$f" ] || continue
    case "$(basename "$f")" in
        2024_01_01_000001_create_permission_tables.php) ;;
        *) echo "[crm] Quitando migración de permisos fuera de orden: $(basename "$f")"; rm -f "$f" ;;
    esac
done
if [ ! -f database/migrations/2024_01_01_000001_create_permission_tables.php ]; then
    # El publicador reutilizó otro nombre: volver a publicar tras borrar el duplicado
    php artisan vendor:publish --provider="$PROVIDER" --tag=migrations --no-interaction
fi
ls database/migrations/*_create_permission_tables.php 2>/dev/null | sed 's/^/[crm] Permisos: /'

php artisan migrate --force --no-interaction

if [ ! -f "$MARK" ]; then
    echo "[crm] Datos iniciales (roles, permisos, etapas, orígenes de leads)..."
    php artisan db:seed --class='VentureDrake\LaravelCrm\Database\Seeders\LaravelCrmTablesSeeder' --force --no-interaction
    php artisan laravelcrm:lead-sources --no-interaction < /dev/null || true
    touch "$MARK"
fi

php artisan laravelcrm:update --no-interaction < /dev/null || true
php artisan laravelcrm:upgrade --no-interaction < /dev/null || true
php artisan storage:link --no-interaction 2>/dev/null || true
echo "[crm] Listo en ${APP_URL}/crm"
