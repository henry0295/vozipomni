<?php

use App\Http\Controllers\VozipcxSsoController;
use Illuminate\Support\Facades\Route;

// Pase firmado emitido por VozipCX (/api/crm/sso/)
Route::get('crm/vozipcx/sso', [VozipcxSsoController::class, 'login']);

// El login propio del CRM se reemplaza por el de VozipCX
Route::get('crm/login', fn () => redirect(config('vozipcx.login_url')));

// Cerrar sesión en el CRM → volver a VozipCX
Route::post('crm/logout', [VozipcxSsoController::class, 'logout']);
