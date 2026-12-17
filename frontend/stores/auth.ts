import { defineStore } from 'pinia'

interface User {
  id: number
  username: string
  email: string
  name: string
  avatar?: string
  role: string
  permissions?: string[]
}

interface AuthState {
  user: User | null
}

/**
 * Sesión del navegador.
 *
 * Los tokens JWT viajan SOLO en cookies httpOnly que pone el backend (vozip_access /
 * vozip_refresh): el JavaScript no los ve, así un XSS no puede robar la sesión.
 * Aquí solo se guarda el perfil del usuario (nombre, rol) para pintar la interfaz.
 */
const LEGACY_KEYS = ['auth_token', 'auth_refresh_token']

export const useAuthStore = defineStore('auth', {
  state: (): AuthState => ({
    user: null
  }),

  getters: {
    isAuthenticated: (state) => !!state.user,
    // Compatibilidad: código que comprobaba `authStore.token` para saber si hay sesión
    token: (state) => (state.user ? 'cookie' : null)
  },

  actions: {
    setAuth(_token: string | null | undefined, user: User) {
      this.setUser(user)
    },

    setUser(user: User) {
      this.user = user
      if (process.client) {
        localStorage.setItem('auth_user', JSON.stringify(user))
        LEGACY_KEYS.forEach(k => localStorage.removeItem(k))
      }
    },

    clearAuth() {
      this.user = null
      if (process.client) {
        localStorage.removeItem('auth_user')
        LEGACY_KEYS.forEach(k => localStorage.removeItem(k))
        try {
          useCookie('access_token').value = null
          useCookie('refresh_token').value = null
        } catch { /* fuera de setup */ }

        // Limpiar toasts pendientes para evitar notificaciones "fantasma"
        try {
          const toast = useToast()
          toast.toasts.value.forEach(t => toast.remove(t.id))
        } catch {
          // useToast puede no estar disponible fuera de un componente; ignorar
        }
      }
    },

    loadFromStorage() {
      if (!process.client) return
      // Tokens de versiones anteriores (localStorage): ya no se usan
      LEGACY_KEYS.forEach(k => localStorage.removeItem(k))
      const userStr = localStorage.getItem('auth_user')
      if (!userStr || userStr === 'undefined' || userStr === 'null') return
      try {
        this.user = JSON.parse(userStr)
      } catch (error) {
        console.error('Error loading auth from storage:', error)
        this.clearAuth()
      }
    }
  }
})
