<?php

use App\Http\Controllers\VozipcxSsoController;
use Illuminate\Support\Facades\Route;

// Pase firmado emitido por VozipCX (/api/crm/sso/)
Route::get('crm/vozipcx/sso', [VozipcxSsoController::class, 'login'])->name('vozipcx.sso');

// Estas rutas reemplazan a las del paquete con la MISMA URI; deben conservar su
// nombre (laravel-crm.login / laravel-crm.logout) porque las vistas del CRM las usan.

// El login propio del CRM se reemplaza por el de VozipCX
Route::get('crm/login', fn () => redirect(config('vozipcx.login_url')))->name('laravel-crm.login');

// Cerrar sesión en el CRM → volver a VozipCX
Route::post('crm/logout', [VozipcxSsoController::class, 'logout'])->name('laravel-crm.logout');
