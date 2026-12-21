<template>
  <div>
    <UCard class="shadow-xl">
      <template #header>
        <div class="text-center">
          <UIcon name="i-heroicons-phone" class="h-12 w-12 text-sky-500 mx-auto mb-4" />
          <h1 class="text-2xl font-bold text-gray-900">VozipCX</h1>
          <p class="text-gray-600 mt-2">{{ t('Inicia sesión en tu cuenta') }}</p>
        </div>
      </template>

      <UAlert v-if="ssoError" color="red" variant="soft" icon="i-heroicons-exclamation-triangle" :description="ssoError" class="mb-4" />

      <div v-if="sso.oidc.enabled" class="space-y-3 mb-4">
        <UButton block size="lg" color="gray" icon="i-heroicons-building-office-2" to="/api/auth/oidc/login/" external>
          {{ t(sso.oidc.label) }}
        </UButton>
        <div v-if="!sso.oidc.only" class="flex items-center gap-2 text-xs text-gray-400">
          <span class="flex-1 border-t" /> {{ t('o con usuario y contraseña') }} <span class="flex-1 border-t" />
        </div>
      </div>

      <UForm
        v-if="!sso.oidc.only || showLocal"
        :state="form"
        @submit="handleLogin"
        class="space-y-4"
      >
        <UFormGroup :label="t('Usuario')" name="username" required>
          <UInput
            v-model="form.username"
            icon="i-heroicons-user"
            :placeholder="sso.ldap.hint || t('Ingresa tu usuario')"
            size="lg"
          />
          <p v-if="sso.ldap.enabled" class="text-xs text-gray-500 mt-1">{{ t('Puede usar su usuario de red de la empresa.') }}</p>
        </UFormGroup>

        <UFormGroup :label="t('Contraseña')" name="password" required>
          <UInput
            v-model="form.password"
            type="password"
            icon="i-heroicons-lock-closed"
            :placeholder="t('Ingresa tu contraseña')"
            size="lg"
          />
        </UFormGroup>

        <UButton
          type="submit"
          block
          size="lg"
          :loading="loading"
          :disabled="loading"
        >
          {{ t('Iniciar sesión') }}
        </UButton>
      </UForm>

      <template #footer>
        <div class="text-center text-sm text-gray-600">
          <p v-if="!sso.oidc.only">{{ t('¿Olvidaste tu contraseña?') }} <NuxtLink to="/forgot-password" class="text-sky-600 hover:text-sky-700">{{ t('Recuperar') }}</NuxtLink></p>
          <p v-else-if="!showLocal"><button type="button" class="text-xs text-gray-400 hover:text-gray-600" @click="showLocal = true">{{ t('Acceso de administrador local') }}</button></p>
        </div>
      </template>
    </UCard>
  </div>
</template>

<script setup lang="ts">
definePageMeta({
  layout: 'auth',
  middleware: ['guest']
})

import { safeRedirect } from '~/middleware/guest'

const { t, loadSystemDefault } = useLang()
onMounted(loadSystemDefault)
const { login } = useAuth()
const { redirectByRole } = useAuthorization()
const toast = useToast()

const form = reactive({
  username: '',
  password: ''
})

const loading = ref(false)
const showLocal = ref(false)
const ssoError = computed(() => String(useRoute().query.sso_error || ''))
const sso = ref<any>({ oidc: { enabled: false, label: '', only: false }, ldap: { enabled: false, hint: '' } })
onMounted(async () => {
  try { sso.value = await $fetch('/api/auth/sso/config/') } catch { /* sin SSO */ }
})

const handleLogin = async () => {
  loading.value = true
  
  try {
    const result = await login(form)

    if (result.success) {
      toast.add({
        title: t('¡Bienvenido!'),
        description: t('Inicio de sesión exitoso'),
        color: 'green'
      })
      
      // Volver al CRM si el login vino de allí; si no, según el rol
      const redirect = safeRedirect(useRoute().query.redirect)
      if (redirect) {
        window.location.href = redirect
        return
      }
      await redirectByRole()
    } else {
      toast.add({
        title: 'Error',
        description: result.error || t('Usuario o contraseña incorrectos'),
        color: 'red'
      })
    }
  } catch (error: any) {
    toast.add({
      title: 'Error',
      description: error.message || 'Error al iniciar sesión',
      color: 'red'
    })
  } finally {
    loading.value = false
  }
}
</script>
