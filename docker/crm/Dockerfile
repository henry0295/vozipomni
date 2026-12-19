# CRM integrado (Laravel CRM 2.x, MIT) — https://laravelcrm.com
# Aplicación Laravel mínima + paquete venturedrake/laravel-crm + módulo VozipCX
# (overlay/): login único desde VozipCX y API de integración (personas con
# teléfono/correo, búsqueda por teléfono, registro de llamadas y chats).
#
# Se publica detrás del nginx de VozipCX en https://<servidor>/crm
FROM serversideup/php:8.3-fpm-nginx

USER root
RUN install-php-extensions intl gd bcmath zip pdo_mysql exif

ARG LARAVEL_VERSION=^12.0
ARG LARAVEL_CRM_VERSION=^2.7
WORKDIR /var/www/html

RUN rm -rf /var/www/html/* \
 && composer create-project --no-interaction --prefer-dist --no-scripts "laravel/laravel:${LARAVEL_VERSION}" /var/www/html \
 && composer require --no-interaction --no-scripts "venturedrake/laravel-crm:${LARAVEL_CRM_VERSION}" laravel/sanctum

# Módulo VozipCX (modelo User con los traits del CRM, SSO, API de integración)
COPY overlay/ /var/www/html/

RUN cp .env.example .env \
 && composer dump-autoload --optimize --no-interaction \
 && php artisan package:discover --ansi \
 && chown -R www-data:www-data /var/www/html

# Arranque: espera la BD, instala el CRM la primera vez y aplica migraciones
COPY --chmod=755 entrypoint.sh /etc/entrypoint.d/60-vozipcx-crm.sh

USER www-data
ENV NGINX_WEBROOT=/var/www/html/public \
    PHP_OPCACHE_ENABLE=1 \
    LARAVEL_CRM_ROUTE_PREFIX=crm
EXPOSE 8080
