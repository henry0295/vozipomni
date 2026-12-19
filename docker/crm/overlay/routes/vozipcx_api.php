<?php

use App\Http\Controllers\VozipcxApiController;
use Illuminate\Support\Facades\Route;

// Uso interno: solo VozipCX (encabezado X-Vozipcx-Token)
Route::post('people/upsert', [VozipcxApiController::class, 'upsertPerson']);
Route::get('lookup', [VozipcxApiController::class, 'lookup']);
Route::post('activities', [VozipcxApiController::class, 'activity']);
Route::post('users/disable', [VozipcxApiController::class, 'disableUser']);
Route::get('health', fn () => response()->json(['ok' => true]));
