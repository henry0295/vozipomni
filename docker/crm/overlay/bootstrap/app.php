<?php

use Illuminate\Foundation\Application;
use Illuminate\Foundation\Configuration\Exceptions;
use Illuminate\Foundation\Configuration\Middleware;

return Application::configure(basePath: dirname(__DIR__))
    ->withRouting(
        web: __DIR__.'/../routes/web.php',
        commands: __DIR__.'/../routes/console.php',
        health: '/up',
    )
    ->withMiddleware(function (Middleware $middleware) {
        // Detrás del nginx de VozipCX (HTTPS terminado en nginx)
        $middleware->trustProxies(at: '*');
        // Sin sesión → login de VozipCX (login único)
        $middleware->redirectGuestsTo(fn () => config('vozipcx.login_url'));
    })
    ->withExceptions(function (Exceptions $exceptions) {
        //
    })->create();
