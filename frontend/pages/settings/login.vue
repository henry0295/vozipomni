<template>
  <div class="space-y-6">
    <div>
      <h1 class="text-3xl font-bold text-gray-900">Inicio de sesión</h1>
      <p class="text-gray-600 mt-1">
        Ingreso con la cuenta de la empresa: Active Directory / LDAP o SSO (Microsoft Entra ID, Google Workspace, Keycloak, Okta).
        Los usuarios locales siguen funcionando.
      </p>
    </div>

    <div v-if="loading" class="text-gray-500">Cargando…</div>
    <template v-else>
      <!-- OIDC -->
      <UCard>
        <template #header>
          <div class="flex items-center justify-between">
            <h2 class="text-xl font-semibold">SSO (OpenID Connect)</h2>
            <UToggle v-model="oidc.enabled" />
          </div>
        </template>
        <div class="space-y-4">
          <UAlert color="sky" variant="subtle" icon="i-heroicons-information-circle"
                  :description="`En el proveedor registre una aplicación web con esta URL de redirección: ${redirectUri}`" />
          <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
            <UFormGroup label="Emisor (issuer)" required help="Entra ID: https://login.microsoftonline.com/<tenant-id>/v2.0 · Google: https://accounts.google.com">
              <UInput v-model="oidc.issuer" placeholder="https://login.microsoftonline.com/…/v2.0" />
            </UFormGroup>
            <UFormGroup label="Texto del botón"><UInput v-model="oidc.button_label" placeholder="Ingresar con Microsoft" /></UFormGroup>
            <UFormGroup label="Client ID" required><UInput v-model="oidc.client_id" /></UFormGroup>
            <UFormGroup label="Client secret" :help="oidc.client_secret_set ? 'Guardado (cifrado). Vacío = no cambiar' : 'Requerido'">
              <UInput v-model="oidcSecret" type="password" autocomplete="new-password" />
            </UFormGroup>
            <UFormGroup label="Alcances (scopes)"><UInput v-model="oidc.scopes" placeholder="openid email profile" /></UFormGroup>
            <UFormGroup label="Dominios de correo permitidos" help="Separados por coma. Vacío = cualquiera del proveedor">
              <UInput v-model="oidc.allowed_domains" placeholder="empresa.com" />
            </UFormGroup>
            <UFormGroup label="Claim de grupos" help="Entra ID: groups (ids) o roles · Keycloak: groups">
              <UInput v-model="oidc.groups_claim" placeholder="groups" />
            </UFormGroup>
          </div>
          <RoleMapping v-model:mapping="oidc.group_roles" v-model:default-role="oidc.default_role" :roles="roles" />
          <div class="flex flex-wrap gap-6">
            <UCheckbox v-model="oidc.auto_create" label="Crear el usuario automáticamente en el primer ingreso" />
            <UCheckbox v-model="oidc.sync_role" label="Actualizar el rol en cada ingreso según los grupos" />
            <UCheckbox v-model="oidc.disable_password_login" label="Solo SSO (desactivar usuario y contraseña, excepto superusuarios)" />
          </div>
        </div>
        <template #footer>
          <div class="flex justify-end"><UButton :loading="saving" @click="save('oidc')">Guardar SSO</UButton></div>
        </template>
      </UCard>

      <!-- LDAP -->
      <UCard>
        <template #header>
          <div class="flex items-center justify-between">
            <h2 class="text-xl font-semibold">Active Directory / LDAP</h2>
            <UToggle v-model="ldap.enabled" />
          </div>
        </template>
        <div class="space-y-4">
          <div class="grid grid-cols-1 md:grid-cols-3 gap-4">
            <UFormGroup label="Servidor" required class="md:col-span-2"><UInput v-model="ldap.server" placeholder="dc01.empresa.local" /></UFormGroup>
            <UFormGroup label="Puerto"><UInput v-model.number="ldap.port" type="number" placeholder="636" /></UFormGroup>
          </div>
          <div class="flex flex-wrap gap-6">
            <UCheckbox v-model="ldap.use_ssl" label="LDAPS (SSL, puerto 636)" />
            <UCheckbox v-model="ldap.start_tls" label="StartTLS (puerto 389)" />
            <UCheckbox v-model="ldap.verify_cert" label="Validar certificado del servidor" />
          </div>
          <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
            <UFormGroup label="Formato del usuario para validar" required help="{username} se reemplaza por lo que escribe el usuario">
              <UInput v-model="ldap.bind_template" placeholder="{username}@empresa.local  o  EMPRESA\{username}" />
            </UFormGroup>
            <UFormGroup label="Texto de ayuda en el login"><UInput v-model="ldap.login_hint" placeholder="Usuario de red (ej. jperez)" /></UFormGroup>
            <UFormGroup label="Base de búsqueda" help="Para leer correo, nombre y grupos del usuario">
              <UInput v-model="ldap.search_base" placeholder="DC=empresa,DC=local" />
            </UFormGroup>
            <UFormGroup label="Atributo de usuario"><UInput v-model="ldap.user_attribute" placeholder="sAMAccountName" /></UFormGroup>
            <UFormGroup label="Grupo requerido (opcional)" help="Solo los miembros de este grupo pueden ingresar">
              <UInput v-model="ldap.required_group" placeholder="CN=VozipCX,OU=Grupos,DC=empresa,DC=local" />
            </UFormGroup>
          </div>
          <RoleMapping v-model:mapping="ldap.group_roles" v-model:default-role="ldap.default_role" :roles="roles" />
          <div class="flex flex-wrap gap-6">
            <UCheckbox v-model="ldap.auto_create" label="Crear el usuario automáticamente en el primer ingreso" />
            <UCheckbox v-model="ldap.sync_role" label="Actualizar el rol en cada ingreso según los grupos" />
          </div>
          <div class="border-t pt-4 grid grid-cols-1 md:grid-cols-3 gap-3 items-end">
            <UFormGroup label="Usuario de prueba"><UInput v-model="test.username" /></UFormGroup>
            <UFormGroup label="Contraseña"><UInput v-model="test.password" type="password" autocomplete="new-password" /></UFormGroup>
            <UButton color="gray" variant="outline" :loading="testing" @click="testLdap">Probar conexión</UButton>
          </div>
          <p v-if="testResult" class="text-sm" :class="testResult.ok ? 'text-green-700' : 'text-red-600'">{{ testResult.detail }}</p>
        </div>
        <template #footer>
          <div class="flex justify-end"><UButton :loading="saving" @click="save('ldap')">Guardar LDAP</UButton></div>
        </template>
      </UCard>
    </template>
  </div>
</template>

<script setup lang="ts">
definePageMeta({ middleware: ['auth'] })

const http = useHttp()
const toast = useToast()
const loading = ref(true)
const saving = ref(false)
const testing = ref(false)
const redirectUri = ref('')
const oidcSecret = ref('')
const testResult = ref<any>(null)
const test = reactive({ username: '', password: '' })
const roles = [
  { value: 'admin', label: 'Administrador' }, { value: 'supervisor', label: 'Supervisor' },
  { value: 'analyst', label: 'Analista' }, { value: 'agent', label: 'Agente' },
]

const oidc = ref<any>({})
const ldap = ref<any>({})
const defaults = {
  oidc: { enabled: false, issuer: '', client_id: '', scopes: 'openid email profile', button_label: '', allowed_domains: '',
          groups_claim: 'groups', group_roles: {}, default_role: 'agent', auto_create: true, sync_role: true,
          username_from_email: true, disable_password_login: false },
  ldap: { enabled: false, server: '', port: 636, use_ssl: true, start_tls: false, verify_cert: true, bind_template: '',
          search_base: '', user_attribute: 'sAMAccountName', required_group: '', group_roles: {}, default_role: 'agent',
          auto_create: true, sync_role: true, login_hint: '' },
}

const load = async () => {
  try {
    const data: any = await http.get('/system/auth/')
    oidc.value = { ...defaults.oidc, ...(data.oidc || {}) }
    ldap.value = { ...defaults.ldap, ...(data.ldap || {}) }
    redirectUri.value = data.redirect_uri
  } catch (err) {
    toast.add({ title: 'No se pudo cargar', description: http.errorMessage(err), color: 'red' })
  } finally {
    loading.value = false
  }
}

const save = async (section: 'oidc' | 'ldap') => {
  saving.value = true
  try {
    const body: any = {}
    body[section] = section === 'oidc' ? { ...oidc.value, client_secret: oidcSecret.value } : ldap.value
    const data: any = await http.put('/system/auth/', body)
    oidc.value = { ...defaults.oidc, ...(data.oidc || {}) }
    ldap.value = { ...defaults.ldap, ...(data.ldap || {}) }
    oidcSecret.value = ''
    toast.add({ title: 'Guardado', color: 'green' })
  } catch (err) {
    toast.add({ title: 'No se pudo guardar', description: http.errorMessage(err), color: 'red' })
  } finally {
    saving.value = false
  }
}

const testLdap = async () => {
  testing.value = true
  testResult.value = null
  try {
    testResult.value = await http.post('/system/auth/ldap-test/', { ldap: ldap.value, ...test })
  } catch (err: any) {
    testResult.value = { ok: false, detail: err?.data?.detail || http.errorMessage(err) }
  } finally {
    testing.value = false
  }
}

onMounted(load)
</script>
