<?php

namespace App\Providers;

use App\Http\Middleware\VozipcxToken;
use Illuminate\Support\Facades\Route;
use Illuminate\Support\Facades\URL;
use Illuminate\Support\ServiceProvider;

class VozipcxServiceProvider extends ServiceProvider
{
    public function register(): void
    {
        // Algunos modelos del paquete referencian App\User (estructura de Laravel < 8)
        if (! class_exists('App\\User', false)) {
            class_alias(\App\Models\User::class, 'App\\User');
        }
    }

    public function boot(): void
    {
        if (str_starts_with((string) config('app.url'), 'https://')) {
            URL::forceScheme('https');
        }

        // Después de las rutas del paquete: así /crm/login (mismo URI) queda reemplazado
        $this->app->booted(function () {
            Route::middleware('web')->group(base_path('routes/vozipcx_web.php'));
            Route::middleware([VozipcxToken::class])
                ->prefix('crm/api/vozipcx')
                ->group(base_path('routes/vozipcx_api.php'));
        });
    }
}
