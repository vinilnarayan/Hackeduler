import { useEffect, useState } from 'react'
import { get } from '../api/client'
import { fmt } from '../lib/dates'
import { Modal } from './ui'

type Item = { id: string; application_name: string; application_version: string; activity_name: string; start_date: string | null; end_date: string | null; poc_name: string; poc_email: string; pci_dss_scope?: boolean }
type Today = { date: string; items: Item[]; on_leave: { start_date: string; end_date: string } | null }
export const TODAY_KEY = 'today-reminder-shown'

/** Once per login: what the engineer is working on today. Only a reminder, nothing to click through.
 *  `onDone` fires when there is nothing to show, was shown already, or the popup is closed (the next popup can open). */
export function TodayReminder({ onDone }: { onDone: () => void }) {
  const [data, setData] = useState<Today | null>(null)
  const [open, setOpen] = useState(false)

  useEffect(() => {
    let live = true
    let shown = false
    try { shown = sessionStorage.getItem(TODAY_KEY) === '1' } catch { /* storage may be unavailable */ }
    if (shown) { onDone(); return }
    Promise.resolve(get<Today>('/api/resource/today')).then((r) => {
      if (!live) return
      if (r && (r.items?.length || r.on_leave)) { setData(r); setOpen(true) } else onDone()
    }).catch(() => live && onDone())
    return () => { live = false }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const close = () => {
    setOpen(false)
    try { sessionStorage.setItem(TODAY_KEY, '1') } catch { /* ignore */ }
    onDone()
  }
  if (!data) return null
  return (
    <Modal open={open} onClose={close} size="lg" title={`Today – ${fmt(data.date, 'EEEE, dd MMM yyyy')}`}
      footer={<button className="btn-primary" onClick={close}>Got it</button>}>
      {data.on_leave && <p className="mb-3 rounded-md border border-sky-200 bg-sky-50 p-3 text-sm">You are on leave today ({fmt(data.on_leave.start_date)} – {fmt(data.on_leave.end_date)}).</p>}
      {data.items.length > 0 && <p className="mb-3 text-sm text-slate-600">{data.items.length === 1 ? 'You have 1 activity today.' : `You have ${data.items.length} activities today.`}</p>}
      <ul className="space-y-2">
        {data.items.map((i) => (
          <li key={i.id} className="rounded-md border border-slate-200 p-3 text-sm">
            <div className="font-semibold">{i.application_name} {i.application_version}</div>
            <div className="font-mono text-[11px] break-all text-slate-500">Booking ID: {i.id}</div>
            <div className="text-slate-600">{i.activity_name} · {fmt(i.start_date, 'dd MMM')} – {fmt(i.end_date)}</div>
            <div className="text-xs text-slate-500">POC: {i.poc_name} · {i.poc_email}</div>
          </li>
        ))}
      </ul>
    </Modal>
  )
}
