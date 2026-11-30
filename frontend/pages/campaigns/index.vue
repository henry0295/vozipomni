<template>
  <div>
    <div class="mb-8 flex items-center justify-between">
      <div>
        <h1 class="text-3xl font-bold text-gray-900">Campañas</h1>
        <p class="text-gray-600 mt-2">Gestión de campañas de marcación</p>
      </div>
      <UButton icon="i-heroicons-plus" size="lg" @click="openCreateModal">
        Nueva Campaña
      </UButton>
    </div>

    <UAlert v-if="error" color="red" icon="i-heroicons-exclamation-triangle" class="mb-6">
      {{ error }}
    </UAlert>

    <UCard v-if="loading" class="flex justify-center items-center py-12 mb-6">
      <div class="text-center space-y-2">
        <UIcon name="i-heroicons-arrow-path" class="w-8 h-8 animate-spin mx-auto" />
        <p class="text-gray-500">Cargando campañas...</p>
      </div>
    </UCard>

    <!-- Tabs de estado -->
    <UTabs :items="tabs" v-model="activeTab" class="mb-6" />

    <!-- Grid de campañas -->
    <div v-if="!loading && filteredCampaigns.length" class="grid grid-cols-1 lg:grid-cols-2 gap-6">
      <UCard v-for="campaign in filteredCampaigns" :key="campaign.id">
        <template #header>
          <div class="flex items-center justify-between">
            <div>
              <h3 class="text-xl font-semibold text-gray-900">{{ campaign.name }}</h3>
              <p class="text-sm text-gray-600 mt-1">{{ campaign.description }}</p>
            </div>
            <UBadge :color="getStatusColor(campaign.status)">
              {{ campaign.statusLabel }}
            </UBadge>
          </div>
        </template>

        <div class="space-y-4">
          <div class="flex items-center justify-between text-sm">
            <span class="text-gray-600">Tipo</span>
            <UBadge color="blue" variant="soft">{{ campaign.typeLabel }}</UBadge>
          </div>

          <div>
            <div class="flex justify-between text-sm mb-2">
              <span class="text-gray-600">Progreso</span>
              <span class="font-medium text-gray-900">
                {{ campaign.contactsCalled }} / {{ campaign.contactsTotal }}
              </span>
            </div>
            <div class="w-full bg-gray-200 rounded-full h-2">
              <div
                class="bg-sky-500 h-2 rounded-full transition-all"
                :style="{ width: `${campaign.contactsTotal ? (campaign.contactsCalled / campaign.contactsTotal) * 100 : 0}%` }"
              />
            </div>
          </div>

          <div class="grid grid-cols-2 gap-4 pt-4 border-t border-gray-200">
            <div>
              <p class="text-sm text-gray-600">Tasa de éxito</p>
              <p class="text-2xl font-bold text-green-600">{{ campaign.successRate }}%</p>
            </div>
            <div>
              <p class="text-sm text-gray-600">Contactos restantes</p>
              <p class="text-2xl font-bold text-gray-900">
                {{ campaign.contactsTotal - campaign.contactsCalled }}
              </p>
            </div>
          </div>
        </div>

        <template #footer>
          <div class="flex gap-2">
            <UButton
              v-if="campaign.status === 'active'"
              color="orange"
              variant="outline"
              :loading="actionLoading === campaign.id"
              block
              @click="pauseCampaign(campaign)"
            >
              Pausar
            </UButton>
            <UButton
              v-else-if="campaign.status === 'paused'"
              color="green"
              variant="outline"
              :loading="actionLoading === campaign.id"
              block
              @click="resumeCampaign(campaign)"
            >
              Reanudar
            </UButton>
            <UButton
              v-else-if="campaign.status === 'draft'"
              color="blue"
              variant="outline"
              :loading="actionLoading === campaign.id"
              block
              @click="startCampaign(campaign)"
            >
              Iniciar
            </UButton>
            <UButton
              color="gray"
              variant="outline"
              block
              @click="navigateTo(`/campaigns/${campaign.id}`)"
            >
              Ver detalles
            </UButton>
          </div>
        </template>
      </UCard>
    </div>

    <div v-else-if="!loading" class="text-sm text-gray-500 py-8 text-center">
      No hay campañas configuradas
    </div>

    <!-- ============================== -->
    <!-- MODAL: NUEVA CAMPAÑA           -->
    <!-- ============================== -->
    <UModal v-model="showCreateModal" :prevent-close="saving" :ui="{ width: 'sm:max-w-5xl' }">
      <UCard>
        <template #header>
          <div class="flex items-center justify-between">
            <h3 class="text-lg font-semibold">Nueva Campaña</h3>
            <UButton icon="i-heroicons-x-mark" color="gray" variant="ghost" @click="showCreateModal = false" />
          </div>
        </template>

        <!-- Tabs de secciones -->
        <UTabs :items="campaignTabs" v-model="activeCampaignTab">
          <!-- ===== TAB 1: INFORMACIÓN BÁSICA ===== -->
          <template #basica>
            <div class="space-y-5 py-4">
              <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
                <UFormGroup label="Nombre de la Campaña" required class="col-span-2">
                  <UInput v-model="newCampaign.name" placeholder="Nombre descriptivo de la campaña" />
                </UFormGroup>

                <UFormGroup label="Descripción" class="col-span-2">
                  <UTextarea v-model="newCampaign.description" placeholder="Descripción opcional" :rows="3" />
                </UFormGroup>

                <UFormGroup label="Tipo de Campaña" required>
                  <USelectMenu
                    v-model="newCampaign.campaign_type"
                    :options="campaignTypeOptions"
                    value-attribute="value"
                    option-attribute="label"
                  />
                </UFormGroup>

                <UFormGroup label="Tipo de Marcación" required>
                  <USelectMenu
                    v-model="newCampaign.dialer_type"
                    :options="availableDialerTypeOptions"
                    value-attribute="value"
                    option-attribute="label"
                    :disabled="newCampaign.campaign_type === 'inbound'"
                    :placeholder="newCampaign.campaign_type === 'inbound' ? 'No aplica para campañas entrantes' : 'Seleccionar tipo de marcación'"
                  />
                </UFormGroup>
              </div>

              <!-- Alertas explicativas -->
              <div class="grid grid-cols-1 md:grid-cols-2 gap-3">
                <UAlert 
                  :icon="selectedCampaignTypeInfo.icon"
                  :color="selectedCampaignTypeInfo.color"
                  variant="subtle"
                  :title="selectedCampaignTypeInfo.title"
                  :description="selectedCampaignTypeInfo.description"
                />
                <UAlert 
                  :icon="selectedDialerTypeInfo.icon"
                  :color="selectedDialerTypeInfo.color"
                  variant="subtle"
                  :title="selectedDialerTypeInfo.title"
                  :description="selectedDialerTypeInfo.description"
                />
              </div>

              <UAlert
                v-if="combinationHint"
                icon="i-heroicons-shield-check"
                color="yellow"
                variant="subtle"
                :description="combinationHint"
              />
            </div>
          </template>

          <!-- ===== TAB 2: RECURSOS ===== -->
          <template #recursos>
            <div class="space-y-5 py-4">
              <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
                <UFormGroup label="Cola (ACD)" help="Cola de agentes para esta campaña">
                  <USelectMenu
                    v-model="newCampaign.queue"
                    :options="queueOptions"
                    value-attribute="value"
                    option-attribute="label"
                    placeholder="Seleccionar cola"
                  />
                </UFormGroup>

                <UFormGroup label="Lista de Contactos" help="Base de datos a marcar">
                  <USelectMenu
                    v-model="newCampaign.contact_list"
                    :options="contactListOptions"
                    value-attribute="value"
                    option-attribute="label"
                    placeholder="Seleccionar lista"
                  />
                </UFormGroup>
              </div>

              <UFormGroup label="Agentes asignados" help="Si la campaña tiene cola, estos agentes se agregan también a la cola (para quitarlos de la cola edítela en Colas)">
                <USelectMenu
                  v-model="newCampaign.agent_ids"
                  :options="agentOptions"
                  multiple
                  searchable
                  value-attribute="value"
                  option-attribute="label"
                  placeholder="Seleccionar agentes"
                />
              </UFormGroup>

              <UAlert 
                icon="i-heroicons-information-circle" 
                color="blue" 
                variant="subtle"
                description="Asegúrate de tener una cola con agentes asignados y una lista de contactos cargada antes de iniciar la campaña."
              />
            </div>
          </template>

          <!-- ===== TAB 3: PROGRAMACIÓN ===== -->
          <template #programacion>
            <div class="space-y-5 py-4">
              <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
                <UFormGroup label="Fecha de Inicio" help="Cuándo inicia la campaña">
                  <UInput v-model="newCampaign.start_date" type="date" />
                </UFormGroup>

                <UFormGroup label="Fecha de Fin" help="Cuándo finaliza la campaña">
                  <UInput v-model="newCampaign.end_date" type="date" />
                </UFormGroup>
              </div>

              <UAlert 
                icon="i-heroicons-calendar" 
                color="yellow" 
                variant="subtle"
                description="Puedes dejar las fechas vacías para campaña indefinida. La campaña se pausará automáticamente al llegar a la fecha de fin."
              />
            </div>
          </template>

          <!-- ===== TAB 4: CONFIGURACIÓN AVANZADA ===== -->
          <template #avanzado>
            <div class="space-y-5 py-4">
              <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
                <UFormGroup label="Llamadas Simultáneas Máx." help="Cuántas llamadas en paralelo">
                  <UInput v-model.number="newCampaign.max_concurrent_calls" type="number" min="1" max="100" />
                </UFormGroup>

                <UFormGroup label="Intentos por Contacto" help="Reintentos antes de marcar como fallido">
                  <UInput v-model.number="newCampaign.max_attempts" type="number" min="1" max="10" />
                </UFormGroup>
              </div>

              <UAlert 
                icon="i-heroicons-cog" 
                color="purple" 
                variant="subtle"
                title="Configuración de Rendimiento"
                description="Ajusta las llamadas simultáneas según tu capacidad de agentes y líneas disponibles. Más llamadas = mayor throughput pero requiere más recursos."
              />

              <!-- Detección de contestador (AMD) -->
              <div class="rounded-lg border border-gray-200 p-4 space-y-3">
                <UCheckbox v-model="newCampaign.amd_enabled" :disabled="newCampaign.dialer_type !== 'predictive'"
                           label="Detectar contestador automático (AMD)" />
                <p class="text-xs text-gray-500">
                  Solo en marcación predictiva: las llamadas atendidas por un buzón de voz no se pasan a los agentes.
                  Las personas que tardan en hablar pueden detectarse como contestador; revisa los resultados en los reportes.
                </p>
                <div v-if="newCampaign.amd_enabled" class="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <UFormGroup label="Si es contestador">
                    <USelect v-model="newCampaign.amd_action" :options="[{ label: 'Colgar', value: 'hangup' }, { label: 'Dejar mensaje grabado', value: 'message' }]" />
                  </UFormGroup>
                  <UFormGroup v-if="newCampaign.amd_action === 'message'" label="Audio del mensaje" help="Nombre en Asterisk sin extensión, ej: custom/mensaje-campana">
                    <UInput v-model="newCampaign.amd_message" placeholder="custom/mensaje-campana" />
                  </UFormGroup>
                </div>
              </div>
            </div>
          </template>
        </UTabs>

        <template #footer>
          <div class="flex justify-end gap-3">
            <UButton color="gray" variant="outline" :disabled="saving" @click="showCreateModal = false">
              Cancelar
            </UButton>
            <UButton color="sky" :loading="saving" @click="createCampaignAction">
              Crear Campaña
            </UButton>
          </div>
        </template>
      </UCard>
    </UModal>
  </div>
</template>

<script setup lang="ts">
import { watch } from 'vue'

definePageMeta({ middleware: ['auth'] })

const toast = useToast()
const { errorMessage: apiErrorText } = useHttp()
const showCreateModal = ref(false)
const activeTab = ref(0)
const activeCampaignTab = ref(0)
const loading = ref(false)
const saving = ref(false)
const error = ref<string | null>(null)
const actionLoading = ref<number | null>(null)

const tabs = [
  { label: 'Activas', value: 'active' },
  { label: 'Pausadas', value: 'paused' },
  { label: 'Finalizadas', value: 'finished' },
  { label: 'Todas', value: 'all' }
]

// Tabs del modal de creación
const campaignTabs = [
  { slot: 'basica', label: 'Información Básica', icon: 'i-heroicons-information-circle' },
  { slot: 'recursos', label: 'Recursos', icon: 'i-heroicons-user-group' },
  { slot: 'programacion', label: 'Programación', icon: 'i-heroicons-calendar' },
  { slot: 'avanzado', label: 'Configuración Avanzada', icon: 'i-heroicons-cog' }
]

const emptyForm = () => ({
  name: '',
  description: '',
  campaign_type: 'outbound',
  dialer_type: 'progressive',
  queue: null as number | null,
  contact_list: null as number | null,
  start_date: '',
  end_date: '',
  max_concurrent_calls: 5,
  max_attempts: 3,
  amd_enabled: false,
  amd_action: 'hangup',
  amd_message: '',
  agent_ids: [] as number[],
})

const newCampaign = ref(emptyForm())

const campaignTypeOptions = [
  { label: 'Saliente', value: 'outbound' },
  { label: 'Entrante', value: 'inbound' },
  { label: 'Manual', value: 'manual' },
  { label: 'Preview', value: 'preview' },
]

const dialerTypeOptions = [
  { label: 'Progresivo', value: 'progressive' },
  { label: 'Predictivo', value: 'predictive' },
  { label: 'Manual', value: 'manual' },
  { label: 'Preview', value: 'preview' },
]

const campaignDialerCompatibility: Record<string, string[]> = {
  inbound: [],
  outbound: ['progressive', 'predictive'],
  manual: ['manual'],
  preview: ['preview'],
}

const campaignTypeInfoMap: Record<string, { title: string; description: string; icon: string; color: 'blue' | 'green' | 'yellow' | 'purple' | 'orange' | 'red' | 'gray' }> = {
  outbound: {
    title: 'Campaña Saliente (Outbound)',
    description: 'El sistema o el agente origina llamadas hacia los contactos de una lista.',
    icon: 'i-heroicons-phone-arrow-up-right',
    color: 'blue'
  },
  inbound: {
    title: 'Campaña Entrante (Inbound)',
    description: 'Gestiona llamadas entrantes desde DIDs/rutas. Los agentes atienden tráfico que llega al ACD.',
    icon: 'i-heroicons-phone-arrow-down-left',
    color: 'green'
  },
  manual: {
    title: 'Campaña Manual',
    description: 'El agente decide cuándo marcar cada contacto. Máximo control operativo y menor automatización.',
    icon: 'i-heroicons-hand-raised',
    color: 'orange'
  },
  preview: {
    title: 'Campaña Preview',
    description: 'El agente revisa el contacto antes de marcar; ideal para procesos consultivos o de alta calidad.',
    icon: 'i-heroicons-eye',
    color: 'purple'
  }
}

const dialerTypeInfoMap: Record<string, { title: string; description: string; icon: string; color: 'blue' | 'green' | 'yellow' | 'purple' | 'orange' | 'red' | 'gray' }> = {
  progressive: {
    title: 'Marcación Progresiva',
    description: 'Marca automáticamente cuando hay agentes disponibles. Balance entre productividad y experiencia.',
    icon: 'i-heroicons-bolt',
    color: 'green'
  },
  predictive: {
    title: 'Marcación Predictiva',
    description: 'Marca anticipando disponibilidad de agentes para maximizar volumen. Requiere control de abandono.',
    icon: 'i-heroicons-chart-bar-square',
    color: 'blue'
  },
  manual: {
    title: 'Marcación Manual',
    description: 'No hay marcado automático. El agente marca contacto por contacto desde la interfaz.',
    icon: 'i-heroicons-hand-raised',
    color: 'orange'
  },
  preview: {
    title: 'Marcación Preview',
    description: 'Presenta datos del contacto antes de marcar para decisiones más precisas del agente.',
    icon: 'i-heroicons-eye',
    color: 'purple'
  }
}

const selectedCampaignTypeInfo = computed(() => {
  return campaignTypeInfoMap[newCampaign.value.campaign_type] || campaignTypeInfoMap.outbound
})

const selectedDialerTypeInfo = computed(() => {
  if (newCampaign.value.campaign_type === 'inbound') {
    return {
      title: 'Sin Marcador (No aplica)',
      description: 'Las campañas entrantes no originan llamadas, por lo tanto no usan tipo de marcación.',
      icon: 'i-heroicons-phone-arrow-down-left',
      color: 'gray' as const,
    }
  }

  return dialerTypeInfoMap[newCampaign.value.dialer_type] || dialerTypeInfoMap.progressive
})

const availableDialerTypeOptions = computed(() => {
  const allowed = campaignDialerCompatibility[newCampaign.value.campaign_type] || []
  return dialerTypeOptions.filter(option => allowed.includes(option.value))
})

const combinationHint = computed(() => {
  const type = newCampaign.value.campaign_type
  if (type === 'inbound') {
    return 'Campaña Entrante: el tipo de marcación no aplica y se guardará vacío.'
  }
  if (type === 'manual') {
    return 'Campaña Manual: solo admite marcación manual.'
  }
  if (type === 'preview') {
    return 'Campaña Preview: solo admite marcador preview.'
  }
  if (type === 'outbound') {
    return 'Campaña Saliente: admite Progresivo o Predictivo.'
  }
  return ''
})

const queueOptions = ref<{ label: string; value: number }[]>([])
const contactListOptions = ref<{ label: string; value: number }[]>([])
const agentOptions = ref<{ label: string; value: number }[]>([])
const campaigns = ref<any[]>([])

const filteredCampaigns = computed(() => {
  const tabValue = tabs[activeTab.value].value
  if (tabValue === 'all') return campaigns.value
  return campaigns.value.filter(c => c.status === tabValue)
})

const getStatusColor = (status: string) => {
  const colors: Record<string, string> = {
    active: 'green', paused: 'orange', completed: 'blue', draft: 'gray', finished: 'blue'
  }
  return colors[status] || 'gray'
}

const { apiFetch } = useApi()

function authHeaders() {
  const token = localStorage.getItem('auth_token')
  return token ? { Authorization: `Bearer ${token}` } : {}
}

const typeLabels: Record<string, string> = {
  predictive: 'Predictivo', progressive: 'Progresivo', preview: 'Preview',
  manual: 'Manual', inbound: 'Entrante', outbound: 'Saliente'
}

const statusLabels: Record<string, string> = {
  active: 'Activa', paused: 'Pausada', finished: 'Finalizada',
  draft: 'Borrador', completed: 'Completada'
}

const loadCampaigns = async () => {
  loading.value = true
  error.value = null
  const { data, error: fetchError } = await apiFetch<any>('/campaigns/')
  if (fetchError.value) {
    error.value = 'Error al cargar campañas'
    campaigns.value = []
  } else {
    const raw = data.value
    const list = Array.isArray(raw) ? raw : (raw?.results || [])
    campaigns.value = list.map((campaign: any) => ({
      id: campaign.id,
      name: campaign.name,
      description: campaign.description,
      type: campaign.dialer_type || campaign.campaign_type,
      typeLabel: typeLabels[campaign.dialer_type || campaign.campaign_type] || (campaign.dialer_type || campaign.campaign_type),
      status: campaign.status,
      statusLabel: statusLabels[campaign.status] || campaign.status,
      contactsTotal: campaign.total_contacts || 0,
      contactsCalled: campaign.contacted || 0,
      successRate: campaign.success_rate || 0,
      startDate: campaign.start_date,
      endDate: campaign.end_date
    }))
  }
  loading.value = false
}

const loadOptions = async () => {
  const [queuesRes, listsRes] = await Promise.all([
    $fetch<any>('/api/queues/', { headers: authHeaders() }),
    $fetch<any>('/api/contact-lists/', { headers: authHeaders() }),
  ])
  const queues = Array.isArray(queuesRes) ? queuesRes : (queuesRes?.results ?? [])
  const lists = Array.isArray(listsRes) ? listsRes : (listsRes?.results ?? [])
  queueOptions.value = queues.map((q: any) => ({ label: q.name, value: q.id }))
  contactListOptions.value = lists.map((l: any) => ({ label: l.name, value: l.id }))

  // Agentes (paginado DRF: se recorren las páginas)
  const agents: any[] = []
  try {
    for (let page = 1; page <= 20; page++) {
      const res = await $fetch<any>('/api/agents/', { headers: authHeaders(), query: { page } })
      if (Array.isArray(res)) {
        agents.push(...res)
        break
      }
      agents.push(...(res?.results ?? []))
      if (!res?.next) break
    }
  } catch (err) {
    console.error('Error loading agents:', err)
  }
  agentOptions.value = agents.map((a: any) => ({
    label: `${a.user_details?.name || a.agent_id} (${a.sip_extension})`,
    value: a.id
  }))
}

const openCreateModal = () => {
  newCampaign.value = emptyForm()
  enforceCampaignDialerCompatibility()
  showCreateModal.value = true
}

const enforceCampaignDialerCompatibility = () => {
  const allowed = campaignDialerCompatibility[newCampaign.value.campaign_type] || []
  if (allowed.length === 0) {
    newCampaign.value.dialer_type = null as any
    return
  }

  if (!allowed.includes(newCampaign.value.dialer_type)) {
    newCampaign.value.dialer_type = allowed[0] as any
  }
}

const createCampaignAction = async () => {
  if (!newCampaign.value.name) {
    toast.add({ title: 'El nombre es requerido', color: 'orange' })
    return
  }
  saving.value = true
  try {
    enforceCampaignDialerCompatibility()

    const payload: any = { ...newCampaign.value }
    if (!payload.queue) delete payload.queue
    if (!payload.contact_list) delete payload.contact_list
    if (!payload.start_date) delete payload.start_date
    if (!payload.end_date) delete payload.end_date
    if (payload.campaign_type === 'inbound') {
      delete payload.dialer_type
    }
    // El formulario usa max_attempts; el modelo se llama max_retries
    payload.max_retries = payload.max_attempts
    if (payload.dialer_type !== 'predictive') payload.amd_enabled = false

    await $fetch('/api/campaigns/', {
      method: 'POST',
      headers: authHeaders(),
      body: payload,
    })
    toast.add({ title: 'Campaña creada exitosamente', color: 'green' })
    showCreateModal.value = false
    await loadCampaigns()
  } catch (err: any) {
    // Mostrar el motivo real que devuelve el backend (antes solo se veía un error genérico)
    toast.add({ title: 'No se pudo crear la campaña', description: apiErrorText(err), color: 'red', timeout: 8000 })
  } finally {
    saving.value = false
  }
}

watch(() => newCampaign.value.campaign_type, () => {
  enforceCampaignDialerCompatibility()
})

const pauseCampaign = async (campaign: any) => {
  actionLoading.value = campaign.id
  try {
    await $fetch(`/api/campaigns/${campaign.id}/pause/`, { method: 'POST', headers: authHeaders() })
    campaign.status = 'paused'
    campaign.statusLabel = 'Pausada'
    toast.add({ title: `Campaña "${campaign.name}" pausada`, color: 'orange' })
  } catch (err: any) {
    toast.add({ title: 'Error al pausar campaña', description: apiErrorText(err), color: 'red' })
  } finally {
    actionLoading.value = null
  }
}

const resumeCampaign = async (campaign: any) => {
  actionLoading.value = campaign.id
  try {
    await $fetch(`/api/campaigns/${campaign.id}/start/`, { method: 'POST', headers: authHeaders() })
    campaign.status = 'active'
    campaign.statusLabel = 'Activa'
    toast.add({ title: `Campaña "${campaign.name}" reanudada`, color: 'green' })
  } catch (err: any) {
    toast.add({ title: 'Error al reanudar campaña', description: apiErrorText(err), color: 'red' })
  } finally {
    actionLoading.value = null
  }
}

const startCampaign = async (campaign: any) => {
  actionLoading.value = campaign.id
  try {
    await $fetch(`/api/campaigns/${campaign.id}/start/`, { method: 'POST', headers: authHeaders() })
    campaign.status = 'active'
    campaign.statusLabel = 'Activa'
    toast.add({ title: `Campaña "${campaign.name}" iniciada`, color: 'green' })
  } catch (err: any) {
    toast.add({ title: 'Error al iniciar campaña', description: apiErrorText(err), color: 'red' })
  } finally {
    actionLoading.value = null
  }
}

onMounted(() => {
  loadCampaigns()
  loadOptions()
})
</script>
