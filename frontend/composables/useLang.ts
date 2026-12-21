/**
 * Idioma de la interfaz (es / en).
 *
 * - Preferencia del usuario (localStorage) > idioma del sistema (Ajustes > General) > es.
 * - t('Texto en español') devuelve la traducción si existe; si no, el mismo texto.
 *   Así las pantallas se traducen por partes sin cambiar las que aún no lo están.
 *
 * Diccionarios en utils/i18n/*.ts (clave = texto original en español).
 */
import { EN } from '~/utils/i18n/en'

export type Lang = 'es' | 'en'
const STORAGE_KEY = 'vozipcx_lang'
const DICTS: Record<Lang, Record<string, string>> = { es: {}, en: EN }

export const useLang = () => {
  const lang = useState<Lang>('ui-lang', () => {
    if (process.client) {
      const saved = localStorage.getItem(STORAGE_KEY)
      if (saved === 'en' || saved === 'es') return saved
    }
    return 'es'
  })

  const setLang = (value: Lang, persist = true) => {
    lang.value = value
    if (process.client) {
      if (persist) localStorage.setItem(STORAGE_KEY, value)
      document.documentElement.lang = value
    }
  }

  /** Idioma por defecto del sistema, si el usuario no eligió uno */
  const loadSystemDefault = async () => {
    if (!process.client || localStorage.getItem(STORAGE_KEY)) return
    try {
      const data: any = await $fetch('/api/system/settings/')
      if (data?.language === 'en' || data?.language === 'es') setLang(data.language, false)
    } catch { /* sin sesión o sin permisos */ }
  }

  const t = (text: string, vars?: Record<string, string | number>) => {
    let out = DICTS[lang.value]?.[text] ?? text
    if (vars) for (const [k, v] of Object.entries(vars)) out = out.replaceAll(`{${k}}`, String(v))
    return out
  }

  return { lang, setLang, loadSystemDefault, t }
}
