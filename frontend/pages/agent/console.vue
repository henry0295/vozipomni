<template>
  <div class="agent-console">
    <!-- Header con información del agente -->
    <div class="console-header">
      <div class="flex items-center justify-between">
        <div class="flex items-center gap-4">
          <UButton
            icon="i-heroicons-arrow-left"
            color="gray"
            variant="ghost"
            to="/dashboard"
          />
          <div>
            <h1 class="text-2xl font-bold text-gray-800 dark:text-gray-100">{{ t('Consola de Agente') }}</h1>
            <p class="text-sm text-gray-600 dark:text-gray-400">{{ currentDateTime }}</p>
          </div>
        </div>

        <div class="flex items-center gap-3">
          <!-- Toggle de modo oscuro -->
          <UButton
            :icon="isDark ? 'i-heroicons-moon' : 'i-heroicons-sun'"
            color="gray"
            variant="ghost"
            @click="toggleDark"
          />

          <!-- Botón de estado del agente (popover) -->
          <AgentStatusPanel v-if="agentStore.isLoggedIn" />

          <!-- Botón de logout -->
          <UButton
            v-if="agentStore.isLoggedIn"
            color="red"
            variant="soft"
            icon="i-heroicons-arrow-right-on-rectangle"
            @click="handleLogout"
          >
            {{ t('Cerrar sesión') }}
          </UButton>
        </div>
      </div>
    </div>

    <!-- Banner de permisos de micrófono -->
    <div v-if="micPermission === 'denied'" class="flex items-center gap-3 px-4 py-2 bg-red-100 border-b border-red-300 text-red-800 text-sm">
      <UIcon name="i-heroicons-microphone-slash" class="h-5 w-5 flex-shrink-0" />
      <span>El micrófono está bloqueado. Para recibir y realizar llamadas, permite el acceso al micrófono en la configuración del navegador y recarga la página.</span>
    </div>
    <div v-else-if="micPermission === 'prompt'" class="flex items-center gap-3 px-4 py-2 bg-yellow-50 border-b border-yellow-300 text-yellow-800 text-sm">
      <UIcon name="i-heroicons-exclamation-triangle" class="h-5 w-5 flex-shrink-0" />
      <span>Se necesita acceso al micrófono para las llamadas.</span>
      <UButton size="xs" color="yellow" variant="solid" @click="requestMediaPermissions">Permitir micrófono</UButton>
    </div>

    <!-- Pantalla de login del agente -->
    <div v-if="!agentStore.isLoggedIn" class="login-screen">
      <UCard class="max-w-md mx-auto">
        <template #header>
          <div class="text-center">
            <UIcon name="i-heroicons-user-circle" class="h-16 w-16 mx-auto mb-4 text-blue-600" />
            <h2 class="text-2xl font-bold">Iniciar Sesión de Agente</h2>
            <p class="text-sm text-gray-600 mt-2">Seleccione su perfil para comenzar</p>
          </div>
        </template>

        <div class="space-y-4">
          <USelectMenu
            v-model="selectedAgent"
            :options="availableAgents"
            placeholder="Seleccionar agente"
            size="lg"
          >
            <template #label>
              <div v-if="selectedAgent" class="flex items-center gap-3">
                <UAvatar :alt="selectedAgent.agent_id" size="sm" />
                <div>
                  <p class="font-medium">{{ selectedAgent.user_details?.first_name || selectedAgent.agent_id }}</p>
                  <p class="text-xs text-gray-500">Ext: {{ selectedAgent.sip_extension }}</p>
                </div>
              </div>
            </template>

            <template #option="{ option }">
              <div class="flex items-center gap-3">
                <UAvatar :alt="option.agent_id" size="sm" />
                <div>
                  <p class="font-medium">{{ option.user_details?.first_name || option.agent_id }}</p>
                  <p class="text-xs text-gray-500">Ext: {{ option.sip_extension }}</p>
                </div>
              </div>
            </template>
          </USelectMenu>

          <UButton
            block
            size="lg"
            :disabled="!selectedAgent"
            :loading="isLoggingIn"
            @click="handleLogin"
          >
            Iniciar Sesión
          </UButton>
        </div>
      </UCard>
    </div>

    <!-- Consola principal -->
    <div v-else class="console-main">
      <div class="console-grid">
        <!-- Columna izquierda -->
        <div class="console-left">
          <!-- Softphone -->
          <AgentSoftphone />
        </div>

        <!-- Columna central -->
        <div class="console-center">
          <div class="space-y-4">
            <!-- Tabs de navegación -->
            <UTabs v-model="activeTab" :items="tabs" class="w-full">
              <!-- Tab: Campaña -->
              <template #campaign>
                <div class="space-y-4 py-4">
                  <AgentCampaignsPanel ref="campaignsPanel" />

                  <!-- Información del contacto actual (durante llamada) -->
                  <UCard v-if="agentStore.currentCall">
                    <template #header>
                      <h3 class="text-lg font-semibold">{{ t('Información del Contacto') }}</h3>
                    </template>

                    <div class="space-y-3">
                      <div class="grid grid-cols-2 gap-3">
                        <div>
                          <p class="text-sm text-gray-600">{{ t('Nombre') }}</p>
                          <p class="font-semibold">{{ currentContact.name || t('Desconocido') }}</p>
                        </div>
                        <div>
                          <p class="text-sm text-gray-600">{{ t('Teléfono') }}</p>
                          <p class="font-semibold">{{ currentContact.phone }}</p>
                        </div>
                        <div>
                          <p class="text-sm text-gray-600">Email</p>
                          <p class="font-semibold">{{ currentContact.email || 'N/A' }}</p>
                        </div>
                        <div>
                          <p class="text-sm text-gray-600">{{ t('Empresa') }}</p>
                          <p class="font-semibold">{{ currentContact.company || 'N/A' }}</p>
                        </div>
                      </div>

                      <CrmCard :phone="currentContact.phone || agentStore.currentCall?.remoteNumber" :contact-id="(currentContact as any).id || null" />

                      <!-- Historial de llamadas del contacto -->
                      <div class="pt-3 border-t">
                        <p class="text-sm font-medium text-gray-700 mb-2">{{ t('Historial de Llamadas') }}</p>
                        <div class="space-y-2 max-h-40 overflow-y-auto">
                          <div
                            v-for="call in currentContact.callHistory"
                            :key="call.id"
                            class="text-xs p-2 bg-gray-50 rounded"
                          >
                            <div class="flex justify-between">
                              <span class="font-medium">{{ call.date }}</span>
                              <UBadge :color="call.disposition === 'CONNECTED' ? 'green' : 'gray'" size="xs">
                                {{ call.disposition }}
                              </UBadge>
                            </div>
                            <p class="text-gray-600 mt-1">{{ call.notes }}</p>
                          </div>
                        </div>
                      </div>
                    </div>
                  </UCard>


                </div>
              </template>

              <!-- Tab: Dialer -->
              <template #dialer>
                <div class="py-4">
                  <AgentDialerPanel
                    :campaign-id="currentCampaignId"
                    @call-contact="handleCallFromDialer"
                    @skip-contact="handleSkipContact"
                  />
                </div>
              </template>

              <!-- Tab: Contactos -->
              <template #contacts>
                <div class="py-4">
                  <AgentContactsList
                    :campaign-id="currentCampaignId"
                    @call-contact="handleCallFromContacts"
                    @open-whats-app="handleOpenWhatsApp"
                  />
                </div>
              </template>

              <!-- Tab: WhatsApp -->
              <template #whatsapp>
                <div class="py-4">
                  <AgentWhatsAppPanel />
                </div>
              </template>
            </UTabs>
          </div>
        </div>

        <!-- Columna derecha -->
        <div class="console-right">
          <!-- Disposición de llamada -->
          <AgentCallDisposition
            :call-info="callDispositionInfo"
            :campaign-id="currentCampaignId"
            @disposition-saved="handleDispositionSaved"
          />

          <!-- Notas rápidas — solo visibles cuando NO hay llamada activa (no solapar con disposición) -->
          <UCard v-if="!agentStore.currentCall" :ui="{ body: { padding: 'p-3' }, header: { padding: 'px-3 py-2' } }">
            <template #header>
              <h3 class="text-sm font-semibold text-gray-700 dark:text-gray-200">Notas Rápidas</h3>
            </template>
            <UTextarea
              v-model="quickNotes"
              :rows="4"
              placeholder="Notas durante la llamada..."
              :ui="{ base: 'text-sm' }"
            />
          </UCard>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
const { t } = useLang()
import { ref, computed, onMounted, onUnmounted, defineAsyncComponent } from 'vue'
import { useAgentStore } from '~/stores/agent'
import type { Agent } from '~/types'

// Lazy load de componentes pesados
const AgentDialerPanel = defineAsyncComponent(() => import('~/components/AgentDialerPanel.vue'))
const AgentContactsList = defineAsyncComponent(() => import('~/components/AgentContactsList.vue'))
const AgentWhatsAppPanel = defineAsyncComponent(() => import('~/components/AgentWhatsAppPanel.vue'))

// Middleware para requerir autenticación Y rol agente
definePageMeta({
  middleware: ['auth', 'agent-only'],
  layout: 'agent'
})

const agentStore = useAgentStore()
const webRTC = useWebRTC()
const { getAgents } = useAgents()
const { requireRole, isAgent } = useAuthorization()
const colorMode = useColorMode()

// Modo oscuro
const isDark = computed(() => colorMode.value === 'dark')
const toggleDark = () => {
  colorMode.preference = isDark.value ? 'light' : 'dark'
}

// Permisos de micrófono (necesario para WebRTC)
const micPermission = ref<'granted' | 'denied' | 'prompt'>('prompt')

const requestMediaPermissions = async () => {
  if (!navigator.mediaDevices?.getUserMedia) {
    micPermission.value = 'denied'
    return
  }
  try {
    // Solicitar acceso al micrófono — el navegador muestra el diálogo nativo
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true, video: false })
    // Liberar el stream de inmediato (solo necesitamos el permiso, no el stream)
    stream.getTracks().forEach(track => track.stop())
    micPermission.value = 'granted'
  } catch {
    micPermission.value = 'denied'
  }
}

const checkMicPermission = async () => {
  if (!navigator.permissions) {
    // Navegadores que no soportan Permissions API: solicitar directamente
    await requestMediaPermissions()
    return
  }
  try {
    const result = await navigator.permissions.query({ name: 'microphone' as PermissionName })
    micPermission.value = result.state as 'granted' | 'denied' | 'prompt'
    result.onchange = () => {
      micPermission.value = result.state as 'granted' | 'denied' | 'prompt'
    }
    // Si aún no se ha pedido permiso, solicitarlo ahora
    if (result.state === 'prompt') {
      await requestMediaPermissions()
    }
  } catch {
    await requestMediaPermissions()
  }
}

// Notificaciones del navegador
const notificationPermission = ref<NotificationPermission>('default')

const requestNotificationPermission = async () => {
  if ('Notification' in window && Notification.permission === 'default') {
    const permission = await Notification.requestPermission()
    notificationPermission.value = permission
  } else if ('Notification' in window) {
    notificationPermission.value = Notification.permission
  }
}

const showNotification = (title: string, body: string) => {
  if (notificationPermission.value === 'granted') {
    new Notification(title, {
      body,
      icon: '/favicon.ico',
      badge: '/favicon.ico',
      tag: 'vozipomni-agent'
    })
  }
}

// State
const selectedAgent = ref<Agent | null>(null)
const availableAgents = ref<Agent[]>([])
const isLoggingIn = ref(false)
const currentDateTime = ref('')
const quickNotes = ref('')
const campaignsPanel = ref<any>(null)
const activeTab = ref(0)

// Tabs de navegación
const tabs = [
  {
    key: 'campaign',
    slot: 'campaign',
    label: 'Campaña',
    icon: 'i-heroicons-megaphone'
  },
  {
    key: 'dialer',
    slot: 'dialer',
    label: 'Dialer',
    icon: 'i-heroicons-phone-arrow-up-right'
  },
  {
    key: 'contacts',
    slot: 'contacts',
    label: 'Contactos',
    icon: 'i-heroicons-user-group'
  },
  {
    key: 'whatsapp',
    slot: 'whatsapp',
    label: 'WhatsApp',
    icon: 'i-heroicons-chat-bubble-left-right'
  }
]

// Información del contacto actual (mock)
const currentContact = ref({
  name: '',
  phone: '',
  email: '',
  company: '',
  callHistory: [] as any[]
})

// Computed
const currentCampaignId = computed(() => {
  return campaignsPanel.value?.selectedCampaignId || null
})

const callDispositionInfo = computed(() => {
  if (!agentStore.currentCall) return null
  
  return {
    customer: currentContact.value.name,
    number: agentStore.currentCall.remoteNumber,
    duration: formatDuration(agentStore.callDuration),
    campaign: campaignsPanel.value?.selectedCampaign?.name,
    contactId: currentContact.value.id
  }
})

// Methods
const loadAvailableAgents = async () => {
  const authStore = useAuthStore()
  if (!authStore.user) return

  try {
    const { data } = await getAgents({
      user: authStore.user.id,
      webrtc_enabled: true
    })

    if (data) {
      availableAgents.value = data
    }
  } catch (err) {
    console.error('Error loading agents:', err)
  }
}

const handleLogin = async () => {
  if (!selectedAgent.value) return

  isLoggingIn.value = true
  try {
    const result = await agentStore.login(selectedAgent.value)
    
    if (!result.success) {
      alert(`Error al iniciar sesión: ${result.error}`)
    } else {
      // Notificación solo si el permiso ya fue concedido (no solicitarlo automáticamente)
      showNotification(
        'Sesión Iniciada',
        `Bienvenido ${selectedAgent.value.user_details?.first_name || 'Agente'}`
      )
    }
  } catch (err: any) {
    alert(`Error: ${err.message}`)
  } finally {
    isLoggingIn.value = false
  }
}

const handleLogout = async () => {
  if (!confirm('¿Está seguro que desea cerrar la sesión de agente?')) return

  const authStore = useAuthStore()

  webRTC.unregister()

  try {
    await agentStore.logout()
  } finally {
    authStore.clearAuth()
    selectedAgent.value = null
    await navigateTo('/login', { replace: true })
  }
}

const handleDispositionSaved = (data: any) => {
  console.log('Disposition saved:', data)
  quickNotes.value = ''
  currentContact.value = {
    name: '',
    phone: '',
    email: '',
    company: '',
    callHistory: []
  }
}

const handleCallFromDialer = (contact: any) => {
  console.log('Calling from dialer:', contact)
  // Actualizar información del contacto
  currentContact.value = {
    name: contact.name,
    phone: contact.phone,
    email: contact.email,
    company: contact.company,
    callHistory: contact.call_history || []
  }
  
  // Realizar llamada a través del WebRTC
  const { call } = useWebRTC()
  call(contact.phone)
}

const handleCallFromContacts = (contact: any) => {
  console.log('Calling from contacts list:', contact)
  // Actualizar información del contacto
  currentContact.value = {
    name: contact.name,
    phone: contact.phone,
    email: contact.email,
    company: contact.company,
    callHistory: contact.call_history || []
  }
  
  // Realizar llamada a través del WebRTC
  const { call } = useWebRTC()
  call(contact.phone)
}

const handleSkipContact = (contactId: number) => {
  console.log('Skipping contact:', contactId)
  // Lógica para marcar contacto como saltado
}

const handleOpenWhatsApp = (contact: any) => {
  console.log('Opening WhatsApp for:', contact)
  // Cambiar al tab de WhatsApp
  activeTab.value = 3
}

const formatDuration = (seconds: number) => {
  const mins = Math.floor(seconds / 60)
  const secs = seconds % 60
  return `${mins.toString().padStart(2, '0')}:${secs.toString().padStart(2, '0')}`
}

const updateDateTime = () => {
  const now = new Date()
  currentDateTime.value = now.toLocaleString('es-CO', {
    weekday: 'long',
    year: 'numeric',
    month: 'long',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit'
  })
}

// Auto-refresh fecha/hora
let dateTimeInterval: any = null

// Lifecycle
onMounted(async () => {
  const authStore = useAuthStore()
  
  // Verificar que solo agentes (o admin) puedan acceder a esta consola
  if (!authStore.user) {
    navigateTo('/login')
    return
  }
  
  // Permitir admin y agent
  if (!['admin', 'agent'].includes(authStore.user.role)) {
    navigateTo('/dashboard')
    return
  }
  
  updateDateTime()
  dateTimeInterval = setInterval(updateDateTime, 1000)

  // Solicitar permisos de micrófono al cargar la consola
  await checkMicPermission()

  // Auto-login para agentes
  if (!agentStore.isLoggedIn) {
    try {
      await loadAvailableAgents()
      
      if (availableAgents.value.length === 1) {
        // Auto-select y login si tiene un único agente
        selectedAgent.value = availableAgents.value[0]
        await handleLogin()
      } else if (availableAgents.value.length > 1) {
        // Mostrar dropdown si tiene múltiples agentes
        console.log('Agent has multiple profiles, showing selection')
      } else {
        // Sin agentes asignados
        console.log('No agent profiles found for user')
        useToast().add({
          title: 'Sin perfiles de agente',
          description: 'Este usuario no tiene perfiles de agente asignados',
          color: 'orange'
        })
      }
    } catch (error) {
      console.error('Error during auto-login:', error)
    }
  } else {
    // Ya está logueado, solo cargar los datos
    await loadAvailableAgents()
  }
})

onUnmounted(() => {
  if (dateTimeInterval) {
    clearInterval(dateTimeInterval)
  }
})
</script>

<style scoped>
/* ── Contenedor principal: columna full-height ── */
.agent-console {
  display: flex;
  flex-direction: column;
  height: 100vh;
  overflow: hidden;
  background: #f3f4f6;
}

/* ── Header compacto ── */
.console-header {
  flex-shrink: 0;
  padding: 0.4rem 1rem;
  background: #fff;
  border-bottom: 1px solid #e5e7eb;
  box-shadow: 0 1px 3px rgba(0,0,0,.06);
}

:global(.dark) .console-header {
  background: #1f2937;
  border-color: #374151;
}

/* ── Pantalla de login centrada ── */
.login-screen {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 1rem;
}

/* ── Zona principal ── */
.console-main {
  flex: 1;
  overflow: hidden;
  min-height: 0;
}

/* ── Grid de 3 columnas: izq(290px) | centro(1fr) | der(320px) ── */
.console-grid {
  display: grid;
  grid-template-columns: 290px 1fr 320px;
  height: 100%;
  overflow: hidden;
}

/* ── Columna izquierda: softphone ── */
.console-left {
  display: flex;
  flex-direction: column;
  gap: 0;
  overflow-y: auto;
  overflow-x: hidden;
  background: #fff;
  border-right: 1px solid #e5e7eb;
  scrollbar-width: thin;
}

:global(.dark) .console-left {
  background: #1f2937;
  border-color: #374151;
}

/* ── Columna central: tabs de trabajo ── */
.console-center {
  display: flex;
  flex-direction: column;
  padding: 0.75rem;
  overflow-y: auto;
  overflow-x: hidden;
  background: #f9fafb;
  scrollbar-width: thin;
}

:global(.dark) .console-center {
  background: #111827;
}

/* ── Columna derecha: disposición + notas ── */
.console-right {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  padding: 0.5rem;
  overflow-y: auto;
  overflow-x: hidden;
  background: #fff;
  border-left: 1px solid #e5e7eb;
  scrollbar-width: thin;
}

/* Evitar que los hijos se encojan y corten su contenido */
.console-right > * {
  flex-shrink: 0;
}

:global(.dark) .console-right {
  background: #1f2937;
  border-color: #374151;
}

/* Scrollbar fina en webkit */
.console-left::-webkit-scrollbar,
.console-center::-webkit-scrollbar,
.console-right::-webkit-scrollbar {
  width: 4px;
}
.console-left::-webkit-scrollbar-track,
.console-center::-webkit-scrollbar-track,
.console-right::-webkit-scrollbar-track {
  background: transparent;
}
.console-left::-webkit-scrollbar-thumb,
.console-center::-webkit-scrollbar-thumb,
.console-right::-webkit-scrollbar-thumb {
  background: #d1d5db;
  border-radius: 4px;
}
</style>
