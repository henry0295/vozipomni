<template>
  <div ref="root" class="min-h-screen bg-gray-950 text-white p-6 space-y-6">
    <div class="flex items-center justify-between">
      <div>
        <h1 class="text-3xl font-bold">Wallboard</h1>
        <p class="text-gray-400 text-sm">
          {{ clock }} · actualizado {{ updatedAgo }}
          <span v-if="data && !data.asterisk_online" class="ml-2 text-red-400 font-semibold">Asterisk sin conexión</span>
        </p>
      </div>
      <div class="flex gap-2">
        <UButton color="gray" variant="soft" icon="i-heroicons-arrows-pointing-out" @click="toggleFullscreen">
          Pantalla completa
        </UButton>
        <UButton color="gray" variant="soft" icon="i-heroicons-arrow-left" to="/supervisor">Volver</UButton>
      </div>
    </div>

    <div v-if="error" class="rounded-lg bg-red-900/50 p-4 text-red-200">{{ error }}</div>

    <template v-if="data">
      <!-- Totales -->
      <div class="grid grid-cols-2 md:grid-cols-4 xl:grid-cols-8 gap-4">
        <div v-for="t in totals" :key="t.label" class="rounded-xl p-4" :class="t.cls">
          <p class="text-sm text-white/70">{{ t.label }}</p>
          <p class="text-4xl font-bold tabular-nums">{{ t.value }}</p>
        </div>
      </div>

      <!-- Colas -->
      <div class="grid grid-cols-1 lg:grid-cols-2 2xl:grid-cols-3 gap-4">
        <div v-for="q in data.queues" :key="q.id" class="rounded-xl bg-gray-900 border p-5 space-y-4"
             :class="queueBorder(q)">
          <div class="flex items-baseline justify-between">
            <h2 class="text-2xl font-semibold">{{ q.name }}</h2>
            <span class="text-gray-400 font-mono">{{ q.extension }}</span>
          </div>
          <div class="grid grid-cols-3 gap-3 text-center">
            <div>
              <p class="text-xs text-gray-400">En espera</p>
              <p class="text-5xl font-bold tabular-nums" :class="q.waiting ? 'text-amber-400' : ''">{{ q.waiting }}</p>
            </div>
            <div>
              <p class="text-xs text-gray-400">Mayor espera</p>
              <p class="text-5xl font-bold tabular-nums" :class="q.longest_wait > q.service_level_seconds ? 'text-red-400' : ''">
                {{ mmss(q.longest_wait) }}
              </p>
            </div>
            <div>
              <p class="text-xs text-gray-400">Nivel de servicio</p>
              <p class="text-5xl font-bold tabular-nums" :class="slColor(q.service_level)">
                {{ q.service_level === null ? '—' : `${Math.round(q.service_level)}%` }}
              </p>
              <p class="text-xs text-gray-500">≤ {{ q.service_level_seconds }} s</p>
            </div>
          </div>
          <div class="grid grid-cols-4 gap-2 text-center text-sm">
            <div class="rounded bg-green-900/40 py-2"><p class="text-2xl font-bold">{{ q.agents_available }}</p>Libres</div>
            <div class="rounded bg-sky-900/40 py-2"><p class="text-2xl font-bold">{{ q.agents_busy }}</p>En llamada</div>
            <div class="rounded bg-orange-900/40 py-2"><p class="text-2xl font-bold">{{ q.agents_paused }}</p>Pausa</div>
            <div class="rounded bg-gray-800 py-2"><p class="text-2xl font-bold">{{ q.agents_logged }}</p>Conectados</div>
          </div>
          <div class="flex justify-between text-sm text-gray-300">
            <span>Atendidas: <strong>{{ q.answered }}</strong></span>
            <span>Abandonadas: <strong :class="q.abandon_rate > 10 ? 'text-red-400' : ''">{{ q.abandoned }} ({{ q.abandon_rate }}%)</strong></span>
            <span>Espera prom.: <strong>{{ mmss(q.avg_wait) }}</strong></span>
          </div>
        </div>
        <div v-if="!data.queues.length" class="text-gray-400">No hay colas activas.</div>
      </div>
    </template>
    <div v-else-if="!error" class="text-gray-400">Cargando…</div>
  </div>
</template>

<script setup lang="ts">
definePageMeta({
  layout: false,
  middleware: ['auth']
})

const http = useHttp()
const root = ref<HTMLElement | null>(null)
const data = ref<any>(null)
const error = ref('')
const lastUpdate = ref<number>(0)
const now = ref(Date.now())
let pollTimer: any = null
let clockTimer: any = null

const load = async () => {
  try {
    data.value = await http.get('/supervisor/wallboard/')
    lastUpdate.value = Date.now()
    error.value = ''
  } catch (err: any) {
    error.value = http.errorMessage(err, 'No se pudo cargar el wallboard')
  }
}

const clock = computed(() => new Date(now.value).toLocaleTimeString('es-CO'))
const updatedAgo = computed(() => {
  if (!lastUpdate.value) return '—'
  const s = Math.max(0, Math.round((now.value - lastUpdate.value) / 1000))
  return s < 2 ? 'ahora' : `hace ${s} s`
})

const totals = computed(() => {
  const t = data.value?.totals || {}
  return [
    { label: 'En espera', value: t.waiting ?? 0, cls: t.waiting ? 'bg-amber-600' : 'bg-gray-800' },
    { label: 'Mayor espera', value: mmss(t.longest_wait || 0), cls: 'bg-gray-800' },
    { label: 'Atendidas hoy', value: t.answered ?? 0, cls: 'bg-gray-800' },
    { label: 'Abandonadas hoy', value: t.abandoned ?? 0, cls: t.abandoned ? 'bg-red-800' : 'bg-gray-800' },
    { label: 'Agentes conectados', value: t.agents_online ?? 0, cls: 'bg-gray-800' },
    { label: 'Disponibles', value: t.agents_available ?? 0, cls: 'bg-green-800' },
    { label: 'En llamada', value: t.agents_oncall ?? 0, cls: 'bg-sky-800' },
    { label: 'Pausa / post-llamada', value: (t.agents_break ?? 0) + (t.agents_wrapup ?? 0), cls: 'bg-orange-800' },
  ]
})

const mmss = (s: number) => {
  const v = Math.max(0, Math.round(s || 0))
  return `${Math.floor(v / 60)}:${String(v % 60).padStart(2, '0')}`
}
const slColor = (sl: number | null) =>
  sl === null ? 'text-gray-500' : sl >= 80 ? 'text-green-400' : sl >= 60 ? 'text-amber-400' : 'text-red-400'
const queueBorder = (q: any) =>
  q.waiting && q.agents_available === 0 ? 'border-red-500' : q.waiting ? 'border-amber-500' : 'border-gray-800'

const toggleFullscreen = () => {
  if (document.fullscreenElement) document.exitFullscreen()
  else root.value?.requestFullscreen?.()
}

onMounted(() => {
  load()
  pollTimer = setInterval(load, 5000)
  clockTimer = setInterval(() => { now.value = Date.now() }, 1000)
})
onBeforeUnmount(() => {
  clearInterval(pollTimer)
  clearInterval(clockTimer)
})
</script>
