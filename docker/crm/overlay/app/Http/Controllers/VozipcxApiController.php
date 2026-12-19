<?php

namespace App\Http\Controllers;

use App\Models\User;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\DB;
use VentureDrake\LaravelCrm\Models\Organization;
use VentureDrake\LaravelCrm\Models\Person;
use VentureDrake\LaravelCrm\Models\Phone;

/**
 * API interna para VozipCX (la API oficial v2 no guarda teléfono/correo de las
 * personas ni registra actividades). VozipCX es la fuente de verdad de los
 * contactos: aquí se crean/actualizan copias y se registran llamadas y chats.
 */
class VozipcxApiController extends Controller
{
    /** Crea o actualiza la persona copia de un contacto de VozipCX. */
    public function upsertPerson(Request $request)
    {
        $data = $request->validate([
            'vozipcx_id' => 'required',
            'first_name' => 'nullable|string|max:255',
            'last_name' => 'nullable|string|max:255',
            'email' => 'nullable|string|max:255',
            'phones' => 'nullable|array|max:5',
            'phones.*' => 'nullable|string|max:40',
            'company' => 'nullable|string|max:255',
            'owner_email' => 'nullable|string|max:255',
        ]);

        $phones = array_values(array_filter(array_map(fn ($p) => trim((string) $p), $data['phones'] ?? [])));
        $person = $this->linked('contact', $data['vozipcx_id'], Person::class)
            ?? ($phones ? $this->personByPhone($phones[0]) : null);
        $owner = $this->user($data['owner_email'] ?? null) ?? $this->defaultOwner();

        $attrs = [
            'first_name' => $data['first_name'] ?: ($phones[0] ?? 'Contacto'),
            'last_name' => $data['last_name'] ?? '',
        ];
        if (! empty($data['company'])) {
            $org = Organization::firstOrCreate(['name' => $data['company']], ['user_owner_id' => $owner?->id]);
            $attrs['organization_id'] = $org->id;
        }

        DB::transaction(function () use (&$person, $attrs, $owner, $phones, $data) {
            if ($person) {
                $person->update($attrs);
            } else {
                $person = Person::create($attrs + ['user_owner_id' => $owner?->id]);
            }
            foreach ($phones as $i => $number) {
                $person->phones()->updateOrCreate(['number' => $number], ['type' => 'mobile', 'primary' => $i === 0]);
            }
            if (! empty($data['email'])) {
                $person->emails()->updateOrCreate(['address' => strtolower($data['email'])], ['type' => 'work', 'primary' => true]);
            }
            $this->link('contact', $data['vozipcx_id'], $person->id);
        });

        return response()->json(['id' => $person->external_id, 'url' => $this->personUrl($person)]);
    }

    /** Ficha del cliente para la consola del agente (por teléfono o id de VozipCX). */
    public function lookup(Request $request)
    {
        $person = $request->filled('vozipcx_id')
            ? $this->linked('contact', $request->query('vozipcx_id'), Person::class) : null;
        if (! $person && $request->filled('phone')) {
            $person = $this->personByPhone((string) $request->query('phone'));
        }
        if (! $person) {
            return response()->json(['found' => false]);
        }

        $deals = $person->deals()->latest()->limit(5)->get()->map(fn ($d) => [
            'id' => $d->external_id, 'title' => $d->title, 'code' => $d->deal_id ?? null,
            'closed' => ! empty($d->closed_at),
        ]);
        $leads = $person->leads()->latest()->limit(5)->get()->map(fn ($l) => [
            'id' => $l->external_id, 'title' => $l->title, 'code' => $l->lead_id ?? null,
        ]);

        return response()->json([
            'found' => true,
            'id' => $person->external_id,
            'name' => $person->name,
            'organization' => $person->organization?->name,
            'phones' => $person->phones()->pluck('number'),
            'emails' => $person->emails()->pluck('address'),
            'deals' => $deals,
            'leads' => $leads,
            'url' => $this->personUrl($person),
        ]);
    }

    /** Registra una llamada o un chat de VozipCX en la línea de tiempo de la persona. */
    public function activity(Request $request)
    {
        $data = $request->validate([
            'event_id' => 'required|string|max:100',
            'kind' => 'required|in:call,chat',
            'title' => 'required|string|max:255',
            'description' => 'nullable|string|max:20000',
            'started_at' => 'required|date',
            'ended_at' => 'nullable|date',
            'vozipcx_contact_id' => 'nullable',
            'phone' => 'nullable|string|max:40',
            'contact_name' => 'nullable|string|max:255',
            'agent_email' => 'nullable|string|max:255',
            'channel' => 'nullable|string|max:100',
        ]);

        if (DB::table('vozipcx_links')->where('kind', 'activity')->where('vozipcx_id', $data['event_id'])->exists()) {
            return response()->json(['ok' => true, 'duplicate' => true]);
        }

        $person = ! empty($data['vozipcx_contact_id'])
            ? $this->linked('contact', $data['vozipcx_contact_id'], Person::class) : null;
        if (! $person && ! empty($data['phone'])) {
            $person = $this->personByPhone($data['phone']);
        }
        $agent = $this->user($data['agent_email'] ?? null) ?? $this->defaultOwner();
        if (! $person) {
            if (empty($data['phone'])) {
                return response()->json(['ok' => false, 'message' => 'Sin persona ni teléfono'], 422);
            }
            $person = Person::create(['first_name' => $data['contact_name'] ?: $data['phone'], 'last_name' => '',
                                      'user_owner_id' => $agent?->id]);
            $person->phones()->create(['number' => $data['phone'], 'type' => 'mobile', 'primary' => true]);
            if (! empty($data['vozipcx_contact_id'])) {
                $this->link('contact', $data['vozipcx_contact_id'], $person->id);
            }
        }

        DB::transaction(function () use ($person, $agent, $data) {
            $call = $person->calls()->create([
                'name' => $data['title'],
                'description' => $data['description'] ?? '',
                'start_at' => $data['started_at'],
                'finish_at' => $data['ended_at'] ?? $data['started_at'],
                'location' => $data['channel'] ?? ($data['kind'] === 'chat' ? 'Chat' : 'Teléfono'),
                'user_owner_id' => $agent?->id,
                'user_assigned_id' => $agent?->id,
            ]);
            $person->activities()->create([
                'causeable_type' => $agent ? $agent->getMorphClass() : null,
                'causeable_id' => $agent?->id,
                'timelineable_type' => $person->getMorphClass(),
                'timelineable_id' => $person->id,
                'recordable_type' => $call->getMorphClass(),
                'recordable_id' => $call->id,
            ]);
            $this->link('activity', $data['event_id'], $call->id);
        });

        return response()->json(['ok' => true, 'person' => $person->external_id, 'url' => $this->personUrl($person)]);
    }

    /** Usuario desactivado en VozipCX: sin acceso al CRM y sin sesiones abiertas. */
    public function disableUser(Request $request)
    {
        $email = strtolower(trim((string) $request->input('email')));
        $user = $email ? User::where('email', $email)->first() : null;
        if ($user) {
            $user->forceFill(['crm_access' => false])->save();
            DB::table('sessions')->where('user_id', $user->id)->delete();
        }

        return response()->json(['ok' => true, 'found' => (bool) $user]);
    }

    // ── utilidades ──────────────────────────────────────────────────────────

    private function personByPhone(string $phone): ?Person
    {
        $digits = preg_replace('/\D/', '', $phone);
        if (strlen($digits) < 7) {
            return null;
        }
        $tail = substr($digits, -10);
        $match = Phone::where('phoneable_type', (new Person)->getMorphClass())
            ->where(function ($q) use ($tail, $phone) {
                $q->where('number', 'like', '%'.$tail)->orWhere('number', $phone);
            })
            ->latest()->first();

        return $match?->phoneable;
    }

    private function linked(string $kind, $vozipcxId, string $class)
    {
        $id = DB::table('vozipcx_links')->where('kind', $kind)->where('vozipcx_id', (string) $vozipcxId)->value('crm_id');

        return $id ? $class::find($id) : null;
    }

    private function link(string $kind, $vozipcxId, int $crmId): void
    {
        DB::table('vozipcx_links')->updateOrInsert(
            ['kind' => $kind, 'vozipcx_id' => (string) $vozipcxId],
            ['crm_id' => $crmId, 'updated_at' => now(), 'created_at' => now()]
        );
    }

    private function user(?string $email): ?User
    {
        $email = strtolower(trim((string) $email));

        return $email ? User::where('email', $email)->where('crm_access', true)->first() : null;
    }

    private function defaultOwner(): ?User
    {
        return User::where('crm_access', true)->orderBy('id')->first();
    }

    private function personUrl(Person $person): string
    {
        try {
            return route('laravel-crm.people.show', $person);
        } catch (\Throwable $e) {
            return url('/crm/people/'.$person->external_id);
        }
    }
}
