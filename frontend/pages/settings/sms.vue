<template>
  <div class="space-y-6">
    <div class="flex items-end justify-between">
      <div>
        <h1 class="text-3xl font-bold text-gray-900">SMS</h1>
        <p class="text-gray-600 mt-1">
          Envío y recepción de SMS como canal de la bandeja omnicanal: Twilio, Infobip o cualquier proveedor con API HTTP.
        </p>
      </div>
      <UButton icon="i-heroicons-plus" @click="openForm()">Nueva cuenta SMS</UButton>
    </div>

    <UCard>
      <table class="w-full text-sm">
        <thead class="text-gray-500">
          <tr><th class="text-left py-2">Nombre</th><th class="text-left">Proveedor</th><th class="text-left">Remitente</th><th class="text-left">Conversaciones abiertas</th><th class="text-left">Estado</th><th /></tr>
        </thead>
        <tbody>
          <tr v-for="a in accounts" :key="a.id" class="border-t">
            <td class="py-2 font-medium">{{ a.name }}</td>
            <td>{{ providerLabel(a.provider_type) }}</td>
            <td class="font-mono text-xs">{{ a.sender }}</td>
            <td>{{ a.open_conversations }}</td>
            <td><UBadge :color="a.is_active ? 'green' : 'gray'" variant="subtle">{{ a.is_active ? 'Activa' : 'Inactiva' }}</UBadge></td>
            <td class="text-right whitespace-nowrap">
              <UButton size="xs" variant="ghost" icon="i-heroicons-paper-airplane" @click="openTest(a)">Probar</UButton>
              <UButton size="xs" variant="ghost" icon="i-heroicons-pencil" @click="openForm(a)" />
              <UButton size="xs" variant="ghost" color="red" icon="i-heroicons-trash" @click="remove(a)" />
            </td>
          </tr>
          <tr v-if="!accounts.length"><td colspan="6" class="py-4 text-center text-gray-400">No hay cuentas SMS</td></tr>
        </tbody>
      </table>
    </UCard>

    <!-- Formulario -->
    <UModal v-model="formOpen" :ui="{ width: 'sm:max-w-3xl' }">
      <UCard>
        <template #header><h3 class="text-lg font-semibold">{{ form.id ? 'Editar' : 'Nueva' }} cuenta SMS</h3></template>
        <div class="space-y-4 max-h-[70vh] overflow-y-auto pr-1">
          <div class="grid grid-cols-1 md:grid-cols-3 gap-4">
            <UFormGroup label="Nombre" required><UInput v-model="form.name" placeholder="SMS Servicio al cliente" /></UFormGroup>
            <UFormGroup label="Proveedor"><USelect v-model="form.provider_type" :options="providers" /></UFormGroup>
            <UFormGroup label="Indicativo por defecto" help="Se antepone a números de 10 dígitos">
              <UInput v-model="form.default_country_code" placeholder="57" />
            </UFormGroup>
            <UFormGroup label="Remitente" help="Número del proveedor o nombre alfanumérico"><UInput v-model="form.sender" /></UFormGroup>
            <UFormGroup v-if="form.provider_type === 'twilio'" label="Account SID" required><UInput v-model="form.account_id" /></UFormGroup>
            <UFormGroup :label="form.provider_type === 'twilio' ? 'Auth Token' : 'API key / token'"
                        :help="form.has_api_key ? 'Guardado (cifrado). Vacío = no cambiar' : ''">
              <UInput v-model="form.api_key" type="password" autocomplete="new-password" />
            </UFormGroup>
            <UFormGroup v-if="form.provider_type !== 'twilio'" :label="form.provider_type === 'infobip' ? 'URL base de Infobip' : 'URL de envío'"
                        class="md:col-span-3" :help="form.provider_type === 'generic' ? 'Puede usar {{to}}, {{to_local}}, {{text}} y {{sender}} en la URL (GET)' : 'Ej. https://xxxxx.api.infobip.com'">
              <UInput v-model="form.base_url" />
            </UFormGroup>
          </div>

          <div v-if="form.provider_type === 'generic'" class="border rounded-lg p-4 space-y-3">
            <h4 class="font-medium text-gray-800">Petición de envío</h4>
            <div class="grid grid-cols-1 md:grid-cols-3 gap-3">
              <UFormGroup label="Método"><USelect v-model="form.http_method" :options="['POST', 'GET', 'PUT']" /></UFormGroup>
              <UFormGroup label="Formato del cuerpo"><USelect v-model="form.http_content_type" :options="[{ label: 'JSON', value: 'json' }, { label: 'Formulario', value: 'form' }]" /></UFormGroup>
              <UFormGroup label="Ruta del id en la respuesta" help="Ej. data.id (opcional)"><UInput v-model="form.http_id_path" /></UFormGroup>
            </div>
            <UFormGroup label="Encabezados" help="Uno por línea. {{api_key}} se reemplaza por la clave guardada">
              <UTextarea v-model="form.http_headers" :rows="2" class="font-mono text-xs" placeholder="Authorization: Bearer {{api_key}}" />
            </UFormGroup>
            <UFormGroup label="Cuerpo" :help="form.http_content_type === 'form' ? 'campo=valor&campo2=valor2' : 'JSON con {{to}}, {{to_local}}, {{text}}, {{sender}}'">
              <UTextarea v-model="form.http_body_template" :rows="3" class="font-mono text-xs"
                         :placeholder='form.http_content_type === "form" ? "to={{to}}&message={{text}}" : "{\"to\": \"{{to}}\", \"text\": \"{{text}}\", \"from\": \"{{sender}}\"}"' />
            </UFormGroup>
            <h4 class="font-medium text-gray-800 pt-2">Mensajes entrantes (webhook)</h4>
            <div class="grid grid-cols-1 md:grid-cols-3 gap-3">
              <UFormGroup label="Campo del remitente"><UInput v-model="form.inbound_from_field" /></UFormGroup>
              <UFormGroup label="Campo del texto"><UInput v-model="form.inbound_text_field" /></UFormGroup>
              <UFormGroup label="Campo del id"><UInput v-model="form.inbound_id_field" /></UFormGroup>
            </div>
          </div>

          <UAlert v-if="form.webhook_url" color="sky" variant="subtle" icon="i-heroicons-link"
                  title="URL para mensajes entrantes"
                  :description="`Configure en el proveedor (SMS entrantes / webhook): ${form.webhook_url}`" />

          <div class="border rounded-lg p-4 space-y-3">
            <h4 class="font-medium text-gray-800">Atención</h4>
            <div class="grid grid-cols-1 md:grid-cols-2 gap-3">
              <UFormGroup label="Mensaje de bienvenida (opcional)"><UTextarea v-model="form.welcome_message" :rows="2" /></UFormGroup>
              <UFormGroup label="Mensaje fuera de horario (opcional)"><UTextarea v-model="form.after_hours_message" :rows="2" /></UFormGroup>
              <UFormGroup label="Máx. conversaciones por agente"><UInput v-model.number="form.max_chats_per_agent" type="number" min="1" /></UFormGroup>
            </div>
            <div class="flex gap-6">
              <UCheckbox v-model="form.auto_assign" label="Asignar automáticamente a un agente" />
              <UCheckbox v-model="form.is_active" label="Activa" />
            </div>
          </div>
        </div>
        <template #footer>
          <div class="flex justify-end gap-2">
            <UButton color="gray" @click="formOpen = false">Cancelar</UButton>
            <UButton :loading="saving" :disabled="!form.name" @click="save">Guardar</UButton>
          </div>
        </template>
      </UCard>
    </UModal>

    <!-- Prueba -->
    <UModal v-model="testOpen">
      <UCard>
        <template #header><h3 class="text-lg font-semibold">Enviar SMS de prueba</h3></template>
        <UFormGroup label="Número"><UInput v-model="testTo" placeholder="3001234567" /></UFormGroup>
        <p v-if="testResult" class="text-sm mt-3" :class="testResult.ok ? 'text-green-700' : 'text-red-600'">{{ testResult.detail }}</p>
        <template #footer>
          <div class="flex justify-end gap-2">
            <UButton color="gray" @click="testOpen = false">Cerrar</UButton>
            <UButton :loading="testing" :disabled="!testTo" @click="sendTest">Enviar</UButton>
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
const accounts = ref<any[]>([])
const providers = [
  { label: 'HTTP genérico (cualquier proveedor)', value: 'generic' },
  { label: 'Twilio', value: 'twilio' },
  { label: 'Infobip', value: 'infobip' },
]
const providerLabel = (v: string) => providers.find(p => p.value === v)?.label || v
const empty = () => ({
  id: null, name: '', provider_type: 'generic', sender: '', default_country_code: '57', account_id: '', api_key: '',
  has_api_key: false, base_url: '', http_method: 'POST', http_content_type: 'json', http_headers: '',
  http_body_template: '', http_id_path: '', inbound_from_field: 'from', inbound_text_field: 'text',
  inbound_id_field: 'id', welcome_message: '', after_hours_message: '', auto_assign: true, max_chats_per_agent: 5,
  is_active: true, webhook_url: '',
})
const form = ref<any>(empty())
const formOpen = ref(false)
const saving = ref(false)
const testOpen = ref(false)
const testing = ref(false)
const testTo = ref('')
const testAccount = ref<any>(null)
const testResult = ref<any>(null)

const load = async () => {
  try { accounts.value = http.results(await http.get('/messaging/sms/accounts/')) } catch { accounts.value = [] }
}
const openForm = (a?: any) => {
  form.value = a ? { ...empty(), ...a, api_key: '' } : empty()
  formOpen.value = true
}
const save = async () => {
  saving.value = true
  try {
    const body = { ...form.value }
    delete body.webhook_url
    delete body.has_api_key
    const saved: any = body.id
      ? await http.patch(`/messaging/sms/accounts/${body.id}/`, body)
      : await http.post('/messaging/sms/accounts/', body)
    form.value = { ...empty(), ...saved, api_key: '' }
    toast.add({ title: 'Cuenta guardada', description: 'Configure en el proveedor la URL de mensajes entrantes.', color: 'green' })
    load()
  } catch (err) {
    toast.add({ title: 'No se pudo guardar', description: http.errorMessage(err), color: 'red' })
  } finally {
    saving.value = false
  }
}
const remove = async (a: any) => {
  if (!confirm(`¿Eliminar la cuenta "${a.name}"? Si tiene conversaciones solo se desactiva.`)) return
  await http.del(`/messaging/sms/accounts/${a.id}/`)
  load()
}
const openTest = (a: any) => {
  testAccount.value = a
  testResult.value = null
  testOpen.value = true
}
const sendTest = async () => {
  testing.value = true
  try {
    testResult.value = await http.post(`/messaging/sms/accounts/${testAccount.value.id}/test/`, { to: testTo.value })
  } catch (err: any) {
    testResult.value = { ok: false, detail: err?.data?.detail || http.errorMessage(err) }
  } finally {
    testing.value = false
  }
}

onMounted(load)
</script>
