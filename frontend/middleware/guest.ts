import { homeForRole } from '~/utils/navigation'

// Destinos permitidos tras el login (?redirect=): solo rutas locales del CRM integrado
export const safeRedirect = (value: unknown): string => {
  const v = typeof value === 'string' ? value : ''
  return v.startsWith('/api/crm/') || v.startsWith('/crm') ? v : ''
}

export default defineNuxtRouteMiddleware(async (to) => {
  const { isAuthenticated, user } = useAuth()
  // Si ya hay sesión, las páginas de invitado (login, recuperar contraseña) no aplican
  if (isAuthenticated.value && ['/login', '/forgot-password', '/reset-password'].includes(to.path)) {
    const redirect = safeRedirect(to.query.redirect)
    if (redirect && process.client) {
      // Viene del CRM con la cookie de acceso vencida: renovarla y volver
      try {
        await $fetch('/api/auth/refresh/', { method: 'POST', headers: { 'X-Requested-With': 'XMLHttpRequest' } })
        window.location.href = redirect
        return abortNavigation()
      } catch {
        useAuthStore().clearAuth()
        return
      }
    }
    return navigateTo(homeForRole(user.value?.role))
  }
})
