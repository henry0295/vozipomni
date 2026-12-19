#!/bin/sh
# Se ejecuta en cada arranque del contenedor (serversideup /etc/entrypoint.d/).
# - Espera a MariaDB
# - Primera vez: instala Laravel CRM (migraciones, semillas, roles y permisos)
# - Siempre: migraciones pendientes (incluidas las del módulo VozipCX) y laravelcrm:update
set -e
cd /var/www/html

MARK=storage/.vozipcx_crm_installed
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

if [ ! -f "$MARK" ]; then
    echo "[crm] Primera instalación de Laravel CRM..."
    # El instalador pregunta por el usuario dueño: sin terminal toma los valores por
    # defecto. Si no termina, se aplica la instalación equivalente paso a paso.
    if ! timeout 900 php artisan laravelcrm:install \
            --modules=leads,deals,quotes,orders,invoices,deliveries,purchase-orders \
            --no-interaction < /dev/null; then
        echo "[crm] El instalador no terminó: instalación manual"
        php artisan vendor:publish --provider="Spatie\\Permission\\PermissionServiceProvider" --no-interaction || true
        php artisan vendor:publish --provider="VentureDrake\\LaravelCrm\\LaravelCrmServiceProvider" --no-interaction || true
        php artisan migrate --force --no-interaction
        php artisan db:seed --class="VentureDrake\\LaravelCrm\\Database\\Seeders\\LaravelCrmTablesSeeder" --force --no-interaction || true
    fi
    touch "$MARK"
fi

php artisan migrate --force --no-interaction
php artisan laravelcrm:update --no-interaction < /dev/null || true
php artisan laravelcrm:upgrade --no-interaction < /dev/null || true
php artisan storage:link --no-interaction 2>/dev/null || true
echo "[crm] Listo en ${APP_URL}/crm"
