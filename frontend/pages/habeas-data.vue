<template>
  <div class="space-y-6">
    <div>
      <h1 class="text-3xl font-bold text-gray-900">Habeas Data</h1>
      <p class="text-gray-600 mt-1">
        Consulta, exportación y supresión de los datos de un titular (Ley 1581 de 2012) y registro de autorizaciones.
        Cada acción queda registrada en el historial.
      </p>
    </div>

    <UTabs v-model="tab" :items="tabs">
      <!-- Titular -->
      <template #titular>
        <UCard class="mt-4">
          <div class="flex flex-wrap items-end gap-3">
            <UFormGroup label="Teléfono o correo del titular" class="flex-1 min-w-64">
              <UInput v-model="q" placeholder="3001234567 o persona@correo.com" @keyup.enter="search" />
            </UFormGroup>
            <UButton icon="i-heroicons-magnifying-glass" :loading="searching" @click="search">Buscar</UButton>
          </div>

          <div v-if="found" class="mt-6 space-y-4">
            <div class="grid grid-cols-2 md:grid-cols-4 gap-3">
              <div v-for="(label, key) in countLabels" :key="key" class="rounded-lg bg-gray-50 p-3">
                <p class="text-xs text-gray-500">{{ label }}</p>
                <p class="text-2xl font-semibold">{{ found.counts[key] ?? 0 }}</p>
              </div>
            </div>
            <div v-if="found.contacts.length" class="text-sm">
              <p class="font-medium mb-1">Contactos</p>
              <ul class="list-disc ml-5">
                <li v-for="c in found.contacts" :key="c.id">{{ c.name }} · {{ c.phone }} {{ c.email }} <span class="text-gray-400">({{ c.list }})</span></li>
              </ul>
            </div>

            <UFormGroup label="Motivo o número de radicado" required>
              <UInput v-model="reason" placeholder="PQR 2026-123: solicitud de supresión del titular" />
            </UFormGroup>

            <div class="flex flex-wrap gap-2">
              <UButton icon="i-heroicons-arrow-down-tray" color="gray" :loading="exporting" @click="exportData">
                Exportar datos (JSON)
              </UButton>
              <UButton icon="i-heroicons-trash" color="red" @click="eraseOpen = true">Suprimir datos</UButton>
            </div>
          </div>
        </UCard>
      </template>

      <!-- Autorizaciones -->
      <template #consents>
        <UCard class="mt-4 space-y-4">
          <div class="grid grid-cols-1 md:grid-cols-5 gap-3 items-end">
            <UFormGroup label="Teléfono o correo" class="md:col-span-2"><UInput v-model="consent.identifier" /></UFormGroup>
            <UFormGroup label="Finalidad">
              <USelect v-model="consent.purpose" :options="purposes" />
            </UFormGroup>
            <UFormGroup label="Origen">
              <USelect v-model="consent.source" :options="sources" />
            </UFormGroup>
            <UFormGroup label="Estado">
              <USelect v-model="consent.granted" :options="[{ label: 'Otorgada', value: true }, { label: 'Revocada', value: false }]" />
            </UFormGroup>
          </div>
          <UFormGroup label="Evidencia" help="Texto aceptado, id de la grabación o enlace del formulario">
            <UInput v-model="consent.evidence" />
          </UFormGroup>
          <div class="flex justify-between items-center">
            <UInput v-model="consentFilter" placeholder="Filtrar por teléfono o correo" class="w-72" @keyup.enter="loadConsents" />
            <UButton :loading="savingConsent" @click="saveConsent">Registrar autorización</UButton>
          </div>
          <table class="w-full text-sm">
            <thead class="text-gray-500"><tr><th class="text-left py-1">Fecha</th><th class="text-left">Titular</th><th class="text-left">Finalidad</th><th class="text-left">Estado</th><th class="text-left">Origen</th><th class="text-left">Registró</th></tr></thead>
            <tbody>
              <tr v-for="c in consents" :key="c.id" class="border-t">
                <td class="py-1">{{ fmt(c.created_at) }}</td><td>{{ c.identifier }}</td><td>{{ c.purpose_label }}</td>
                <td><UBadge :color="c.granted ? 'green' : 'red'" variant="subtle">{{ c.granted ? 'Otorgada' : 'Revocada' }}</UBadge></td>
                <td>{{ c.source_label }}</td><td>{{ c.created_by_name }}</td>
              </tr>
              <tr v-if="!consents.length"><td colspan="6" class="py-3 text-center text-gray-400">Sin registros</td></tr>
            </tbody>
          </table>
        </UCard>
      </template>

      <!-- Historial -->
      <template #history>
        <UCard class="mt-4">
          <table class="w-full text-sm">
            <thead class="text-gray-500"><tr><th class="text-left py-1">Fecha</th><th class="text-left">Tipo</th><th class="text-left">Titular</th><th class="text-left">Motivo</th><th class="text-left">Usuario</th></tr></thead>
            <tbody>
              <tr v-for="r in requests" :key="r.id" class="border-t">
                <td class="py-1">{{ fmt(r.created_at) }}</td><td>{{ r.type }}</td><td>{{ r.identifier }}</td>
                <td class="max-w-md truncate">{{ r.reason }}</td><td>{{ r.by }}</td>
              </tr>
              <tr v-if="!requests.length"><td colspan="5" class="py-3 text-center text-gray-400">Sin solicitudes</td></tr>
            </tbody>
          </table>
        </UCard>
      </template>
    </UTabs>

    <!-- Confirmar supresión -->
    <UModal v-model="eraseOpen">
      <UCard>
        <template #header><h3 class="text-lg font-semibold text-red-700">Suprimir datos del titular</h3></template>
        <div class="space-y-3 text-sm">
          <p>Se <strong>borran</strong> las grabaciones y el texto de los mensajes, y se <strong>anonimizan</strong> contactos, llamadas y conversaciones. No se puede deshacer.</p>
          <p>Exporte primero los datos si debe entregarlos al titular.</p>
          <UCheckbox v-model="addToDnc" label="Agregar el número a la lista negra (no volver a contactarlo)" />
          <UFormGroup :label="`Para confirmar escriba ${found?.identifier}`">
            <UInput v-model="confirmText" />
          </UFormGroup>
        </div>
        <template #footer>
          <div class="flex justify-end gap-2">
            <UButton color="gray" @click="eraseOpen = false">Cancelar</UButton>
            <UButton color="red" :loading="erasing" :disabled="confirmText !== found?.identifier || !reason.trim()" @click="erase">Suprimir</UButton>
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
const tab = ref(0)
const tabs = [
  { slot: 'titular', label: 'Titular' },
  { slot: 'consents', label: 'Autorizaciones' },
  { slot: 'history', label: 'Historial' },
]
const countLabels: Record<string, string> = {
  contacts: 'Contactos', calls: 'Llamadas', recordings: 'Grabaciones', conversations: 'Conversaciones',
  callbacks: 'Rellamadas', csat: 'Encuestas', consents: 'Autorizaciones',
}
const purposes = [
  { label: 'Tratamiento de datos personales', value: 'data_processing' },
  { label: 'Contacto comercial (llamadas)', value: 'contact' },
  { label: 'Mensajes por WhatsApp', value: 'whatsapp' },
  { label: 'Correo electrónico', value: 'email' },
  { label: 'Grabación de llamadas', value: 'recording' },
  { label: 'Publicidad y mercadeo', value: 'marketing' },
]
const sources = [
  { label: 'Registrado por asesor', value: 'agent' }, { label: 'Llamada', value: 'call' },
  { label: 'WhatsApp', value: 'whatsapp' }, { label: 'Web', value: 'web' }, { label: 'Correo', value: 'email' },
  { label: 'Importación', value: 'import' }, { label: 'Otro', value: 'other' },
]

const q = ref('')
const reason = ref('')
const found = ref<any>(null)
const searching = ref(false)
const exporting = ref(false)
const eraseOpen = ref(false)
const erasing = ref(false)
const confirmText = ref('')
const addToDnc = ref(true)

const consent = reactive({ identifier: '', purpose: 'data_processing', source: 'agent', granted: true, evidence: '' })
const consents = ref<any[]>([])
const consentFilter = ref('')
const savingConsent = ref(false)
const requests = ref<any[]>([])

const fmt = (d: string) => new Date(d).toLocaleString('es-CO')

const search = async () => {
  searching.value = true
  try {
    found.value = await http.get('/habeas-data/search/', { q: q.value })
    consent.identifier = found.value.identifier
  } catch (err) {
    found.value = null
    toast.add({ title: 'No se pudo buscar', description: http.errorMessage(err), color: 'red' })
  } finally {
    searching.value = false
    loadRequests()
  }
}

const exportData = async () => {
  exporting.value = true
  try {
    const blob = await http.request<Blob>('/habeas-data/export/', {
      method: 'POST', body: { q: q.value, reason: reason.value }, responseType: 'blob',
    })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `habeas-data-${found.value?.identifier || 'titular'}.json`
    a.click()
    URL.revokeObjectURL(url)
    loadRequests()
  } catch (err) {
    toast.add({ title: 'No se pudo exportar', description: http.errorMessage(err), color: 'red' })
  } finally {
    exporting.value = false
  }
}

const erase = async () => {
  erasing.value = true
  try {
    await http.post('/habeas-data/erase/', { q: q.value, reason: reason.value, confirm: confirmText.value, add_to_dnc: addToDnc.value })
    toast.add({ title: 'Datos suprimidos', color: 'green' })
    eraseOpen.value = false
    confirmText.value = ''
    await search()
  } catch (err) {
    toast.add({ title: 'No se pudo suprimir', description: http.errorMessage(err), color: 'red' })
  } finally {
    erasing.value = false
  }
}

const loadConsents = async () => {
  try {
    consents.value = await http.get('/habeas-data/consents/', consentFilter.value ? { q: consentFilter.value } : undefined)
  } catch { consents.value = [] }
}
const saveConsent = async () => {
  savingConsent.value = true
  try {
    await http.post('/habeas-data/consents/', { ...consent })
    toast.add({ title: 'Autorización registrada', color: 'green' })
    consent.evidence = ''
    loadConsents()
  } catch (err) {
    toast.add({ title: 'No se pudo registrar', description: http.errorMessage(err), color: 'red' })
  } finally {
    savingConsent.value = false
  }
}
const loadRequests = async () => {
  try { requests.value = await http.get('/habeas-data/requests/') } catch { requests.value = [] }
}

onMounted(() => {
  loadConsents()
  loadRequests()
})
</script>
