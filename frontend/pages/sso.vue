<template>
  <div class="min-h-screen flex items-center justify-center text-gray-600">
    <p v-if="!error">Ingresando…</p>
    <div v-else class="text-center space-y-3">
      <p class="text-red-600">{{ error }}</p>
      <UButton to="/login">Volver al inicio de sesión</UButton>
    </div>
  </div>
</template>

<script setup lang="ts">
// Vuelta del proveedor de identidad (SSO): el backend ya dejó las cookies de sesión
definePageMeta({ layout: false })

const error = ref('')
const authStore = useAuthStore()
const { redirectByRole } = useAuthorization()

onMounted(async () => {
  try {
    const user = await $fetch<any>('/api/auth/me/')
    authStore.setUser(user)
    await redirectByRole()
  } catch {
    error.value = 'No se pudo completar el inicio de sesión.'
  }
})
</script>
