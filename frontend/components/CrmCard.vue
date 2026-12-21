<template>
  <div v-if="state.enabled" class="pt-3 border-t space-y-2">
    <div class="flex items-center justify-between">
      <p class="text-sm font-medium text-gray-700 dark:text-gray-200">CRM</p>
      <UButton v-if="state.found" size="xs" variant="soft" icon="i-heroicons-arrow-top-right-on-square"
               :href="openUrl" target="_blank" external>
        {{ t('Abrir en CRM') }}
      </UButton>
    </div>
    <p v-if="loading" class="text-xs text-gray-500">Buscando en el CRM…</p>
    <p v-else-if="state.error" class="text-xs text-orange-600">El CRM no responde.</p>
    <p v-else-if="!state.found" class="text-xs text-gray-500">Cliente sin ficha en el CRM (se crea al terminar la llamada).</p>
    <template v-else>
      <p class="text-sm">
        <strong>{{ state.name }}</strong>
        <span v-if="state.organization" class="text-gray-500"> · {{ state.organization }}</span>
      </p>
      <div v-if="state.deals?.length" class="text-xs">
        <p class="text-gray-500">Negocios</p>
        <ul class="list-disc ml-4">
          <li v-for="d in state.deals" :key="d.id" :class="d.closed ? 'text-gray-400' : ''">{{ d.code ? `${d.code} · ` : '' }}{{ d.title }}</li>
        </ul>
      </div>
      <div v-if="state.leads?.length" class="text-xs">
        <p class="text-gray-500">Leads</p>
        <ul class="list-disc ml-4">
          <li v-for="l in state.leads" :key="l.id">{{ l.code ? `${l.code} · ` : '' }}{{ l.title }}</li>
        </ul>
      </div>
    </template>
  </div>
</template>

<script setup lang="ts">
// Ficha del cliente en el CRM integrado (solo si el CRM está activo)
const { t } = useLang()
const props = defineProps<{ phone?: string, contactId?: number | null }>()
const state = ref<any>({ enabled: false })
const loading = ref(false)

const openUrl = computed(() => {
  let path = '/crm'
  try { path = new URL(state.value.url, location.origin).pathname } catch { /* url relativa */ }
  return `/api/crm/sso/?next=${encodeURIComponent(path)}`
})

const load = async () => {
  if (!props.phone && !props.contactId) return
  loading.value = true
  try {
    state.value = await $fetch<any>('/api/crm/lookup/', {
      query: { phone: props.phone || '', contact_id: props.contactId || '' },
    })
  } catch {
    state.value = { enabled: false }
  } finally {
    loading.value = false
  }
}

watch(() => [props.phone, props.contactId], load, { immediate: true })
</script>
