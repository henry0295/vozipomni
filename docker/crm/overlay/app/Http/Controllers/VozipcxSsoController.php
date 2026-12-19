<?php

namespace App\Http\Controllers;

use App\Models\User;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\Auth;
use Illuminate\Support\Facades\Cache;
use Illuminate\Support\Facades\Hash;
use Illuminate\Support\Str;
use Spatie\Permission\Models\Permission;
use Spatie\Permission\Models\Role;

/**
 * Login único: VozipCX firma un pase (JWT HS256, 60 s, un solo uso) con los datos
 * del usuario; aquí se valida, se crea o actualiza el usuario del CRM con el rol
 * equivalente y se abre la sesión.
 */
class VozipcxSsoController extends Controller
{
    public function login(Request $request)
    {
        $claims = $this->verify((string) $request->query('token', ''));
        if (! $claims) {
            abort(403, 'Pase de acceso inválido o vencido. Vuelva a entrar desde VozipCX.');
        }

        $email = strtolower(trim($claims['email'] ?? '')) ?: ($claims['username'].'@vozipcx.local');
        $user = User::where('email', $email)->first() ?? new User(['email' => $email]);
        $user->name = $claims['name'] ?: $claims['username'];
        if (! $user->exists) {
            $user->password = Hash::make(Str::random(48));
        }
        $user->crm_access = true;
        $user->save();

        $roleName = config('vozipcx.roles.'.($claims['role'] ?? 'agent'), 'Employee');
        $role = $this->role($roleName);
        if ($role) {
            $user->syncRoles([$role]);
        }

        Auth::login($user);
        $request->session()->regenerate();

        $next = (string) ($claims['next'] ?? '');

        return redirect(str_starts_with($next, '/crm') ? $next : '/crm');
    }

    public function logout(Request $request)
    {
        Auth::logout();
        $request->session()->invalidate();
        $request->session()->regenerateToken();

        return redirect('/');
    }

    private function role(string $name): ?Role
    {
        $role = Role::where('name', $name)->first();
        if (! $role && $name === 'Solo lectura') {
            // Rol de solo lectura para analistas: todos los permisos «view crm ...»
            $role = Role::create(['name' => $name, 'guard_name' => 'web', 'crm_role' => 1]);
            $role->syncPermissions(Permission::where('name', 'like', 'view crm %')->get());
        }

        return $role;
    }

    private function verify(string $token): ?array
    {
        $secret = (string) config('vozipcx.sso_secret');
        $parts = explode('.', $token);
        if ($secret === '' || count($parts) !== 3) {
            return null;
        }
        [$h, $p, $s] = $parts;
        $expected = rtrim(strtr(base64_encode(hash_hmac('sha256', "$h.$p", $secret, true)), '+/', '-_'), '=');
        if (! hash_equals($expected, $s)) {
            return null;
        }
        $header = json_decode($this->b64($h), true);
        $claims = json_decode($this->b64($p), true);
        if (($header['alg'] ?? '') !== 'HS256' || ! is_array($claims)) {
            return null;
        }
        if (($claims['aud'] ?? '') !== 'vozipcx-crm' || ($claims['exp'] ?? 0) < time() || empty($claims['username'])) {
            return null;
        }
        // Un solo uso
        if (empty($claims['jti']) || ! Cache::add('vozipcx_sso_'.$claims['jti'], 1, 300)) {
            return null;
        }

        return $claims;
    }

    private function b64(string $v): string
    {
        return (string) base64_decode(strtr($v, '-_', '+/').str_repeat('=', (4 - strlen($v) % 4) % 4));
    }
}
