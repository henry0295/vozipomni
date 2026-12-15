<template>
  <div>
    <div class="mb-8">
      <h1 class="text-3xl font-bold text-gray-900">Configuración</h1>
      <p class="text-gray-600 mt-2">Administra las configuraciones del sistema</p>
    </div>

    <div v-if="loading" class="py-10 text-center text-gray-500">Cargando configuración...</div>

    <UTabs v-else :items="tabs" v-model="activeTab">
      <!-- General -->
      <template #general>
        <UCard class="mt-6">
          <template #header>
            <h2 class="text-xl font-semibold text-gray-900">Configuración General</h2>
          </template>

          <div class="space-y-6">
            <UFormGroup label="Nombre de la Empresa" required>
              <UInput v-model="form.company_name" placeholder="VozipCX" />
            </UFormGroup>

            <UFormGroup label="Zona Horaria" required>
              <USelectMenu
                v-model="form.timezone"
                :options="timezones"
                value-attribute="value"
                option-attribute="label"
                placeholder="Selecciona zona horaria"
              />
            </UFormGroup>

            <UFormGroup label="Idioma" required>
              <USelectMenu
                v-model="form.language"
                :options="languages"
                value-attribute="value"
                option-attribute="label"
                placeholder="Selecciona idioma"
              />
            </UFormGroup>
          </div>

          <template #footer>
            <div class="flex justify-end">
              <UButton :loading="saving" @click="save(['company_name', 'timezone', 'language'])">Guardar Cambios</UButton>
            </div>
          </template>
        </UCard>
      </template>

      <!-- Asterisk -->
      <template #asterisk>
        <UCard class="mt-6">
          <template #header>
            <h2 class="text-xl font-semibold text-gray-900">Conexión con Asterisk</h2>
          </template>

          <div class="space-y-6">
            <UAlert
              icon="i-heroicons-information-circle"
              color="sky"
              variant="subtle"
              title="Valores del servidor"
              description="Los datos de AMI se definen en el archivo .env del servidor (ASTERISK_AMI_USER / ASTERISK_AMI_PASSWORD) y se aplican con deploy.sh --update."
            />
            <div class="grid grid-cols-1 md:grid-cols-3 gap-4">
              <UFormGroup label="Host AMI">
                <UInput :model-value="asterisk?.ami_host || ''" disabled />
              </UFormGroup>
              <UFormGroup label="Puerto AMI">
                <UInput :model-value="String(asterisk?.ami_port || '')" disabled />
              </UFormGroup>
              <UFormGroup label="Usuario AMI">
                <UInput :model-value="asterisk?.ami_user || ''" disabled />
              </UFormGroup>
            </div>
            <p v-if="asterisk && !asterisk.ami_password_set" class="text-sm text-red-600">
              ASTERISK_AMI_PASSWORD no está definido en el servidor.
            </p>

            <div class="pt-4 border-t border-gray-200 space-y-4">
              <UButton color="gray" variant="outline" :loading="testingAmi" @click="testAmiConnection">
                <template #leading>
                  <UIcon name="i-heroicons-signal" />
                </template>
                Probar Conexión AMI
              </UButton>

              <div v-if="amiResult" class="rounded-lg border p-4 text-sm" :class="amiResult.ok ? 'border-green-200 bg-green-50' : 'border-red-200 bg-red-50'">
                <p class="font-medium" :class="amiResult.ok ? 'text-green-800' : 'text-red-800'">
                  {{ amiResult.ok ? `Conectado a ${amiResult.host} (${amiResult.latency_ms} ms)` : amiResult.detail }}
                </p>
                <template v-if="amiResult.ok">
                  <p class="text-gray-700 mt-1">{{ amiResult.version }}</p>
                  <p class="text-gray-700">
                    Activo hace {{ formatUptime(amiResult.uptime_seconds) }} · Llamadas activas: {{ amiResult.active_calls ?? '-' }}
                  </p>
                  <ul v-if="amiResult.registrations?.length" class="mt-2 space-y-1">
                    <li v-for="r in amiResult.registrations" :key="r.name" class="flex items-center gap-2">
                      <UBadge :color="r.status === 'Registered' ? 'green' : 'red'" variant="subtle">{{ r.status }}</UBadge>
                      <span class="font-mono text-xs">{{ r.name }}</span>
                    </li>
                  </ul>
                </template>
              </div>
            </div>
          </div>
        </UCard>
      </template>

      <!-- Notificaciones -->
      <template #notifications>
        <UCard class="mt-6">
          <template #header>
            <h2 class="text-xl font-semibold text-gray-900">Notificaciones en pantalla</h2>
          </template>

          <div class="space-y-4">
            <div v-for="n in notificationItems" :key="n.key" class="flex items-center justify-between">
              <div>
                <p class="font-medium text-gray-900">{{ n.title }}</p>
                <p class="text-sm text-gray-600">{{ n.description }}</p>
              </div>
              <UToggle v-model="form.notifications[n.key]" />
            </div>
          </div>

          <template #footer>
            <div class="flex justify-end">
              <UButton :loading="saving" @click="save(['notifications'])">Guardar Cambios</UButton>
            </div>
          </template>
        </UCard>
      </template>

      <!-- Alertas operativas -->
      <template #alerts>
        <UCard class="mt-6">
          <template #header>
            <h2 class="text-xl font-semibold text-gray-900">Alertas operativas</h2>
            <p class="text-sm text-gray-500 mt-1">
              Aviso cuando Asterisk no responde, una troncal pierde el registro, se cae la conexión AMI o el disco se llena.
            </p>
          </template>

          <div class="space-y-6">
            <div class="flex items-center justify-between">
              <p class="font-medium text-gray-900">Alertas activadas</p>
              <UToggle v-model="form.alerts.enabled" />
            </div>

            <UFormGroup label="Correos destinatarios" help="Separados por coma. Requiere SMTP configurado en el servidor (EMAIL_HOST en .env).">
              <UInput v-model="emailsText" placeholder="soporte@empresa.com, noc@empresa.com" />
            </UFormGroup>
            <p v-if="asterisk && !asterisk.smtp_configured && emailsText.trim()" class="text-sm text-orange-600 -mt-4">
              El servidor no tiene SMTP configurado: los correos no se enviarán. Use el webhook o configure EMAIL_HOST.
            </p>

            <UFormGroup label="Webhook (Slack, Teams, Google Chat)" help='Se envía un POST JSON con el campo "text".'>
              <UInput v-model="form.alerts.webhook_url" placeholder="https://hooks.slack.com/services/..." />
            </UFormGroup>

            <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
              <UFormGroup label="Espacio libre mínimo en disco (%)" help="0 = no vigilar el disco">
                <UInput v-model.number="form.alerts.disk_min_free_percent" type="number" min="0" max="90" />
              </UFormGroup>
              <div class="flex items-center justify-between pt-6">
                <p class="text-sm text-gray-900">Avisar si una troncal pierde el registro</p>
                <UToggle v-model="form.alerts.trunk_unregistered" />
              </div>
            </div>
          </div>

          <template #footer>
            <div class="flex justify-end gap-2">
              <UButton color="gray" variant="outline" :loading="testingAlert" @click="testAlert">Enviar alerta de prueba</UButton>
              <UButton :loading="saving" @click="save(['alerts'])">Guardar Cambios</UButton>
            </div>
          </template>
        </UCard>
      </template>
    </UTabs>
  </div>
</template>

<script setup lang="ts">
import { apiErrorMessage } from '~/utils/apiError'

definePageMeta({
  middleware: ['auth']
})

const toast = useToast()
const { $api } = useNuxtApp()
const activeTab = ref(0)
const loading = ref(true)
const saving = ref(false)
const testingAmi = ref(false)
const testingAlert = ref(false)
const amiResult = ref<any>(null)
const asterisk = ref<any>(null)

const tabs = [
  { label: 'General', value: 'general', slot: 'general' },
  { label: 'Asterisk', value: 'asterisk', slot: 'asterisk' },
  { label: 'Notificaciones', value: 'notifications', slot: 'notifications' },
  { label: 'Alertas', value: 'alerts', slot: 'alerts' }
]

const form = reactive<any>({
  company_name: 'VozipCX',
  timezone: 'America/Bogota',
  language: 'es',
  notifications: { calls: true, agents: true, queue: true, sound: true },
  alerts: { enabled: true, emails: [], webhook_url: '', disk_min_free_percent: 10, trunk_unregistered: true }
})
const emailsText = ref('')

const notificationItems = [
  { key: 'calls', title: 'Notificaciones de llamadas', description: 'Recibe alertas de nuevas llamadas' },
  { key: 'agents', title: 'Notificaciones de agentes', description: 'Alertas de cambios de estado de agentes' },
  { key: 'queue', title: 'Notificaciones de cola', description: 'Alertas cuando la cola supera el límite' },
  { key: 'sound', title: 'Sonidos de notificación', description: 'Reproducir sonido con las alertas' }
]

const languages = [
  { label: 'Español', value: 'es' },
  { label: 'English', value: 'en' }
]

const timezones = [
  { label: 'América/Bogotá', value: 'America/Bogota' },
  { label: 'América/Ciudad de México', value: 'America/Mexico_City' },
  { label: 'América/Lima', value: 'America/Lima' },
  { label: 'América/Santiago', value: 'America/Santiago' },
  { label: 'América/Buenos Aires', value: 'America/Argentina/Buenos_Aires' },
  { label: 'América/Caracas', value: 'America/Caracas' },
  { label: 'América/Guayaquil', value: 'America/Guayaquil' },
  { label: 'América/Panamá', value: 'America/Panama' },
  { label: 'Europa/Madrid', value: 'Europe/Madrid' },
  { label: 'UTC', value: 'UTC' }
]

const apply = (data: any) => {
  for (const key of ['company_name', 'timezone', 'language']) {
    if (data?.[key] !== undefined) form[key] = data[key]
  }
  if (data?.notifications) form.notifications = { ...form.notifications, ...data.notifications }
  if (data?.alerts) form.alerts = { ...form.alerts, ...data.alerts }
  emailsText.value = (form.alerts.emails || []).join(', ')
  if (data?.asterisk) asterisk.value = data.asterisk
}

const load = async () => {
  loading.value = true
  try {
    apply(await $api('/system/settings/'))
  } catch (err) {
    toast.add({ title: 'No se pudo cargar la configuración', description: apiErrorMessage(err), color: 'red' })
  } finally {
    loading.value = false
  }
}

const save = async (keys: string[]) => {
  saving.value = true
  form.alerts.emails = emailsText.value.split(/[,;\s]+/).map(e => e.trim()).filter(Boolean)
  const body: any = {}
  for (const k of keys) body[k] = form[k]
  try {
    apply(await $api('/system/settings/', { method: 'PUT', body }))
    toast.add({ title: 'Configuración guardada', color: 'green' })
  } catch (err) {
    toast.add({ title: 'No se pudo guardar', description: apiErrorMessage(err), color: 'red' })
  } finally {
    saving.value = false
  }
}

const testAmiConnection = async () => {
  testingAmi.value = true
  amiResult.value = null
  try {
    amiResult.value = await $api('/telephony/ami/test/', { method: 'POST' })
  } catch (err: any) {
    amiResult.value = err?.data && typeof err.data === 'object' ? { ok: false, ...err.data } : { ok: false, detail: apiErrorMessage(err) }
  } finally {
    testingAmi.value = false
  }
}

const testAlert = async () => {
  testingAlert.value = true
  try {
    await save(['alerts'])
    const res: any = await $api('/system/alerts/test/', { method: 'POST' })
    toast.add({ title: 'Alerta de prueba', description: res.detail, color: 'green' })
  } catch (err: any) {
    toast.add({ title: 'No se pudo enviar la alerta', description: err?.data?.detail || apiErrorMessage(err), color: 'red' })
  } finally {
    testingAlert.value = false
  }
}

const formatUptime = (seconds?: number | null) => {
  if (!seconds && seconds !== 0) return '-'
  const d = Math.floor(seconds / 86400)
  const h = Math.floor((seconds % 86400) / 3600)
  const m = Math.floor((seconds % 3600) / 60)
  return d ? `${d} d ${h} h` : h ? `${h} h ${m} min` : `${m} min`
}

onMounted(load)
</script>
