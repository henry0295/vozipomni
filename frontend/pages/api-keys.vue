<template>
  <div class="space-y-6">
    <div class="flex items-end justify-between">
      <div>
        <h1 class="text-3xl font-bold text-gray-900">Claves de API</h1>
        <p class="text-gray-600 mt-1">Para integrar un CRM u otro sistema con la API de VozipCX.</p>
      </div>
      <UButton icon="i-heroicons-plus" @click="openCreate">Nueva clave</UButton>
    </div>

    <UCard>
      <p class="text-sm text-gray-600 mb-3">
        Uso: <code class="bg-gray-100 px-1 rounded">curl -H "X-API-Key: vzk_..." {{ origin }}/api/contacts/</code>.
        La clave tiene los permisos del usuario con el que actúa. Documentación de la API: <code>/api/docs/</code> (administradores).
      </p>
      <table class="w-full text-sm">
        <thead class="text-gray-500">
          <tr>
            <th class="text-left py-2">Nombre</th><th class="text-left">Clave</th><th class="text-left">Actúa como</th>
            <th class="text-left">Alcance</th><th class="text-left">IPs</th><th class="text-left">Vence</th>
            <th class="text-left">Último uso</th><th class="text-left">Estado</th><th />
          </tr>
        </thead>
        <tbody>
          <tr v-for="k in keys" :key="k.id" class="border-t">
            <td class="py-2 font-medium">{{ k.name }}</td>
            <td class="font-mono text-xs">vzk_{{ k.prefix }}_…</td>
            <td>{{ k.user_name }} <span class="text-gray-400">({{ k.user_role }})</span></td>
            <td>{{ k.scope === 'write' ? 'Lectura y escritura' : 'Solo lectura' }}</td>
            <td class="text-xs">{{ k.allowed_ips || 'Cualquiera' }}</td>
            <td class="text-xs">{{ k.expires_at ? fmt(k.expires_at) : 'Nunca' }}</td>
            <td class="text-xs">{{ k.last_used_at ? `${fmt(k.last_used_at)} · ${k.last_used_ip || ''}` : '—' }}</td>
            <td><UBadge :color="k.is_active ? 'green' : 'gray'" variant="subtle">{{ k.is_active ? 'Activa' : 'Revocada' }}</UBadge></td>
            <td class="text-right">
              <UButton v-if="k.is_active" size="xs" color="red" variant="ghost" @click="revoke(k)">Revocar</UButton>
              <UButton v-else size="xs" color="gray" variant="ghost" icon="i-heroicons-trash" @click="remove(k)" />
            </td>
          </tr>
          <tr v-if="!keys.length"><td colspan="9" class="py-4 text-center text-gray-400">No hay claves de API</td></tr>
        </tbody>
      </table>
    </UCard>

    <UModal v-model="createOpen">
      <UCard>
        <template #header><h3 class="text-lg font-semibold">{{ created ? 'Clave creada' : 'Nueva clave de API' }}</h3></template>
        <div v-if="created" class="space-y-3">
          <UAlert color="orange" variant="soft" icon="i-heroicons-exclamation-triangle"
                  description="Copie la clave ahora: no se volverá a mostrar. Guárdela en el gestor de secretos del sistema que se integra." />
          <div class="flex gap-2">
            <UInput :model-value="created.key" readonly class="flex-1 font-mono" />
            <UButton icon="i-heroicons-clipboard" @click="copy(created.key)">Copiar</UButton>
          </div>
        </div>
        <div v-else class="space-y-4">
          <UFormGroup label="Nombre / sistema" required><UInput v-model="form.name" placeholder="CRM Salesforce" /></UFormGroup>
          <UFormGroup label="Actúa como (usuario)" required help="Se recomienda un usuario dedicado con el rol mínimo necesario">
            <USelectMenu v-model="form.user" :options="userOptions" value-attribute="value" option-attribute="label" searchable />
          </UFormGroup>
          <UFormGroup label="Alcance">
            <USelect v-model="form.scope" :options="[{ label: 'Solo lectura', value: 'read' }, { label: 'Lectura y escritura', value: 'write' }]" />
          </UFormGroup>
          <UFormGroup label="IPs o redes permitidas" help="Separadas por coma. Vacío = cualquiera (no recomendado)">
            <UInput v-model="form.allowed_ips" placeholder="200.1.2.3, 10.0.0.0/8" />
          </UFormGroup>
          <UFormGroup label="Vence" help="Opcional"><UInput v-model="form.expires_at" type="date" /></UFormGroup>
        </div>
        <template #footer>
          <div class="flex justify-end gap-2">
            <UButton color="gray" @click="createOpen = false">{{ created ? 'Cerrar' : 'Cancelar' }}</UButton>
            <UButton v-if="!created" :loading="saving" :disabled="!form.name || !form.user" @click="create">Crear</UButton>
          </div>
        </template>
      </UCard>
    </UModal>
  </div>
</template>

<script setup lang="ts">
definePageMeta({ middleware: ['auth'] })

const http = useHttp()
const toast = useToast()
const keys = ref<any[]>([])
const userOptions = ref<{ label: string; value: number }[]>([])
const createOpen = ref(false)
const created = ref<any>(null)
const saving = ref(false)
const origin = computed(() => (process.client ? location.origin : ''))
const form = reactive<any>({ name: '', user: null, scope: 'read', allowed_ips: '', expires_at: '' })

const fmt = (d: string) => new Date(d).toLocaleString('es-CO')

const load = async () => {
  try { keys.value = http.results(await http.get('/api-keys/')) } catch { keys.value = [] }
}
const loadUsers = async () => {
  try {
    const list = http.results(await http.get('/users/', { page_size: 500 }))
    userOptions.value = list.filter((u: any) => u.is_active !== false)
      .map((u: any) => ({ label: `${u.username} (${u.role || ''})`, value: u.id }))
  } catch { userOptions.value = [] }
}

const openCreate = () => {
  created.value = null
  Object.assign(form, { name: '', user: null, scope: 'read', allowed_ips: '', expires_at: '' })
  createOpen.value = true
}

const create = async () => {
  saving.value = true
  try {
    const body = { ...form, expires_at: form.expires_at ? `${form.expires_at}T23:59:59` : null }
    created.value = await http.post('/api-keys/', body)
    load()
  } catch (err) {
    toast.add({ title: 'No se pudo crear', description: http.errorMessage(err), color: 'red' })
  } finally {
    saving.value = false
  }
}

const revoke = async (k: any) => {
  if (!confirm(`¿Revocar la clave "${k.name}"? Las integraciones que la usan dejarán de funcionar.`)) return
  await http.post(`/api-keys/${k.id}/revoke/`)
  load()
}
const remove = async (k: any) => {
  if (!confirm('¿Eliminar definitivamente la clave revocada?')) return
  await http.del(`/api-keys/${k.id}/`)
  load()
}
const copy = async (text: string) => {
  try { await navigator.clipboard.writeText(text); toast.add({ title: 'Copiada', color: 'green' }) } catch { /* sin portapapeles */ }
}

onMounted(() => { load(); loadUsers() })
</script>
