<?php

return [
    // Secreto compartido con VozipCX para firmar el pase de login único (HS256)
    'sso_secret' => env('VOZIPCX_SSO_SECRET', ''),
    // Token que VozipCX envía en X-Vozipcx-Token al llamar a /crm/api/vozipcx/*
    'api_token' => env('VOZIPCX_API_TOKEN', ''),
    // Login de VozipCX (si alguien entra a /crm sin sesión)
    'login_url' => env('VOZIPCX_SSO_URL', '/api/crm/sso/'),
    // Rol de VozipCX → rol del CRM
    'roles' => [
        'admin' => 'Admin',
        'supervisor' => 'Manager',
        'analyst' => 'Solo lectura',
        'agent' => 'Employee',
    ],
];
