import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { get, patch } from '../api/client'
import { useAuth } from './auth'

/** Look of the app: style A = sidebar, style B = top bar. Mode: light, dark, or follow the device. */
export type UiStyle = 'A' | 'B'
export type UiMode = 'light' | 'dark' | 'system'

interface Choice { style: UiStyle | null; mode: UiMode | null }
interface Defaults { style: UiStyle; mode: UiMode }

export const THEME_KEY = 'hackeduler-theme'                 // this browser's own choice (works before sign-in)
export const THEME_DEFAULTS_KEY = 'hackeduler-theme-defaults' // the organisation default last seen (stops a flash on the login page)
const FALLBACK: Defaults = { style: 'A', mode: 'system' }

const isStyle = (v: unknown): v is UiStyle => v === 'A' || v === 'B'
const isMode = (v: unknown): v is UiMode => v === 'light' || v === 'dark' || v === 'system'

function readJson(key: string): Record<string, unknown> {
  try { return JSON.parse(localStorage.getItem(key) || '{}') ?? {} } catch { return {} }
}
function writeJson(key: string, value: unknown) {
  try { localStorage.setItem(key, JSON.stringify(value)) } catch { /* storage blocked: the choice lasts for this visit only */ }
}
function readChoice(): Choice {
  const c = readJson(THEME_KEY)
  return { style: isStyle(c.style) ? c.style : null, mode: isMode(c.mode) ? c.mode : null }
}
function readDefaults(): Defaults {
  const d = readJson(THEME_DEFAULTS_KEY)
  return { style: isStyle(d.style) ? d.style : FALLBACK.style, mode: isMode(d.mode) ? d.mode : FALLBACK.mode }
}
const prefersDark = () => typeof window !== 'undefined' && !!window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches

interface ThemeCtx {
  style: UiStyle                      // what is shown now
  mode: UiMode                        // the setting (light / dark / system)
  resolvedMode: 'light' | 'dark'      // what "system" turned into
  defaults: Defaults                  // the organisation default
  isDefault: boolean                  // no personal choice at all
  setStyle: (s: UiStyle) => void
  setMode: (m: UiMode) => void
  reset: () => void                   // back to the organisation default
  refreshDefaults: () => void         // after an admin changes the default
}

const noop = () => undefined
const Ctx = createContext<ThemeCtx>({
  style: 'A', mode: 'system', resolvedMode: 'light', defaults: FALLBACK, isDefault: true,
  setStyle: noop, setMode: noop, reset: noop, refreshDefaults: noop,
})

export function ThemeProvider({ children }: { children: ReactNode }) {
  const { user } = useAuth()
  const [choice, setChoice] = useState<Choice>(readChoice)
  const [defaults, setDefaults] = useState<Defaults>(readDefaults)
  const [systemDark, setSystemDark] = useState(prefersDark)
  const loadedFor = useRef<string | null>(null)

  const style: UiStyle = choice.style ?? defaults.style
  const mode: UiMode = choice.mode ?? defaults.mode
  const resolvedMode: 'light' | 'dark' = mode === 'system' ? (systemDark ? 'dark' : 'light') : mode

  const refreshDefaults = useCallback(() => {
    get<{ style: string; mode: string }>('/api/auth/ui-defaults')
      .then((d) => {
        if (!isStyle(d?.style) || !isMode(d?.mode)) return
        const next = { style: d.style, mode: d.mode }
        setDefaults(next)
        writeJson(THEME_DEFAULTS_KEY, next)
      })
      .catch(() => undefined)   // keep what we have; the login page must work even if this call fails
  }, [])
  useEffect(() => { refreshDefaults() }, [refreshDefaults, user?.id])

  // Signing in: the person's saved choice (if any) wins over this browser's, and this browser then remembers it.
  useEffect(() => {
    if (!user?.id || loadedFor.current === user.id) return
    loadedFor.current = user.id
    const style = isStyle(user.ui_style) ? user.ui_style : null
    const mode = isMode(user.ui_mode) ? user.ui_mode : null
    if (!style && !mode) return
    setChoice((c) => {
      const next = { style: style ?? c.style, mode: mode ?? c.mode }
      writeJson(THEME_KEY, next)
      return next
    })
  }, [user?.id, user?.ui_style, user?.ui_mode])
  useEffect(() => { if (!user) loadedFor.current = null }, [user])

  // follow the device while the mode is "system"
  useEffect(() => {
    if (typeof window === 'undefined' || !window.matchMedia) return
    const mq = window.matchMedia('(prefers-color-scheme: dark)')
    const on = () => setSystemDark(mq.matches)
    mq.addEventListener?.('change', on)
    return () => mq.removeEventListener?.('change', on)
  }, [])

  // put the look on <html>, where the CSS reads it
  useEffect(() => {
    const el = document.documentElement
    el.setAttribute('data-style', style.toLowerCase())
    el.setAttribute('data-mode', resolvedMode)
  }, [style, resolvedMode])

  const save = useCallback((next: Choice, body: { ui_style?: UiStyle | null; ui_mode?: UiMode | null }) => {
    setChoice(next)
    writeJson(THEME_KEY, next)
    if (user) patch('/api/auth/preferences', body).catch(() => undefined)   // best effort: the look still changes in this browser
  }, [user])

  const value = useMemo<ThemeCtx>(() => ({
    style, mode, resolvedMode, defaults, isDefault: choice.style === null && choice.mode === null,
    setStyle: (s) => save({ ...choice, style: s }, { ui_style: s }),
    setMode: (m) => save({ ...choice, mode: m }, { ui_mode: m }),
    reset: () => {
      setChoice({ style: null, mode: null })
      try { localStorage.removeItem(THEME_KEY) } catch { /* ignore */ }
      if (user) patch('/api/auth/preferences', { ui_style: null, ui_mode: null }).catch(() => undefined)
    },
    refreshDefaults,
  }), [style, mode, resolvedMode, defaults, choice, save, user, refreshDefaults])

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

export const useTheme = () => useContext(Ctx)
