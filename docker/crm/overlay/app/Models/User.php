<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Factories\HasFactory;
use Illuminate\Foundation\Auth\User as Authenticatable;
use Illuminate\Notifications\Notifiable;
use Laravel\Sanctum\HasApiTokens;
use Spatie\Permission\Traits\HasRoles;
use VentureDrake\LaravelCrm\Traits\HasCrmAccess;
use VentureDrake\LaravelCrm\Traits\HasCrmTeams;

/**
 * Usuario del CRM. Se crea y actualiza desde VozipCX (login único); la
 * contraseña local es aleatoria y no se usa.
 */
class User extends Authenticatable
{
    use HasApiTokens, HasCrmAccess, HasCrmTeams, HasFactory, HasRoles, Notifiable;

    protected $guarded = ['id'];

    protected $hidden = ['password', 'remember_token'];

    protected function casts(): array
    {
        return [
            'email_verified_at' => 'datetime',
            'password' => 'hashed',
            'crm_access' => 'boolean',
        ];
    }
}
