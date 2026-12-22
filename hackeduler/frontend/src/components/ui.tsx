import { useEffect, useId, useRef, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { AlertTriangle, Check, Inbox, Loader2, X } from 'lucide-react'
import type { BookingStatus, ReportEntry } from '../api/types'
import { STATUS_BADGE, STATUS_LABELS } from '../lib/status'

export function StatusBadge({ status, concluded }: { status: BookingStatus; concluded?: boolean }) {
  if (concluded && status === 'approved') {       // approved, but the engineer has concluded their part (not completed yet)
    return <span className="inline-flex items-center rounded-full bg-orange-100 px-2 py-0.5 text-xs font-medium whitespace-nowrap text-orange-800 ring-1 ring-inset ring-orange-500/40">Concluded – not completed</span>
  }
  return (
    <span className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium whitespace-nowrap ring-1 ring-inset ${STATUS_BADGE[status]}`}>
      {STATUS_LABELS[status]}
    </span>
  )
}

/** Report-sharing state of a booking, shown identically to every role. */
export function ReportBadge({ shared, type }: { shared?: boolean; type?: string | null }) {
  if (!shared) return <span className="inline-flex items-center rounded-full bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-500 ring-1 ring-slate-500/20 ring-inset">Not shared</span>
  return <span className="inline-flex items-center rounded-full bg-emerald-100 px-2 py-0.5 text-xs font-medium whitespace-nowrap text-emerald-800 ring-1 ring-emerald-600/20 ring-inset">Shared · {type === 'Met' ? 'Met Report' : 'Not Met Report'}</span>
}

/** Report cell: the report type as a link to the shared report (opens in a new tab) when a link exists, else the plain badge. */
export function ReportLink({ shared, type, url, label }: { shared?: boolean; type?: string | null; url?: string | null; label?: string }) {
  if (!shared || !url) return <ReportBadge shared={shared} type={type} />
  const name = type === 'Met' ? 'Met Report' : 'Not Met Report'
  return (
    <a href={url} target="_blank" rel="noopener noreferrer" title="Open the report in SharePoint (new tab)" aria-label={`${label ?? 'Open'} ${name}`}
       className="inline-flex items-center gap-1 rounded-md border border-accent-200 bg-accent-50 px-2 py-0.5 text-xs font-semibold whitespace-nowrap text-accent-700 hover:bg-accent-100">
      <svg viewBox="0 0 24 24" className="h-3.5 w-3.5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M12 3v12m0 0l-4-4m4 4l4-4M5 21h14" /></svg>{name}
    </a>
  )
}

/** Every report shared for a booking, newest first. Older ones are greyed. Admins also see where each came from. */
export function ReportHistory({ reports, showSource }: { reports: ReportEntry[]; showSource?: boolean }) {
  return (
    <ol className="space-y-1.5" aria-label="Reports">
      {reports.map((r) => (
        <li key={r.id} className={`flex flex-wrap items-center gap-x-2 gap-y-1 text-sm ${r.is_current ? '' : 'text-slate-400'}`}>
          <span className={`rounded px-1.5 py-0.5 text-xs font-semibold ${r.is_current ? (r.report_type === 'Met' ? 'bg-blue-100 text-blue-800' : 'bg-amber-100 text-amber-800') : 'bg-slate-100 text-slate-500'}`}>{r.report_label}</span>
          {r.is_current && <span className="text-xs font-medium text-accent-700">current</span>}
          <span className="text-xs">{new Date(r.received_at).toLocaleString(undefined, { day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })}</span>
          {showSource && <span className="text-xs">· {r.source === 'spark' ? 'from Spark' : 'entered manually'}</span>}
          <a href={r.report_url} target="_blank" rel="noopener noreferrer" className={`text-xs underline ${r.is_current ? 'text-accent-700' : 'text-slate-400'}`} aria-label={`Open ${r.report_label}`}>Open</a>
        </li>
      ))}
    </ol>
  )
}

export function Pill({ children, className = 'bg-slate-100 text-slate-700' }: { children: ReactNode; className?: string }) {
  return <span className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-xs font-medium ${className}`}>{children}</span>
}

export function Spinner({ label = 'Loading…' }: { label?: string }) {
  return (
    <div className="flex items-center justify-center gap-2 p-8 text-sm text-slate-500" role="status">
      <Loader2 className="h-4 w-4 animate-spin" /> {label}
    </div>
  )
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="m-4 flex items-start gap-3 rounded-md border border-red-200 bg-red-50 p-4 text-sm text-red-800" role="alert">
      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
      <div className="flex-1">{message}</div>
      {onRetry && <button className="btn-secondary" onClick={onRetry}>Retry</button>}
    </div>
  )
}

export function Empty({ title, hint }: { title: string; hint?: string }) {
  return (
    <div className="flex flex-col items-center justify-center gap-1 p-10 text-center text-slate-500">
      <Inbox className="h-8 w-8 text-slate-300" />
      <div className="text-sm font-medium">{title}</div>
      {hint && <div className="text-xs">{hint}</div>}
    </div>
  )
}

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: string; actions?: ReactNode }) {
  return (
    <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-xl font-semibold text-slate-900">{title}</h1>
        {subtitle && <p className="text-sm text-slate-500">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  )
}

export function Modal({ open, onClose, title, children, footer, size = 'md' }: {
  open: boolean; onClose: () => void; title: ReactNode; children: ReactNode; footer?: ReactNode; size?: 'sm' | 'md' | 'lg' | 'xl'
}) {
  const ref = useRef<HTMLDivElement>(null)
  const titleId = useId()
  // Callers pass inline handlers that change on every render; keep the latest in a ref so the effect below (which
  // moves focus into the dialog) runs only when the dialog opens, not on every keystroke.
  const onCloseRef = useRef(onClose)
  onCloseRef.current = onClose
  useEffect(() => {
    if (!open) return
    const prev = document.activeElement as HTMLElement | null
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onCloseRef.current()
      if (e.key === 'Tab' && ref.current) {
        const f = ref.current.querySelectorAll<HTMLElement>('button,[href],input,select,textarea,[tabindex]:not([tabindex="-1"])')
        if (!f.length) return
        const first = f[0], last = f[f.length - 1]
        if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus() }
        else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus() }
      }
    }
    document.addEventListener('keydown', onKey)
    setTimeout(() => ref.current?.querySelector<HTMLElement>('input,select,textarea,button:not([aria-label="Close"])')?.focus(), 0)
    return () => { document.removeEventListener('keydown', onKey); prev?.focus() }
  }, [open])
  if (!open) return null
  const w = { sm: 'max-w-md', md: 'max-w-xl', lg: 'max-w-3xl', xl: 'max-w-5xl' }[size]
  // Rendered on <body>, not where it is used: a popup opened from the (blurred, sticky) top bar would otherwise be
  // sized and clipped to that bar instead of covering the whole page.
  return createPortal(
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-black/50 p-4 sm:p-8" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div ref={ref} role="dialog" aria-modal="true" aria-labelledby={titleId} className={`card w-full ${w} my-auto`}>
        <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
          <h2 id={titleId} className="text-base font-semibold">{title}</h2>
          <button aria-label="Close" className="btn-ghost p-1" onClick={onClose}><X className="h-4 w-4" /></button>
        </div>
        <div className="max-h-[75vh] overflow-y-auto px-4 py-4">{children}</div>
        {footer && <div className="flex flex-wrap justify-end gap-2 border-t border-slate-200 bg-slate-50 px-4 py-3">{footer}</div>}
      </div>
    </div>,
    document.body,
  )
}

export function Field({ label, children, hint, error, htmlFor }: { label: string; children: ReactNode; hint?: string; error?: string; htmlFor?: string }) {
  return (
    <div>
      <label className="label" htmlFor={htmlFor}>{label}</label>
      {children}
      {hint && !error && <p className="mt-1 text-xs text-slate-500">{hint}</p>}
      {error && <p className="mt-1 text-xs text-red-600 dark:text-red-400">{error}</p>}
    </div>
  )
}

export function KV({ items }: { items: [string, ReactNode][] }) {
  return (
    <dl className="grid grid-cols-1 gap-x-6 gap-y-2 text-sm sm:grid-cols-2">
      {items.map(([k, v]) => (
        <div key={k} className="flex flex-col border-b border-slate-100 pb-1.5">
          <dt className="text-xs font-medium text-slate-500">{k}</dt>
          <dd className="break-words text-slate-900">{v ?? '—'}</dd>
        </div>
      ))}
    </dl>
  )
}

export function StatCard({ label, value, icon, tone = 'slate', hint }: { label: string; value: ReactNode; icon?: ReactNode; tone?: string; hint?: string }) {
  const tones: Record<string, string> = {
    slate: 'bg-slate-100 text-slate-700', green: 'bg-emerald-100 text-emerald-700', red: 'bg-red-100 text-red-700',
    blue: 'bg-blue-100 text-blue-700', amber: 'bg-amber-100 text-amber-700', violet: 'bg-violet-100 text-violet-700',
  }
  return (
    <div className="card flex items-center gap-3 p-4">
      {icon && <div className={`rounded-lg p-2 ${tones[tone]}`}>{icon}</div>}
      <div className="min-w-0">
        <div className="text-2xl font-semibold tabular-nums">{value}</div>
        <div className="text-xs leading-tight font-medium text-slate-500">{label}</div>
        {hint && <div className="text-xs text-slate-400">{hint}</div>}
      </div>
    </div>
  )
}


/** The admin's "suitable to scan" decision: Yes, No, or not decided yet (older and pending bookings). */
export function ScanPill({ value, long = false }: { value?: boolean | null; long?: boolean }) {
  if (value === true) return <Pill className="bg-emerald-100 text-emerald-800"><Check className="h-3 w-3" />{long ? 'Yes – suitable to scan' : 'Suitable to scan'}</Pill>
  if (value === false) return <Pill className="bg-red-100 text-red-800"><X className="h-3 w-3" />{long ? 'No – not suitable' : 'Not suitable'}</Pill>
  return <Pill>Not decided</Pill>
}
