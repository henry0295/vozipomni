/**
 * Envoltorio global de $fetch para llamadas a la API.
 *
 * Muchas páginas usan `$fetch('/api/...', { headers: authHeaders() })` directamente,
 * saltándose el plugin $api. Este plugin intercepta TODAS esas llamadas y:
 *   1. Envía la sesión (cookies httpOnly) y el encabezado anti-CSRF X-Requested-With
 *   2. Si la API responde 401, renueva la sesión (/auth/refresh/) y REINTENTA una vez
 *   3. Si la renovación falla, limpia la sesión y redirige a /login
 *
 * Así no hay que tocar cada llamada existente para obtener auto-refresh.
 */
export default defineNuxtPlugin(() => {
  const config = useRuntimeConfig()
  const original = globalThis.$fetch
  const apiBase = String(config.public.apiBase || '/api').replace(/\/$/, '')

  const urlOf = (request: any): string =>
    typeof request === 'string' ? request : (request?.url ?? '')

  const isApiUrl = (url: string) =>
    url.startsWith('/api/') || (apiBase && url.startsWith(apiBase + '/'))

  // Endpoints de auth no deben reintentarse ni recibir token viejo
  const isAuthEndpoint = (url: string) =>
    /\/auth\/(login|refresh|password-reset)/.test(url)

  // La sesión va en cookies httpOnly: quitar "Authorization: Bearer null" que algunas
  // páginas antiguas aún construyen desde localStorage y añadir el anti-CSRF
  const withSession = (opts: any = {}) => {
    const headers = new Headers(opts.headers || {})
    const auth = headers.get('Authorization') || ''
    if (/^Bearer\s*(null|undefined)?\s*$/i.test(auth)) headers.delete('Authorization')
    headers.set('X-Requested-With', 'XMLHttpRequest')
    return { ...opts, headers }
  }

  let refreshing: Promise<boolean> | null = null

  const refreshSession = (): Promise<boolean> => {
    if (refreshing) return refreshing
    refreshing = (async () => {
      try {
        await original(`${apiBase}/auth/refresh/`, {
          method: 'POST',
          headers: { 'X-Requested-With': 'XMLHttpRequest' },
        })
        return true
      } catch {
        return false
      } finally {
        refreshing = null
      }
    })()
    return refreshing
  }

  const is401 = (err: any) =>
    err?.response?.status === 401 || err?.statusCode === 401 || err?.status === 401

  const wrapped = (async (request: any, opts: any = {}) => {
    const url = urlOf(request)
    if (!isApiUrl(url)) {
      return original(request, opts)
    }
    if (isAuthEndpoint(url)) {
      return original(request, withSession(opts))
    }
    try {
      return await original(request, withSession(opts))
    } catch (err: any) {
      if (!is401(err)) throw err
      if (await refreshSession()) {
        return await original(request, withSession(opts))
      }
      // Sesión expirada definitivamente
      try { useAuthStore().clearAuth() } catch { /* ignore */ }
      if (!location.pathname.startsWith('/login')) {
        navigateTo('/login')
      }
      throw err
    }
  }) as typeof $fetch

  // Conservar la API auxiliar de ofetch
  ;(wrapped as any).raw = original.raw
  ;(wrapped as any).native = original.native
  ;(wrapped as any).create = original.create

  globalThis.$fetch = wrapped
})
