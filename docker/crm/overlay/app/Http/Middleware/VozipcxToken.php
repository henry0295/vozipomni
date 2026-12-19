<?php

namespace App\Http\Middleware;

use Closure;
use Illuminate\Http\Request;

class VozipcxToken
{
    public function handle(Request $request, Closure $next)
    {
        $expected = (string) config('vozipcx.api_token');
        $given = (string) $request->header('X-Vozipcx-Token', '');
        if ($expected === '' || ! hash_equals($expected, $given)) {
            return response()->json(['message' => 'No autorizado'], 401);
        }

        return $next($request);
    }
}
