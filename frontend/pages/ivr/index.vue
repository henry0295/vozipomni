<template>
  <div class="space-y-6">
    <div class="flex justify-between items-center">
      <h1 class="text-3xl font-bold">IVR - Menús Interactivos</h1>
      <div class="flex gap-2">
        <UButton
          v-if="error"
          icon="i-heroicons-arrow-path"
          @click="loadIVRs"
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
          Crear IVR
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
        <p class="text-gray-500">Cargando IVRs...</p>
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
            v-model="statusFilter"
            :options="[
              { label: 'Todos', value: null },
              { label: 'Activos', value: true },
              { label: 'Inactivos', value: false }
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
              <th class="px-4 py-3 text-left font-semibold">Mensaje de Bienvenida</th>
              <th class="px-4 py-3 text-left font-semibold">Opciones</th>
              <th class="px-4 py-3 text-left font-semibold">Estado</th>
              <th class="px-4 py-3 text-center font-semibold">Acciones</th>
            </tr>
          </thead>
          <tbody class="divide-y">
            <tr v-for="ivr in filteredIVRs" :key="ivr.id" class="hover:bg-gray-50 dark:hover:bg-gray-800">
              <td class="px-4 py-3 font-semibold">{{ ivr.name }}</td>
              <td class="px-4 py-3 font-mono">{{ ivr.extension }}</td>
              <td class="px-4 py-3 text-xs truncate">{{ ivr.welcome_message }}</td>
              <td class="px-4 py-3 text-center">
                <UBadge color="purple" variant="subtle">{{ Object.keys(ivr.menu_options).length }} opciones</UBadge>
              </td>
              <td class="px-4 py-3">
                <UBadge :color="ivr.is_active ? 'green' : 'gray'" variant="subtle">
                  {{ ivr.is_active ? 'Activo' : 'Inactivo' }}
                </UBadge>
              </td>
              <td class="px-4 py-3 text-center">
                <UButton
                  variant="ghost"
                  icon="i-heroicons-pencil"
                  size="sm"
                  @click="editIVR(ivr)"
                />
                <UButton
                  variant="ghost"
                  icon="i-heroicons-trash"
                  color="red"
                  size="sm"
                  @click="deleteIVR(ivr.id)"
                />
              </td>
            </tr>
            <tr v-if="filteredIVRs.length === 0 && !loading">
              <td colspan="6" class="px-4 py-8 text-center text-gray-500">
                No hay IVRs configurados
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </UCard>

    <!-- Modal crear/editar -->
    <UModal v-model="isModalOpen" :ui="{ width: 'sm:max-w-5xl' }">
      <UCard>
        <template #header>
          <div class="flex items-center justify-between">
            <h3 class="text-lg font-semibold">
              {{ editingId ? 'Editar IVR' : 'Nuevo IVR - Menú Interactivo' }}
            </h3>
            <UButton icon="i-heroicons-x-mark" color="gray" variant="ghost" @click="isModalOpen = false" />
          </div>
        </template>

        <UTabs :items="formTabs" v-model="activeTab">
          <!-- TAB 1: SECCIÓN 1 - DATOS BÁSICOS Y AUDIO PRINCIPAL -->
          <template #seccion1>
            <div class="space-y-5 py-4">
              <UAlert
                icon="i-heroicons-information-circle"
                color="blue"
                variant="subtle"
                title="Sección 1 - Datos básicos y audio principal"
                description="Define nombre, descripción, extensión y audio principal del IVR."
              />

              <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
                <UFormGroup label="Nombre" required help="Identificador único del IVR">
                  <UInput v-model="form.name" placeholder="IVR Principal" />
                </UFormGroup>

                <UFormGroup label="Extensión" help="Déjelo vacío para asignar automáticamente el siguiente libre (rango 8000-8999). No puede coincidir con agentes, extensiones ni colas.">
                  <UInput v-model="form.extension" placeholder="Automático" />
                </UFormGroup>
              </div>

              <UFormGroup label="Descripción" help="Comentario opcional para identificar el propósito del IVR">
                <UTextarea v-model="form.description" :rows="2" placeholder="IVR principal de atención al cliente" />
              </UFormGroup>

              <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
                <UFormGroup label="Fuente de Audio Principal" help="Interno: audio ya cargado. Externo: archivo nuevo/referencia externa.">
                  <USelectMenu
                    v-model="form.audio_source"
                    :options="[
                      { label: 'Archivo interno', value: 'internal' },
                      { label: 'Archivo externo', value: 'external' }
                    ]"
                    value-attribute="value"
                    option-attribute="label"
                  />
                </UFormGroup>

                <UFormGroup
                  :label="form.audio_source === 'external' ? 'Archivo Externo Principal' : 'Archivo Interno Principal'"
                  required
                  help="Nombre/ruta de audio en Asterisk. Ej: custom/ivr-bienvenida"
                >
                  <USelectMenu
                    v-if="form.audio_source === 'internal' && audioCatalogOptions.length"
                    v-model="form.welcome_message"
                    :options="audioCatalogOptions"
                    value-attribute="value"
                    option-attribute="label"
                    searchable
                    :loading="loadingAudioCatalog"
                    placeholder="Seleccione audio interno"
                  />
                  <UInput
                    v-else
                    v-model="form.welcome_message"
                    placeholder="custom/ivr-bienvenida"
                  />
                </UFormGroup>
              </div>

              <div class="border border-gray-200 rounded-lg p-4 space-y-3">
                <h4 class="font-medium text-gray-800">Carga de audio</h4>
                <p class="text-sm text-gray-500">
                  Sube un archivo para dejarlo disponible como <strong>custom/nombre-audio</strong>.
                </p>
                <div class="flex flex-wrap items-center gap-3">
                  <input
                    ref="audioFileInput"
                    type="file"
                    accept=".wav,.gsm,.ulaw,.alaw,.sln,.mp3"
                    class="hidden"
                    @change="onAudioFileSelected"
                  />
                  <UButton
                    icon="i-heroicons-arrow-up-tray"
                    color="gray"
                    variant="soft"
                    :loading="uploadingAudio"
                    @click="audioFileInput?.click()"
                  >
                    Subir audio
                  </UButton>
                  <span class="text-sm text-gray-600" v-if="selectedAudioFileName">
                    {{ selectedAudioFileName }}
                  </span>
                </div>
              </div>
            </div>
          </template>

          <!-- TAB 2: SECCIÓN 2 - TIMEOUT E INVÁLIDOS -->
          <template #seccion2>
            <div class="space-y-5 py-4">
              <UAlert
                icon="i-heroicons-speaker-wave"
                color="purple"
                variant="subtle"
                title="Sección 2 - Timeout e inválidos"
                description="Configura reintentos, audios y destinos de fallback para timeout y opción inválida."
              />

              <UFormGroup label="Audio del menú" help="Audio con las opciones (&quot;marque 1 para ventas...&quot;). Se repite en cada reintento y el cliente puede marcar mientras suena.">
                  <USelectMenu
                    v-if="audioCatalogOptions.length"
                    v-model="form.menu_message"
                    :options="optionalAudioOptions"
                    value-attribute="value"
                    option-attribute="label"
                    searchable
                    placeholder="Seleccione el audio del menú"
                  />
                  <UInput v-else v-model="form.menu_message" placeholder="custom/nombre-audio" />
              </UFormGroup>

              <UFormGroup label="Spoken (Audio adicional)" help="Audio opcional que suena una sola vez antes del menú.">
                  <USelectMenu
                    v-if="audioCatalogOptions.length"
                    v-model="form.spoken"
                    :options="optionalAudioOptions"
                    value-attribute="value"
                    option-attribute="label"
                    searchable
                    placeholder="Sin audio adicional"
                  />
                  <UInput v-else v-model="form.spoken" placeholder="custom/nombre-audio" />
              </UFormGroup>

              <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
                <UFormGroup label="Audio - Opción Inválida" help="Audio cargado que suena cuando marcan una opción incorrecta. Vacío = locución del sistema.">
                  <USelectMenu
                    v-if="audioCatalogOptions.length"
                    v-model="form.invalid_message"
                    :options="optionalAudioOptions"
                    value-attribute="value"
                    option-attribute="label"
                    searchable
                    placeholder="Locución del sistema"
                  />
                  <UInput v-else v-model="form.invalid_message" placeholder="custom/nombre-audio" />
                </UFormGroup>

                <UFormGroup label="Audio - Timeout" help="Audio cargado que suena cuando no marcan nada. Vacío = se repite el menú.">
                  <USelectMenu
                    v-if="audioCatalogOptions.length"
                    v-model="form.timeout_message"
                    :options="optionalAudioOptions"
                    value-attribute="value"
                    option-attribute="label"
                    searchable
                    placeholder="Sin audio"
                  />
                  <UInput v-else v-model="form.timeout_message" placeholder="custom/nombre-audio" />
                </UFormGroup>
              </div>

              <div class="border border-gray-200 rounded-lg p-4 space-y-4">
                <h4 class="font-medium text-gray-800">Timeout</h4>
                <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <UFormGroup label="Time out (segundos)" help="Tiempo de espera por DTMF tras el audio principal">
                    <UInput v-model.number="form.timeout" type="number" min="1" max="60" />
                  </UFormGroup>

                  <UFormGroup label="Time out retries" help="Cantidad de intentos de timeout antes del destino final">
                    <UInput v-model.number="form.timeout_retries" type="number" min="1" max="10" />
                  </UFormGroup>

                  <UFormGroup label="Tipo de destino timeout" required>
                    <USelectMenu
                      v-model="form.timeout_destination_type"
                      :options="menuDestinationTypes"
                      value-attribute="value"
                      option-attribute="label"
                    />
                  </UFormGroup>

                  <UFormGroup label="Destino timeout" required>
                    <USelectMenu
                      v-if="getDestinationOptionsByType(form.timeout_destination_type).length"
                      v-model="form.timeout_destination"
                      :options="getDestinationOptionsByType(form.timeout_destination_type)"
                      value-attribute="value"
                      option-attribute="label"
                      searchable
                      placeholder="Seleccione destino timeout"
                    />
                    <UInput
                      v-else
                      v-model="form.timeout_destination"
                      placeholder="Destino manual timeout"
                    />
                  </UFormGroup>
                </div>
              </div>

              <div class="border border-gray-200 rounded-lg p-4 space-y-4">
                <h4 class="font-medium text-gray-800">Opción Inválida</h4>
                <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <UFormGroup label="Invalid retries" help="Cantidad de intentos de opción inválida antes del destino final">
                    <UInput v-model.number="form.invalid_retries" type="number" min="1" max="10" />
                  </UFormGroup>

                  <UFormGroup label="Tipo de destino inválido" required>
                    <USelectMenu
                      v-model="form.invalid_destination_type"
                      :options="menuDestinationTypes"
                      value-attribute="value"
                      option-attribute="label"
                    />
                  </UFormGroup>

                  <UFormGroup label="Destino inválido" required class="md:col-span-2">
                    <USelectMenu
                      v-if="getDestinationOptionsByType(form.invalid_destination_type).length"
                      v-model="form.invalid_destination"
                      :options="getDestinationOptionsByType(form.invalid_destination_type)"
                      value-attribute="value"
                      option-attribute="label"
                      searchable
                      placeholder="Seleccione destino inválido"
                    />
                    <UInput
                      v-else
                      v-model="form.invalid_destination"
                      placeholder="Destino manual inválido"
                    />
                  </UFormGroup>
                </div>
              </div>
            </div>
          </template>

          <!-- TAB 3: SECCIÓN 3 - OPCIONES DTMF -->
          <template #seccion3>
            <div class="space-y-5 py-4">
              <UAlert
                icon="i-heroicons-list-bullet"
                color="amber"
                variant="subtle"
                title="Sección 3 - Opciones DTMF"
                description="Asigne cada tecla (0-9, *, #) a un tipo de destino y un destino específico."
              />

              <div class="border border-gray-200 rounded-lg p-4">
                <div class="flex justify-between items-center mb-4">
                  <h4 class="font-medium text-gray-800">Opciones Configuradas</h4>
                  <UButton
                    variant="soft"
                    icon="i-heroicons-plus"
                    size="sm"
                    @click="addMenuOption"
                  >
                    Agregar Opción
                  </UButton>
                </div>
                
                <div class="space-y-3 max-h-96 overflow-y-auto">
                  <div v-for="(key) in menuOptionKeys" :key="key" class="border rounded p-3 bg-gray-50 dark:bg-gray-800 space-y-3">
                    <div class="flex justify-between items-center mb-2">
                      <span class="font-semibold">Tecla {{ key }}</span>
                      <UButton
                        variant="ghost"
                        icon="i-heroicons-trash"
                        size="xs"
                        color="red"
                        @click="deleteMenuOption(key)"
                      />
                    </div>

                    <div class="grid grid-cols-1 md:grid-cols-3 gap-3">
                      <UFormGroup label="DTMF" required>
                        <USelectMenu
                          :model-value="key"
                          :options="dtmfKeyOptions"
                          value-attribute="value"
                          option-attribute="label"
                          @update:model-value="(value) => changeMenuOptionKey(key, String(value))"
                        />
                      </UFormGroup>

                      <UFormGroup label="Tipo Destino" required>
                        <USelectMenu
                          :model-value="getMenuOptionType(key)"
                          :options="menuDestinationTypes"
                          value-attribute="value"
                          option-attribute="label"
                          @update:model-value="(value) => updateMenuOptionField(key, 'type', String(value))"
                        />
                      </UFormGroup>

                      <UFormGroup label="Destino" required>
                        <USelectMenu
                          v-if="getDestinationOptionsByType(getMenuOptionType(key)).length"
                          :model-value="getMenuOption(key).destination"
                          :options="getDestinationOptionsByType(getMenuOptionType(key))"
                          value-attribute="value"
                          option-attribute="label"
                          searchable
                          placeholder="Seleccione destino"
                          @update:model-value="(value) => updateMenuOptionField(key, 'destination', String(value))"
                        />
                        <UInput
                          v-else
                          :model-value="getMenuOption(key).destination"
                          placeholder="Destino manual"
                          @update:model-value="(value) => updateMenuOptionField(key, 'destination', String(value))"
                        />
                      </UFormGroup>
                    </div>

                    <UFormGroup label="Spoken de la opción (opcional)" help="Texto o nombre corto para referencia operativa">
                      <UInput
                        :model-value="getMenuOption(key).spoken"
                        placeholder="Ej: Ventas"
                        @update:model-value="(value) => updateMenuOptionField(key, 'spoken', String(value))"
                      />
                    </UFormGroup>
                  </div>
                  <div v-if="menuOptionKeys.length === 0" class="text-center text-gray-500 text-sm py-8">
                    No hay opciones configuradas. Haz clic en "Agregar Opción" para crear una.
                  </div>
                </div>
              </div>
            </div>
          </template>

          <!-- TAB 4: ESTADO -->
          <template #estado>
            <div class="space-y-5 py-4">
              <div class="border border-gray-200 rounded-lg p-4 space-y-4">
                <h4 class="font-medium text-gray-800">Estado</h4>
                <UCheckbox v-model="form.is_active" label="IVR Activado" />
              </div>

              <UAlert
                icon="i-heroicons-light-bulb"
                color="sky"
                variant="subtle"
              >
                <template #description>
                  <ul class="text-sm space-y-1">
                    <li><strong>Timeout:</strong> Tiempo que el sistema espera antes de repetir el mensaje</li>
                    <li><strong>Timeout retries:</strong> Define cuántos intentos por silencio antes de enviar a destino timeout</li>
                    <li><strong>Invalid retries:</strong> Define cuántos intentos por tecla inválida antes de enviar a destino inválido</li>
                    <li><strong>Spoken:</strong> Puede usar un audio adicional para guiar mejor al cliente antes de capturar opciones</li>
                    <li><strong>Destinos válidos:</strong> Cola, Extensión, IVR, Buzón, Anuncio, Destino Personalizado</li>
                  </ul>
                </template>
              </UAlert>
            </div>
          </template>
        </UTabs>

        <template #footer>
          <div class="flex justify-end gap-2">
            <UButton color="gray" variant="ghost" @click="isModalOpen = false">
              Cancelar
            </UButton>
            <UButton color="sky" @click="saveIVR" :loading="isSaving">
              {{ editingId ? 'Guardar Cambios' : 'Crear IVR' }}
            </UButton>
          </div>
        </template>
      </UCard>
    </UModal>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, watch } from 'vue'

definePageMeta({
  middleware: ['auth']
})

useHead({ title: 'IVR - Menús Interactivos' })

interface IVR {
  id: number
  name: string
  extension: string
  welcome_message: string
  menu_message?: string
  spoken: string
  invalid_message: string
  timeout_message: string
  timeout: number
  timeout_retries: number
  timeout_destination_type: string
  timeout_destination: string
  invalid_retries: number
  invalid_destination_type: string
  invalid_destination: string
  max_attempts: number
  menu_options: Record<string, any>
  is_active: boolean
}

type MenuOptionType = 'queue' | 'extension' | 'ivr' | 'voicemail' | 'announcement' | 'custom_destination'

const ivrs = ref<IVR[]>([])
const loading = ref(false)
const error = ref<string | null>(null)
const searchQuery = ref('')
const statusFilter = ref<boolean | null>(null)
const isModalOpen = ref(false)
const isSaving = ref(false)
const editingId = ref<number | null>(null)
const queueOptions = ref<{ label: string; value: string }[]>([])
const extensionOptions = ref<{ label: string; value: string }[]>([])
const ivrOptions = ref<{ label: string; value: string }[]>([])
const voicemailOptions = ref<{ label: string; value: string }[]>([])
const customDestinationOptions = ref<{ label: string; value: string }[]>([])
const audioCatalogOptions = ref<{ label: string; value: string }[]>([])
const loadingAudioCatalog = ref(false)
const uploadingAudio = ref(false)
const selectedAudioFileName = ref('')
const audioFileInput = ref<HTMLInputElement | null>(null)

const { apiFetch } = useApi()

const activeTab = ref(0)

const formTabs = [
  { slot: 'seccion1', label: 'Sección 1', icon: 'i-heroicons-identification' },
  { slot: 'seccion2', label: 'Sección 2', icon: 'i-heroicons-adjustments-horizontal' },
  { slot: 'seccion3', label: 'Sección 3', icon: 'i-heroicons-list-bullet' },
  { slot: 'estado', label: 'Estado', icon: 'i-heroicons-cog-6-tooth' }
]

const form = ref({
  name: '',
  description: '',
  audio_source: 'internal',
  extension: '',
  welcome_message: '',
  menu_message: '',
  spoken: '',
  invalid_message: '',
  timeout_message: '',
  timeout: 5,
  timeout_retries: 3,
  timeout_destination_type: 'queue',
  timeout_destination: '',
  invalid_retries: 3,
  invalid_destination_type: 'queue',
  invalid_destination: '',
  max_attempts: 3,
  menu_options: {} as Record<string, any>,
  is_active: true
})

const menuDestinationTypes = [
  { label: 'Cola', value: 'queue' },
  { label: 'Extensión', value: 'extension' },
  { label: 'IVR', value: 'ivr' },
  { label: 'Buzón de Voz', value: 'voicemail' },
  { label: 'Anuncio', value: 'announcement' },
  { label: 'Destino Personalizado', value: 'custom_destination' },
]

const dtmfKeyOptions = [
  { label: '0', value: '0' },
  { label: '1', value: '1' },
  { label: '2', value: '2' },
  { label: '3', value: '3' },
  { label: '4', value: '4' },
  { label: '5', value: '5' },
  { label: '6', value: '6' },
  { label: '7', value: '7' },
  { label: '8', value: '8' },
  { label: '9', value: '9' },
  { label: '*', value: '*' },
  { label: '#', value: '#' },
]

const menuOptionKeys = computed(() => {
  const order = dtmfKeyOptions.map(item => item.value)
  return Object.keys(form.value.menu_options).sort((a, b) => order.indexOf(a) - order.indexOf(b))
})

const filteredIVRs = computed(() => {
  return ivrs.value.filter(ivr => {
    const matchesSearch =
      ivr.name.toLowerCase().includes(searchQuery.value.toLowerCase()) ||
      ivr.extension.includes(searchQuery.value)
    const matchesStatus = statusFilter.value === null || ivr.is_active === statusFilter.value
    return matchesSearch && matchesStatus
  })
})

const openCreateModal = () => {
  resetForm()
  loadDestinationCatalogs()
  loadAudioCatalog()
  isModalOpen.value = true
}

const AUDIO_NAME_RE = /^[A-Za-z0-9_\-/]+(&[A-Za-z0-9_\-/]+)*$/
const audioOrEmpty = (value?: string) => {
  const v = (value || '').trim()
  return AUDIO_NAME_RE.test(v) ? v : ''
}
const optionalAudioOptions = computed(() => [
  { label: '— Ninguno —', value: '' },
  ...audioCatalogOptions.value,
])

const editIVR = (ivr: IVR) => {
  const timeoutRetries = ivr.timeout_retries || ivr.max_attempts || 3
  const invalidRetries = ivr.invalid_retries || ivr.max_attempts || 3
  form.value = {
    ...ivr,
    description: (ivr as any).description || '',
    audio_source: 'internal',
    // Los campos de audio solo admiten nombres de archivo; textos antiguos ("Se agotó el tiempo") se vacían
    menu_message: audioOrEmpty(ivr.menu_message),
    spoken: audioOrEmpty(ivr.spoken),
    invalid_message: audioOrEmpty(ivr.invalid_message),
    timeout_message: audioOrEmpty(ivr.timeout_message),
    timeout_retries: timeoutRetries,
    timeout_destination_type: ivr.timeout_destination_type || 'queue',
    timeout_destination: ivr.timeout_destination || '',
    invalid_retries: invalidRetries,
    invalid_destination_type: ivr.invalid_destination_type || 'queue',
    invalid_destination: ivr.invalid_destination || '',
    max_attempts: Math.max(timeoutRetries, invalidRetries),
    menu_options: normalizeMenuOptions(ivr.menu_options),
  }
  editingId.value = ivr.id
  loadDestinationCatalogs()
  loadAudioCatalog()
  isModalOpen.value = true
}

const loadIVRs = async () => {
  loading.value = true
  error.value = null
  const { data, error: fetchError } = await apiFetch<any>('/telephony/ivr/')
  if (fetchError.value) {
    error.value = 'Error al cargar los IVR'
    console.error('Error loading IVRs:', fetchError.value)
  } else {
    const raw = data.value
    ivrs.value = Array.isArray(raw) ? raw : (raw?.results || [])
  }
  loading.value = false
}

const saveIVR = async () => {
  isSaving.value = true
  error.value = null
  const timeoutRetries = form.value.timeout_retries || form.value.max_attempts || 3
  const invalidRetries = form.value.invalid_retries || form.value.max_attempts || 3
  const payload: any = {
    ...form.value,
    timeout_retries: timeoutRetries,
    invalid_retries: invalidRetries,
    max_attempts: Math.max(timeoutRetries, invalidRetries),
    menu_options: normalizeMenuOptions(form.value.menu_options),
  }
  delete payload.audio_source
  try {
    if (editingId.value) {
      const { error: saveError } = await apiFetch(`/telephony/ivr/${editingId.value}/`, {
        method: 'PUT',
        body: payload
      })
      if (saveError.value) throw Object.assign(new Error('Error al guardar el IVR'), { data: saveError.value.data })
    } else {
      const { error: saveError } = await apiFetch('/telephony/ivr/', {
        method: 'POST',
        body: payload
      })
      if (saveError.value) throw Object.assign(new Error('Error al guardar el IVR'), { data: saveError.value.data })
    }
    await loadIVRs()
    isModalOpen.value = false
  } catch (err: any) {
    error.value = apiErrorMessage(err, 'Error al guardar el IVR')
    console.error('Error saving IVR:', err)
  } finally {
    isSaving.value = false
  }
}

const deleteIVR = async (id: number) => {
  if (confirm('¿Estás seguro de que deseas eliminar este IVR?')) {
    try {
      const { error: delError } = await apiFetch(`/telephony/ivr/${id}/`, { method: 'DELETE' })
      if (delError.value) throw Object.assign(new Error('Error al eliminar el IVR'), { data: delError.value.data })
      await loadIVRs()
    } catch (err: any) {
      error.value = apiErrorMessage(err, 'Error al eliminar el IVR')
      console.error('Error deleting IVR:', err)
    }
  }
}

const resetForm = () => {
  form.value = {
    name: '',
    description: '',
    audio_source: 'internal',
    extension: '',
    welcome_message: '',
    menu_message: '',
    spoken: '',
    invalid_message: '',
    timeout_message: '',
    timeout: 5,
    timeout_retries: 3,
    timeout_destination_type: 'queue',
    timeout_destination: '',
    invalid_retries: 3,
    invalid_destination_type: 'queue',
    invalid_destination: '',
    max_attempts: 3,
    menu_options: {},
    is_active: true
  }
  editingId.value = null
}

const addMenuOption = () => {
  const current = new Set(Object.keys(form.value.menu_options))
  const next = dtmfKeyOptions.find(item => !current.has(item.value))
  if (!next) {
    return
  }

  form.value.menu_options[next.value] = {
    type: 'extension',
    destination: '',
    spoken: '',
  }
}

const changeMenuOptionKey = (oldKey: string, newKey: string) => {
  if (oldKey === newKey) return
  if (form.value.menu_options[newKey]) return

  const option = form.value.menu_options[oldKey]
  delete form.value.menu_options[oldKey]
  form.value.menu_options[newKey] = option
}

const deleteMenuOption = (key: string) => {
  delete form.value.menu_options[key]
}

const normalizeMenuOptions = (options: Record<string, any> | undefined) => {
  const normalized: Record<string, any> = {}
  const source = options || {}

  Object.entries(source).forEach(([digit, option]) => {
    if (typeof option === 'string') {
      normalized[digit] = {
        type: 'extension',
        destination: option,
        spoken: '',
      }
      return
    }

    if (option && typeof option === 'object') {
      normalized[digit] = {
        type: option.type || 'extension',
        destination: option.destination || '',
        spoken: option.spoken || '',
      }
      return
    }

    normalized[digit] = {
      type: 'extension',
      destination: '',
      spoken: '',
    }
  })

  return normalized
}

const getMenuOption = (digit: string) => {
  const option = form.value.menu_options[digit]
  if (!option || typeof option !== 'object') {
    form.value.menu_options[digit] = { type: 'extension', destination: '', spoken: '' }
  }
  return form.value.menu_options[digit]
}

const getMenuOptionType = (digit: string): MenuOptionType => {
  return getMenuOption(digit).type || 'extension'
}

const updateMenuOptionField = (digit: string, field: 'type' | 'destination' | 'spoken', value: string) => {
  const option = getMenuOption(digit)
  option[field] = value
  if (field === 'type') {
    option.destination = ''
  }
}

const getDestinationOptionsByType = (type: string) => {
  switch (type) {
    case 'queue':
      return queueOptions.value
    case 'extension':
      return extensionOptions.value
    case 'ivr':
      return ivrOptions.value.filter(item => item.value !== form.value.extension)
    case 'voicemail':
      return voicemailOptions.value
    case 'custom_destination':
      return customDestinationOptions.value
    case 'announcement':
      return [
        { label: 'beep', value: 'beep' },
        { label: 'demo-congrats', value: 'demo-congrats' },
        { label: 'custom/ivr-bienvenida', value: 'custom/ivr-bienvenida' },
      ]
    default:
      return []
  }
}

const loadDestinationCatalogs = async () => {
  const [ivrRes, queueRes, extRes, vmRes, customRes] = await Promise.all([
    apiFetch<any>('/telephony/ivr/'),
    apiFetch<any>('/queues/'),
    apiFetch<any>('/telephony/extensions/'),
    apiFetch<any>('/telephony/voicemail/'),
    apiFetch<any>('/telephony/custom-destinations/'),
  ])

  const ivrList = Array.isArray(ivrRes.data.value) ? ivrRes.data.value : (ivrRes.data.value?.results || [])
  const queueList = Array.isArray(queueRes.data.value) ? queueRes.data.value : (queueRes.data.value?.results || [])
  const extList = Array.isArray(extRes.data.value) ? extRes.data.value : (extRes.data.value?.results || [])
  const vmList = Array.isArray(vmRes.data.value) ? vmRes.data.value : (vmRes.data.value?.results || [])
  const customList = Array.isArray(customRes.data.value) ? customRes.data.value : (customRes.data.value?.results || [])

  ivrOptions.value = ivrList.map((item: any) => ({ label: `${item.name} (${item.extension})`, value: item.extension }))
  queueOptions.value = queueList.map((item: any) => ({ label: `${item.name} (${item.extension || 'sin ext'})`, value: item.name }))
  extensionOptions.value = extList.map((item: any) => ({ label: `${item.extension} - ${item.name}`, value: item.extension }))
  voicemailOptions.value = vmList.map((item: any) => ({ label: `${item.mailbox} - ${item.name}`, value: item.mailbox }))
  customDestinationOptions.value = customList.map((item: any) => ({
    label: `${item.name} (${item.context},${item.extension},${item.priority})`,
    value: item.name,
  }))
}

const loadAudioCatalog = async () => {
  loadingAudioCatalog.value = true
  try {
    const { data, error: fetchError } = await apiFetch<any>(`/telephony/ivr/audio_catalog/?source=${form.value.audio_source}`)
    if (fetchError.value) {
      audioCatalogOptions.value = []
      return
    }

    const items = Array.isArray(data.value?.items) ? data.value.items : []
    audioCatalogOptions.value = items.map((item: any) => ({
      label: String(item.label || item.value || ''),
      value: String(item.value || item.label || ''),
    })).filter((item: any) => item.value)
  } finally {
    loadingAudioCatalog.value = false
  }
}

const onAudioFileSelected = async (event: Event) => {
  const target = event.target as HTMLInputElement
  const file = target?.files?.[0]
  if (!file) return

  selectedAudioFileName.value = file.name
  uploadingAudio.value = true
  error.value = null

  try {
    const formData = new FormData()
    formData.append('file', file)

    const { data, error: uploadError } = await apiFetch<any>('/telephony/ivr/upload_audio/', {
      method: 'POST',
      body: formData,
    })

    if (uploadError.value) {
      const detail = (uploadError.value as any)?.data?.detail || 'No se pudo subir el audio'
      throw new Error(String(detail))
    }

    const playbackName = String(data.value?.playback_name || '').trim()
    if (playbackName) {
      form.value.welcome_message = playbackName
      form.value.audio_source = 'internal'
      await loadAudioCatalog()
    }
  } catch (e: any) {
    error.value = e?.message || 'Error al subir audio. Verifica el formato y vuelve a intentar.'
  } finally {
    uploadingAudio.value = false
    if (audioFileInput.value) {
      audioFileInput.value.value = ''
    }
  }
}

watch(() => form.value.audio_source, () => {
  loadAudioCatalog()
})

onMounted(async () => {
  await Promise.all([loadIVRs(), loadDestinationCatalogs(), loadAudioCatalog()])
})
</script>
