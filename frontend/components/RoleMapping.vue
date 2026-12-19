<template>
  <div class="space-y-2">
    <p class="text-sm font-medium text-gray-700">Grupos → rol en VozipCX</p>
    <p class="text-xs text-gray-500">Un grupo por línea (nombre, DN o id). Si el usuario está en varios, gana el rol de más privilegio.</p>
    <div class="grid grid-cols-1 md:grid-cols-4 gap-3">
      <UFormGroup v-for="r in roles" :key="r.value" :label="r.label">
        <UTextarea :model-value="(mapping?.[r.value] || []).join('\n')" :rows="2" size="sm"
                   @update:model-value="update(r.value, $event)" />
      </UFormGroup>
    </div>
    <UFormGroup label="Rol si no está en ningún grupo" class="max-w-xs">
      <USelect :model-value="defaultRole" :options="[{ label: 'Sin acceso', value: '' }, ...roles]"
               @update:model-value="emit('update:defaultRole', $event)" />
    </UFormGroup>
  </div>
</template>

<script setup lang="ts">
const props = defineProps<{ mapping: Record<string, string[]>, defaultRole: string, roles: { value: string, label: string }[] }>()
const emit = defineEmits(['update:mapping', 'update:defaultRole'])

const update = (role: string, text: string) => {
  const list = String(text || '').split('\n').map(s => s.trim()).filter(Boolean)
  emit('update:mapping', { ...(props.mapping || {}), [role]: list })
}
</script>
