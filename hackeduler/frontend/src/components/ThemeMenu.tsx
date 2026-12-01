import { useEffect, useRef, useState } from 'react'
import { Check, Monitor, Moon, Palette, PanelLeft, PanelTop, Sun } from 'lucide-react'
import { useTheme, type UiMode, type UiStyle } from '../lib/theme'

const STYLES: { id: UiStyle; label: string; hint: string; icon: typeof PanelLeft }[] = [
  { id: 'A', label: 'Style A', hint: 'Sidebar · indigo', icon: PanelLeft },
  { id: 'B', label: 'Style B', hint: 'Top bar · teal', icon: PanelTop },
]
const MODES: { id: UiMode; label: string; icon: typeof Sun }[] = [
  { id: 'light', label: 'Light', icon: Sun },
  { id: 'dark', label: 'Dark', icon: Moon },
  { id: 'system', label: 'System', icon: Monitor },
]

/** The two choices (style A/B, light/dark/system) as radio groups. Used on the sign-in page and inside the menu. */
export function ThemeControls({ compact = false }: { compact?: boolean }) {
  const { style, mode, setStyle, setMode } = useTheme()
  return (
    <div className={compact ? 'space-y-2' : 'space-y-3'}>
      <fieldset>
        <legend className="label">Style</legend>
        <div className="grid grid-cols-2 gap-2" role="radiogroup" aria-label="Style">
          {STYLES.map(({ id, label, hint, icon: Icon }) => (
            <button key={id} type="button" role="radio" aria-checked={style === id} onClick={() => setStyle(id)}
              className={`flex items-center gap-2 rounded-lg border px-2.5 py-2 text-left text-sm transition ${style === id ? 'border-accent bg-accent-50 text-accent-800' : 'border-slate-200 text-slate-700 hover:bg-slate-50'}`}>
              <Icon className="h-4 w-4 shrink-0" aria-hidden />
              <span className="min-w-0"><span className="block font-medium leading-tight">{label}</span>{!compact && <span className="block text-[11px] leading-tight text-slate-500">{hint}</span>}</span>
            </button>
          ))}
        </div>
      </fieldset>
      <fieldset>
        <legend className="label">Mode</legend>
        <div className="grid grid-cols-3 gap-1 rounded-lg bg-slate-100 p-1" role="radiogroup" aria-label="Mode">
          {MODES.map(({ id, label, icon: Icon }) => (
            <button key={id} type="button" role="radio" aria-checked={mode === id} onClick={() => setMode(id)}
              className={`flex items-center justify-center gap-1.5 rounded-md px-2 py-1.5 text-xs font-medium transition ${mode === id ? 'bg-surface text-accent-800 shadow-sm' : 'text-slate-600 hover:text-slate-900'}`}>
              <Icon className="h-3.5 w-3.5" aria-hidden />{label}
            </button>
          ))}
        </div>
      </fieldset>
    </div>
  )
}

/** Header button that opens the appearance menu. Saves the choice to the signed-in person's account. */
export function ThemeMenu() {
  const { isDefault, reset, defaults } = useTheme()
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const onDown = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false) }
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false) }
    document.addEventListener('mousedown', onDown); document.addEventListener('keydown', onKey)
    return () => { document.removeEventListener('mousedown', onDown); document.removeEventListener('keydown', onKey) }
  }, [open])
  return (
    <div className="relative" ref={box}>
      <button type="button" className="btn-secondary px-2" aria-label="Appearance" aria-haspopup="dialog" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        <Palette className="h-4 w-4" aria-hidden />
      </button>
      {open && (
        <div role="dialog" aria-label="Appearance" className="card absolute right-0 z-40 mt-2 w-72 space-y-3 p-3 shadow-lg">
          <div className="text-sm font-semibold">Appearance</div>
          <ThemeControls />
          <div className="flex items-center justify-between border-t border-slate-200 pt-2 text-xs text-slate-500">
            <span>Saved to your account</span>
            <button type="button" className="inline-flex items-center gap-1 font-medium text-accent-700 hover:underline disabled:cursor-default disabled:text-slate-400 disabled:no-underline" disabled={isDefault} onClick={reset}>
              {isDefault ? <><Check className="h-3 w-3" />Using default</> : `Use default (${defaults.style} · ${defaults.mode})`}
            </button>
          </div>
        </div>
      )}
    </div>
  )
}
