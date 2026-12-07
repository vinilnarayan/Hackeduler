/** Planned vs utilised working days of a booking. "Utilised" is worked out automatically when the booking is completed. */
export function DaysCell({ b }: { b: { days_planned?: number | null; days_utilized?: number | null; status?: string } }) {
  if (b.days_planned == null && b.days_utilized == null) return <span className="text-xs text-slate-400">—</span>
  const diff = b.days_utilized != null && b.days_planned != null ? b.days_utilized - b.days_planned : 0
  return (
    <div className="text-xs leading-5">
      <div>Planned <b>{b.days_planned ?? '—'}</b></div>
      <div>Utilised <b>{b.days_utilized ?? '—'}</b>{diff !== 0 && <span className={`ml-1 font-medium ${diff < 0 ? 'text-emerald-700' : 'text-red-700'}`}>{diff > 0 ? `+${diff}` : `−${Math.abs(diff)}`}</span>}</div>
    </div>
  )
}
