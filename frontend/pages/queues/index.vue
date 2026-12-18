<template>
  <div class="space-y-6">
    <div class="flex justify-between items-center">
      <h1 class="text-3xl font-bold">Colas de Llamadas</h1>
      <div class="flex gap-2">
        <UButton
          v-if="error"
          icon="i-heroicons-arrow-path"
          @click="loadQueues"
          :loading="loading"
        >
          Reintentar
        </UButton>
        <UButton
          icon="i-heroicons-plus"
          color="primary"
          @click="openCreateModal"
          :disabled="loading"
        >
          Nueva Cola
        </UButton>
      </div>
    </div>

    <!-- Estado de carga/error -->
    <UAlert v-if="error" color="red" icon="i-heroicons-exclamation-triangle">
      {{ error }}
    </UAlert>

    <UCard v-if="loading" class="flex justify-center items-center py-12">
      <div class="text-center space-y-2">
        <UIcon name="i-heroicons-arrow-path" class="w-8 h-8 animate-spin mx-auto" />
        <p class="text-gray-500">Cargando colas...</p>
      </div>
    </UCard>

    <!-- Filtros -->
    <UCard v-if="!loading" class="divide-y">
      <template #header>
        <div class="flex gap-2">
          <UInput
            v-model="searchQuery"
            placeholder="Buscar por nombre o extensión..."
            icon="i-heroicons-magnifying-glass"
          />
          <USelect
            v-model="strategyFilter"
            :options="[
              { label: 'Todas', value: '' },
              { label: 'Ring All', value: 'ringall' },
              { label: 'Least Recent', value: 'leastrecent' },
              { label: 'Fewest Calls', value: 'fewestcalls' },
              { label: 'Random', value: 'random' },
              { label: 'Round Robin', value: 'rrmemory' },
              { label: 'Linear', value: 'linear' }
            ]"
            option-attribute="label"
            value-attribute="value"
            placeholder="Filtrar por estrategia"
          />
          <USelect
            v-model="statusFilter"
            :options="[
              { label: 'Todas', value: '' },
              { label: 'Activas', value: 'true' },
              { label: 'Inactivas', value: 'false' }
            ]"
            option-attribute="label"
            value-attribute="value"
            placeholder="Filtrar por estado"
          />
        </div>
      </template>

      <!-- Tabla -->
      <div class="overflow-x-auto">
        <table class="w-full text-sm">
          <thead class="bg-gray-50 dark:bg-gray-900">
            <tr>
              <th class="px-4 py-3 text-left font-semibold">Nombre</th>
              <th class="px-4 py-3 text-left font-semibold">Extensión</th>
              <th class="px-4 py-3 text-left font-semibold">Estrategia</th>
              <th class="px-4 py-3 text-left font-semibold">Timeout</th>
              <th class="px-4 py-3 text-left font-semibold">Máx. Espera</th>
              <th class="px-4 py-3 text-left font-semibold">Agentes</th>
              <th class="px-4 py-3 text-left font-semibold">Estado</th>
              <th class="px-4 py-3 text-center font-semibold">Acciones</th>
            </tr>
          </thead>
          <tbody class="divide-y">
            <tr v-for="queue in filteredQueues" :key="queue.id" class="hover:bg-gray-50 dark:hover:bg-gray-800">
              <td class="px-4 py-3 font-semibold">{{ queue.name }}</td>
              <td class="px-4 py-3 font-mono">{{ queue.extension }}</td>
              <td class="px-4 py-3">
                <UBadge color="blue" variant="subtle">{{ getStrategyLabel(queue.strategy) }}</UBadge>
              </td>
              <td class="px-4 py-3">{{ queue.timeout }}s</td>
              <td class="px-4 py-3">{{ queue.max_wait_time }}s</td>
              <td class="px-4 py-3">{{ queue.agent_ids?.length || 0 }}</td>
              <td class="px-4 py-3">
                <UBadge :color="queue.is_active ? 'green' : 'gray'" variant="subtle">
                  {{ queue.is_active ? 'Activa' : 'Inactiva' }}
                </UBadge>
              </td>
              <td class="px-4 py-3 text-center">
                <UButton
                  variant="ghost"
                  icon="i-heroicons-pencil"
                  size="sm"
                  @click="editQueue(queue)"
                />
                <UButton
                  variant="ghost"
                  icon="i-heroicons-trash"
                  color="red"
                  size="sm"
                  @click="deleteQueue(queue.id)"
                />
              </td>
            </tr>
            <tr v-if="filteredQueues.length === 0 && !loading">
              <td colspan="8" class="px-4 py-8 text-center text-gray-500">
                No hay colas configuradas
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </UCard>

    <!-- ============================== -->
    <!-- MODAL CREAR/EDITAR COLA        -->
    <!-- ============================== -->
    <UModal v-model="isModalOpen" :ui="{ width: 'sm:max-w-5xl' }">
      <UCard>
        <template #header>
          <div class="flex items-center justify-between">
            <h3 class="text-lg font-semibold">
              {{ editingId ? 'Editar Cola' : 'Nueva Cola de Llamadas' }}
            </h3>
            <UButton icon="i-heroicons-x-mark" color="gray" variant="ghost" @click="isModalOpen = false" />
          </div>
        </template>

        <!-- Tabs de secciones -->
        <UTabs :items="queueTabs" v-model="activeQueueTab">
          <!-- ===== TAB 1: INFORMACIÓN BÁSICA ===== -->
          <template #basica>
            <div class="space-y-5 py-4">
              <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
                <UFormGroup label="Nombre de la Cola" required help="Nombre descriptivo para la cola">
                  <UInput v-model="form.name" placeholder="Soporte General" />
                </UFormGroup>

                <UFormGroup label="Extensión" required help="Número para acceder a la cola">
                  <UInput v-model="form.extension" placeholder="500" />
                </UFormGroup>
              </div>

              <UFormGroup label="Descripción">
                <UTextarea v-model="form.description" placeholder="Descripción de la cola" :rows="3" />
              </UFormGroup>

              <!-- Estrategia de distribución -->
              <UFormGroup label="Estrategia de Distribución" required help="Cómo se distribuyen las llamadas entre agentes">
                <USelectMenu
                  v-model="form.strategy"
                  :options="strategyOptions"
                  value-attribute="value"
                  option-attribute="label"
                />
              </UFormGroup>

              <!-- Descripción de estrategias -->
              <div class="grid grid-cols-1 md:grid-cols-2 gap-3">
                <UAlert 
                  icon="i-heroicons-bell-alert" 
                  color="purple" 
                  variant="subtle"
                  title="Ring All"
                  description="Timbran todos los agentes simultáneamente. El primero en contestar toma la llamada."
                />
                <UAlert 
                  icon="i-heroicons-arrow-path" 
                  color="blue" 
                  variant="subtle"
                  title="Round Robin"
                  description="Distribución circular con memoria. Recuerda el último agente que contestó."
                />
                <UAlert 
                  icon="i-heroicons-chart-bar" 
                  color="green" 
                  variant="subtle"
                  title="Fewest Calls"
                  description="Prioriza al agente con menos llamadas atendidas."
                />
                <UAlert 
                  icon="i-heroicons-clock" 
                  color="orange" 
                  variant="subtle"
                  title="Least Recent"
                  description="Llama al agente que más tiempo lleva sin atender una llamada."
                />
              </div>

              <div class="flex items-center space-x-4 pt-2">
                <UCheckbox v-model="form.is_active" label="Cola Activa" />
              </div>
            </div>
          </template>

          <!-- ===== TAB 2: TIEMPOS Y LÍMITES ===== -->
          <template #tiempos>
            <div class="space-y-5 py-4">
              <!-- Tiempos de timbre -->
              <div class="border border-gray-200 rounded-lg p-4 space-y-4">
                <div class="flex items-center space-x-2">
                  <UIcon name="i-heroicons-clock" class="text-blue-500" />
                  <h4 class="font-medium text-gray-800">Tiempos de Timbre</h4>
                </div>

                <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <UFormGroup label="Timeout (segundos)" help="Tiempo que timbra en cada agente">
                    <UInput v-model.number="form.timeout" type="number" min="5" max="300" />
                  </UFormGroup>

                  <UFormGroup label="Reintentar (segundos)" help="Pausa antes de volver a intentar">
                    <UInput v-model.number="form.retry" type="number" min="0" max="60" />
                  </UFormGroup>
                </div>

                <UAlert 
                  icon="i-heroicons-information-circle" 
                  color="blue" 
                  variant="subtle"
                  description="Timeout: tiempo que suena en cada agente (30s recomendado). Retry: pausa entre intentos (5s recomendado)."
                />
              </div>

              <!-- Límites -->
              <div class="border border-gray-200 rounded-lg p-4 space-y-4">
                <div class="flex items-center space-x-2">
                  <UIcon name="i-heroicons-shield-check" class="text-green-500" />
                  <h4 class="font-medium text-gray-800">Límites de Cola</h4>
                </div>

                <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <UFormGroup label="Tiempo Máximo de Espera (seg)" help="0 = sin límite">
                    <UInput v-model.number="form.max_wait_time" type="number" min="0" max="3600" />
                  </UFormGroup>

                  <UFormGroup label="Máximo de Llamadas en Cola" help="0 = ilimitado">
                    <UInput v-model.number="form.max_callers" type="number" min="0" />
                  </UFormGroup>
                </div>

                <UAlert 
                  icon="i-heroicons-exclamation-triangle" 
                  color="yellow" 
                  variant="subtle"
                  description="Si se supera el tiempo o número máximo, la llamada seguirá el enrutamiento de overflow configurado."
                />
              </div>

              <!-- Service Level y Wrap-up -->
              <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
                <UFormGroup label="Nivel de Servicio (seg)" help="Meta de tiempo de respuesta para métricas">
                  <UInput v-model.number="form.service_level" type="number" min="0" />
                </UFormGroup>

                <UFormGroup label="Wrap-up Time (seg)" help="Tiempo post-llamada antes de recibir otra">
                  <UInput v-model.number="form.wrap_up_time" type="number" min="0" />
                </UFormGroup>
              </div>
            </div>
          </template>

          <!-- ===== TAB 3: ANUNCIOS Y MÚSICA ===== -->
          <template #anuncios>
            <div class="space-y-5 py-4">
              <!-- Anuncios -->
              <div class="border border-blue-200 bg-blue-50 rounded-lg p-4 space-y-4">
                <div class="flex items-center space-x-2">
                  <UIcon name="i-heroicons-speaker-wave" class="text-blue-600" />
                  <h4 class="font-medium text-blue-800">Configuración de Anuncios</h4>
                </div>

                <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <UFormGroup label="Frecuencia de Anuncios (seg)" help="0 = sin anuncios">
                    <UInput v-model.number="form.announce_frequency" type="number" min="0" />
                  </UFormGroup>

                  <UFormGroup label="Anuncios Periódicos (seg)" help="Frecuencia de anuncios repetitivos">
                    <UInput v-model.number="form.periodic_announce_frequency" type="number" min="0" />
                  </UFormGroup>
                </div>

                <div class="flex items-center space-x-4">
                  <UCheckbox v-model="form.announce_holdtime" label="Anunciar tiempo de espera estimado" />
                </div>

                <UAlert 
                  icon="i-heroicons-information-circle" 
                  color="blue" 
                  variant="subtle"
                  description="Los anuncios periódicos informan al cliente sobre su posición en cola y tiempo estimado de espera."
                />
              </div>

              <!-- Música en espera -->
              <div class="border border-gray-200 rounded-lg p-4 space-y-4">
                <div class="flex items-center space-x-2">
                  <UIcon name="i-heroicons-musical-note" class="text-purple-500" />
                  <h4 class="font-medium text-gray-800">Música en Espera</h4>
                </div>

                <UFormGroup label="Clase de MOH" help="Categoría de música on hold">
                  <UInput v-model="form.music_on_hold" placeholder="default" />
                </UFormGroup>

                <UAlert 
                  icon="i-heroicons-musical-note" 
                  color="purple" 
                  variant="subtle"
                  description="La música en espera se reproduce mientras el llamante aguarda a ser atendido. Puedes configurar clases personalizadas en /var/lib/asterisk/moh/"
                />
              </div>

              <!-- Encuesta CSAT -->
              <div class="border border-gray-200 rounded-lg p-4 space-y-4">
                <div class="flex items-center justify-between">
                  <div>
                    <h4 class="font-medium text-gray-800">Encuesta de satisfacción (CSAT)</h4>
                    <p class="text-sm text-gray-500">Cuando el agente cuelga, el cliente califica la atención marcando de 1 a 5.</p>
                  </div>
                  <UToggle v-model="form.csat_enabled" />
                </div>
                <div v-if="form.csat_enabled" class="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <UFormGroup label="Audio de la encuesta" required help="Ej: «Califique la atención de 1 a 5». Súbalo en IVR > Carga de audio.">
                    <USelectMenu v-if="audioOptions.length" v-model="form.csat_prompt" :options="audioOptions"
                                 value-attribute="value" option-attribute="label" searchable placeholder="Seleccione el audio" />
                    <UInput v-else v-model="form.csat_prompt" placeholder="custom/encuesta" />
                  </UFormGroup>
                  <UFormGroup label="Audio de agradecimiento" help="Vacío = «Gracias» del sistema">
                    <USelectMenu v-if="audioOptions.length" v-model="form.csat_thanks" :options="[{ label: '— Del sistema —', value: '' }, ...audioOptions]"
                                 value-attribute="value" option-attribute="label" searchable placeholder="Del sistema" />
                    <UInput v-else v-model="form.csat_thanks" placeholder="custom/gracias" />
                  </UFormGroup>
                </div>
              </div>
            </div>
          </template>

          <!-- ===== TAB 4: AGENTES ===== -->
          <template #agentes>
            <div class="space-y-5 py-4">
              <UFormGroup label="Agentes que atienden la cola" help="Los agentes seleccionados timbrarán cuando entre una llamada a esta cola">
                <USelectMenu
                  v-model="form.agent_ids"
                  :options="agentOptions"
                  multiple
                  searchable
                  value-attribute="value"
                  option-attribute="label"
                  placeholder="Seleccionar agentes"
                />
              </UFormGroup>

              <!-- Enrutamiento por habilidades -->
              <div class="border border-gray-200 rounded-lg p-4 space-y-3">
                <div>
                  <h4 class="font-medium text-gray-800">Habilidades (grupos de agentes)</h4>
                  <p class="text-sm text-gray-500">
                    Todos los agentes del grupo atienden la cola. Prioridad 0 timbra primero; los de prioridad mayor
                    solo reciben llamadas si no hay nadie libre en la anterior. Los grupos se gestionan en
                    Configuración avanzada &gt; Grupos de agentes.
                  </p>
                </div>
                <div v-for="(sk, i) in form.skills" :key="i" class="flex items-end gap-3">
                  <UFormGroup label="Grupo" class="flex-1">
                    <USelectMenu v-model="sk.group" :options="groupOptions" value-attribute="value" option-attribute="label" searchable placeholder="Seleccione grupo" />
                  </UFormGroup>
                  <UFormGroup label="Prioridad" class="w-28">
                    <UInput v-model.number="sk.penalty" type="number" min="0" max="9" />
                  </UFormGroup>
                  <UButton color="red" variant="ghost" icon="i-heroicons-trash" @click="form.skills.splice(i, 1)" />
                </div>
                <UButton size="xs" color="gray" variant="soft" icon="i-heroicons-plus" :disabled="!groupOptions.length"
                         @click="form.skills.push({ group: null, penalty: form.skills.length })">
                  Agregar grupo
                </UButton>
                <p v-if="!groupOptions.length" class="text-xs text-gray-500">No hay grupos de agentes creados.</p>
              </div>

              <UAlert
                v-if="!form.agent_ids.length && !form.skills.length"
                icon="i-heroicons-exclamation-triangle"
                color="yellow"
                variant="subtle"
                description="Sin agentes asignados, las llamadas quedan esperando en la cola sin que timbre nadie."
              />
            </div>
          </template>
        </UTabs>

        <template #footer>
          <div class="flex justify-end gap-3">
            <UButton color="gray" variant="outline" @click="isModalOpen = false" :disabled="isSaving">
              Cancelar
            </UButton>
            <UButton color="sky" @click="saveQueue" :loading="isSaving">
              {{ editingId ? 'Guardar Cambios' : 'Crear Cola' }}
            </UButton>
          </div>
        </template>
      </UCard>
    </UModal>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'

definePageMeta({
  middleware: ['auth']
})

useHead({ title: 'Colas de Llamadas' })

interface QueueItem {
  id: number
  name: string
  extension: string
  description: string
  strategy: string
  timeout: number
  retry: number
  max_wait_time: number
  announce_frequency: number
  announce_holdtime: boolean
  periodic_announce_frequency: number
  music_on_hold: string
  max_callers: number
  service_level: number
  wrap_up_time: number
  csat_enabled?: boolean
  csat_prompt?: string
  csat_thanks?: string
  is_active: boolean
  agent_ids: number[]
  skills: { group: number | null; penalty: number }[]
}

const strategyOptions = [
  { label: 'Ring All - Timbran todos', value: 'ringall' },
  { label: 'Least Recent - Menos reciente', value: 'leastrecent' },
  { label: 'Fewest Calls - Menos llamadas', value: 'fewestcalls' },
  { label: 'Random - Aleatorio', value: 'random' },
  { label: 'Round Robin Memory', value: 'rrmemory' },
  { label: 'Linear - Lineal', value: 'linear' }
]

const queues = ref<QueueItem[]>([])
const loading = ref(false)
const error = ref<string | null>(null)
const searchQuery = ref('')
const strategyFilter = ref('')
const statusFilter = ref('')
const isModalOpen = ref(false)
const isSaving = ref(false)
const editingId = ref<number | null>(null)
const activeQueueTab = ref(0)

const { apiFetch } = useApi()

// Tabs del modal
const queueTabs = [
  { slot: 'basica', label: 'Información Básica', icon: 'i-heroicons-queue-list' },
  { slot: 'tiempos', label: 'Tiempos y Límites', icon: 'i-heroicons-clock' },
  { slot: 'anuncios', label: 'Anuncios y Música', icon: 'i-heroicons-speaker-wave' },
  { slot: 'agentes', label: 'Agentes', icon: 'i-heroicons-user-group' }
]

// Agentes disponibles para asignar a la cola
const agentOptions = ref<{ label: string; value: number }[]>([])

const loadAgentOptions = async () => {
  const items: any[] = []
  for (let page = 1; page <= 20; page++) {
    const { data, error: fetchError } = await apiFetch<any>('/agents/', { query: { page } })
    if (fetchError.value) {
      console.error('Error loading agents:', fetchError.value)
      break
    }
    const raw = data.value
    if (Array.isArray(raw)) {
      items.push(...raw)
      break
    }
    items.push(...(raw?.results || []))
    if (!raw?.next) break
  }
  agentOptions.value = items.map((a: any) => ({
    label: `${a.user_details?.name || a.agent_id} (${a.sip_extension})`,
    value: a.id
  }))
}

const defaultForm = () => ({
  name: '',
  extension: '',
  description: '',
  strategy: 'ringall',
  timeout: 30,
  retry: 5,
  max_wait_time: 300,
  announce_frequency: 30,
  announce_holdtime: true,
  periodic_announce_frequency: 60,
  music_on_hold: 'default',
  max_callers: 0,
  service_level: 60,
  wrap_up_time: 0,
  csat_enabled: false,
  csat_prompt: '',
  csat_thanks: '',
  is_active: true,
  agent_ids: [] as number[],
  skills: [] as { group: number | null; penalty: number }[]
})

const form = ref(defaultForm())

const filteredQueues = computed(() => {
  return queues.value.filter(queue => {
    const matchesSearch =
      queue.name.toLowerCase().includes(searchQuery.value.toLowerCase()) ||
      queue.extension.includes(searchQuery.value)
    const matchesStrategy = !strategyFilter.value || queue.strategy === strategyFilter.value
    const matchesStatus = !statusFilter.value || String(queue.is_active) === statusFilter.value
    return matchesSearch && matchesStrategy && matchesStatus
  })
})

const getStrategyLabel = (strategy: string) => {
  return strategyOptions.find(s => s.value === strategy)?.label?.split(' - ')[0] || strategy
}

const openCreateModal = () => {
  resetForm()
  isModalOpen.value = true
}

const editQueue = (queue: QueueItem) => {
  form.value = {
    ...queue,
    agent_ids: [...(queue.agent_ids || [])],
    skills: (queue.skills || []).map((s: any) => ({ group: s.group, penalty: s.penalty })),
  }
  editingId.value = queue.id
  isModalOpen.value = true
}

const loadQueues = async () => {
  loading.value = true
  error.value = null
  const { data, error: fetchError } = await apiFetch<any>('/queues/')
  if (fetchError.value) {
    error.value = 'Error al cargar las colas'
    console.error('Error loading queues:', fetchError.value)
  } else {
    const raw = data.value
    queues.value = Array.isArray(raw) ? raw : (raw?.results || [])
  }
  loading.value = false
}

const saveQueue = async () => {
  isSaving.value = true
  error.value = null
  try {
    if (editingId.value) {
      const { error: saveError } = await apiFetch(`/queues/${editingId.value}/`, {
        method: 'PUT',
        body: { ...form.value, skills: form.value.skills.filter(sk => sk.group) }
      })
      if (saveError.value) throw Object.assign(new Error('Error al guardar la cola'), { data: saveError.value.data })
    } else {
      const { error: saveError } = await apiFetch('/queues/', {
        method: 'POST',
        body: { ...form.value, skills: form.value.skills.filter(sk => sk.group) }
      })
      if (saveError.value) throw Object.assign(new Error('Error al guardar la cola'), { data: saveError.value.data })
    }
    await loadQueues()
    isModalOpen.value = false
  } catch (err: any) {
    error.value = apiErrorMessage(err, 'Error al guardar la cola')
    console.error('Error saving queue:', err)
  } finally {
    isSaving.value = false
  }
}

const deleteQueue = async (id: number) => {
  if (confirm('¿Estás seguro de que deseas eliminar esta cola?')) {
    try {
      const { error: delError } = await apiFetch(`/queues/${id}/`, { method: 'DELETE' })
      if (delError.value) throw Object.assign(new Error('Error al eliminar la cola'), { data: delError.value.data })
      await loadQueues()
    } catch (err: any) {
      error.value = apiErrorMessage(err, 'Error al eliminar la cola')
      console.error('Error deleting queue:', err)
    }
  }
}

const resetForm = () => {
  form.value = defaultForm()
  editingId.value = null
}

// Audios cargados (mismo catálogo que el IVR)
const audioOptions = ref<{ label: string; value: string }[]>([])
const loadAudioOptions = async () => {
  const { data } = await apiFetch<any>('/telephony/ivr/audio_catalog/')
  audioOptions.value = (data.value?.items || []).filter((i: any) => String(i.value).startsWith('custom/'))
}

const groupOptions = ref<{ label: string; value: number }[]>([])
const loadGroupOptions = async () => {
  const { data } = await apiFetch<any>('/agent-groups/')
  const list = Array.isArray(data.value) ? data.value : (data.value?.results || [])
  groupOptions.value = list.filter((g: any) => g.is_active !== false).map((g: any) => ({ label: g.name, value: g.id }))
}

onMounted(() => {
  loadQueues()
  loadAgentOptions()
  loadAudioOptions()
  loadGroupOptions()
})
</script>
