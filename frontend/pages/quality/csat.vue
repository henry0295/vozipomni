<template>
  <div class="space-y-6">
    <div class="flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 class="text-3xl font-bold text-gray-900">Encuestas de satisfacción (CSAT)</h1>
        <p class="text-gray-600 mt-1">Calificación de 1 a 5 que el cliente marca al terminar la llamada. Se activa por cola.</p>
      </div>
      <div class="flex flex-wrap items-end gap-2">
        <UFormGroup label="Desde"><UInput v-model="filters.date_from" type="date" /></UFormGroup>
        <UFormGroup label="Hasta"><UInput v-model="filters.date_to" type="date" /></UFormGroup>
        <UFormGroup label="Cola">
          <USelectMenu v-model="filters.queue" :options="queueOptions" value-attribute="value" option-attribute="label" class="w-44" />
        </UFormGroup>
        <UButton icon="i-heroicons-arrow-path" :loading="loading" @click="load">Actualizar</UButton>
      </div>
    </div>

    <div class="grid grid-cols-1 md:grid-cols-3 gap-4">
      <UCard>
        <p class="text-sm text-gray-500">CSAT (4 y 5)</p>
        <p class="text-4xl font-bold" :class="csatColor(summary?.csat)">{{ summary?.csat == null ? '—' : `${summary.csat}%` }}</p>
      </UCard>
      <UCard>
        <p class="text-sm text-gray-500">Promedio</p>
        <p class="text-4xl font-bold">{{ summary?.average ?? '—' }} <span class="text-lg text-gray-400">/ 5</span></p>
      </UCard>
      <UCard>
        <p class="text-sm text-gray-500">Respuestas</p>
        <p class="text-4xl font-bold">{{ summary?.responses ?? 0 }}</p>
      </UCard>
    </div>

    <UCard>
      <template #header><h2 class="font-semibold">Distribución</h2></template>
      <div class="space-y-2">
        <div v-for="n in [5, 4, 3, 2, 1]" :key="n" class="flex items-center gap-3">
          <span class="w-8 text-right font-mono">{{ n }}★</span>
          <div class="flex-1 h-4 bg-gray-100 rounded">
            <div class="h-4 rounded" :class="n >= 4 ? 'bg-green-500' : n === 3 ? 'bg-amber-400' : 'bg-red-500'"
                 :style="{ width: barWidth(n) }" />
          </div>
          <span class="w-12 text-sm text-gray-600">{{ summary?.distribution?.[n] ?? 0 }}</span>
        </div>
      </div>
    </UCard>

    <div class="grid grid-cols-1 lg:grid-cols-2 gap-6">
      <UCard>
        <template #header><h2 class="font-semibold">Por cola</h2></template>
        <table class="w-full text-sm">
          <thead class="text-gray-500"><tr><th class="text-left py-1">Cola</th><th class="text-right">Resp.</th><th class="text-right">Prom.</th><th class="text-right">CSAT</th></tr></thead>
          <tbody>
            <tr v-for="r in summary?.by_queue || []" :key="r.queue" class="border-t">
              <td class="py-1">{{ r.name }}</td><td class="text-right">{{ r.responses }}</td>
              <td class="text-right">{{ r.average }}</td><td class="text-right" :class="csatColor(r.csat)">{{ r.csat }}%</td>
            </tr>
            <tr v-if="!summary?.by_queue?.length"><td colspan="4" class="py-3 text-center text-gray-400">Sin datos</td></tr>
          </tbody>
        </table>
      </UCard>
      <UCard>
        <template #header><h2 class="font-semibold">Por agente</h2></template>
        <table class="w-full text-sm">
          <thead class="text-gray-500"><tr><th class="text-left py-1">Agente</th><th class="text-right">Resp.</th><th class="text-right">Prom.</th><th class="text-right">CSAT</th></tr></thead>
          <tbody>
            <tr v-for="r in summary?.by_agent || []" :key="r.agent" class="border-t">
              <td class="py-1">{{ r.name }}</td><td class="text-right">{{ r.responses }}</td>
              <td class="text-right">{{ r.average }}</td><td class="text-right" :class="csatColor(r.csat)">{{ r.csat }}%</td>
            </tr>
            <tr v-if="!summary?.by_agent?.length"><td colspan="4" class="py-3 text-center text-gray-400">Sin datos</td></tr>
          </tbody>
        </table>
      </UCard>
    </div>

    <UCard>
      <template #header><h2 class="font-semibold">Últimas respuestas</h2></template>
      <table class="w-full text-sm">
        <thead class="text-gray-500"><tr><th class="text-left py-1">Fecha</th><th class="text-left">Cliente</th><th class="text-left">Cola</th><th class="text-left">Agente</th><th class="text-right">Calificación</th></tr></thead>
        <tbody>
          <tr v-for="r in responses" :key="r.id" class="border-t">
            <td class="py-1">{{ new Date(r.created_at).toLocaleString('es-CO') }}</td>
            <td>{{ r.caller }}</td><td>{{ r.queue_name }}</td><td>{{ r.agent_name }}</td>
            <td class="text-right font-semibold" :class="r.score >= 4 ? 'text-green-600' : r.score === 3 ? 'text-amber-600' : 'text-red-600'">{{ r.score }} / 5</td>
          </tr>
          <tr v-if="!responses.length"><td colspan="5" class="py-3 text-center text-gray-400">Sin respuestas en el periodo</td></tr>
        </tbody>
      </table>
    </UCard>
  </div>
</template>

<script setup lang="ts">
definePageMeta({ middleware: ['auth'] })

const http = useHttp()
const toast = useToast()
const loading = ref(false)
const summary = ref<any>(null)
const responses = ref<any[]>([])
const queueOptions = ref<{ label: string; value: string }[]>([{ label: 'Todas', value: '' }])

const isoDay = (d: Date) => d.toISOString().slice(0, 10)
const filters = reactive({
  date_from: isoDay(new Date(Date.now() - 29 * 86400000)),
  date_to: isoDay(new Date()),
  queue: '',
})

const query = () => Object.fromEntries(Object.entries(filters).filter(([, v]) => v))

const load = async () => {
  loading.value = true
  try {
    const [s, list] = await Promise.all([
      http.get('/csat/summary/', query()),
      http.get('/csat/', { ...query(), page_size: 50 }),
    ])
    summary.value = s
    responses.value = http.results(list)
  } catch (err) {
    toast.add({ title: 'No se pudo cargar CSAT', description: http.errorMessage(err), color: 'red' })
  } finally {
    loading.value = false
  }
}

const barWidth = (n: number) => {
  const total = summary.value?.responses || 0
  const v = summary.value?.distribution?.[n] || 0
  return total ? `${Math.round(v * 100 / total)}%` : '0%'
}
const csatColor = (v: number | null | undefined) =>
  v == null ? 'text-gray-400' : v >= 80 ? 'text-green-600' : v >= 60 ? 'text-amber-600' : 'text-red-600'

onMounted(async () => {
  try {
    const qs = http.results(await http.get('/queues/', { page_size: 200 }))
    queueOptions.value = [{ label: 'Todas', value: '' }, ...qs.map((q: any) => ({ label: q.name, value: String(q.id) }))]
  } catch { /* sin colas */ }
  load()
})
</script>
