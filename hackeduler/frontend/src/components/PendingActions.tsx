import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { ClipboardCheck, Trash2 } from 'lucide-react'
import { get, post, validationMessage } from '../api/client'
import type { BookingStatus } from '../api/types'
import { fmt } from '../lib/dates'
import { STATUS_ROW } from '../lib/status'
import { useToast } from '../lib/toast'
import { ConfirmDialog } from './ConfirmDialog'
import { Modal, Spinner } from './ui'

type Item = {
  kind: 'complete' | 'report'; concluded?: boolean; concluded_note?: string | null; booking_id: string; application_name: string; application_version: string
  activity_name: string | null; start_date: string | null; end_date: string | null; days_since_end: number | null; status: BookingStatus
}
type Engineer = { resource_id: string; code: string; name: string; items: Item[] }
type Data = {
  as_of: string
  counts: { total: number; complete: number; report: number; engineers_with_items: number; engineers_without_items: number }
  engineers: Engineer[]
}
type Filter = 'all' | 'complete' | 'report'

const days = (n: number | null, kind: Item['kind']) =>
  n == null ? '' : kind === 'complete' ? (n <= 0 ? 'ended today' : `${n} day${n === 1 ? '' : 's'} overdue`) : n <= 0 ? 'finished today' : `Finished ${n} day${n === 1 ? '' : 's'} ago`

/** Admin header button: everything the engineers still have to do (mark complete / share report), in one popup. */
export function PendingActions({ mine = false }: { mine?: boolean } = {}) {
  const [data, setData] = useState<Data | null>(null)
  const [open, setOpen] = useState(false)
  const [filter, setFilter] = useState<Filter>('all')
  const [loading, setLoading] = useState(false)
  const [failed, setFailed] = useState(false)
  const [del, setDel] = useState<Item | null>(null)
  const toast = useToast()

  const load = () => {
    setLoading(true)
    Promise.resolve(get<Data>(mine ? '/api/resource/pending-actions' : '/api/admin/pending-actions'))
      .then((d) => { if (d?.counts) { setData(d); setFailed(false) } })
      .catch(() => setFailed(true))
      .finally(() => setLoading(false))
  }
  useEffect(load, [])

  const total = data?.counts.total ?? 0
  const groups = (data?.engineers ?? [])
    .map((e) => ({ ...e, items: e.items.filter((i) => filter === 'all' || i.kind === filter) }))
    .filter((e) => e.items.length)

  return (
    <>
      <button type="button" className="btn-secondary relative px-2" aria-label={`${mine ? 'My' : 'Engineer'} pending actions${total ? `, ${total} pending` : ''}`} title={mine ? 'My pending actions' : 'Engineer pending actions'}
        onClick={() => { setOpen(true); load() }}>
        <ClipboardCheck className="h-4 w-4" aria-hidden />
        {total > 0 && <span className="absolute -right-1.5 -top-1.5 min-w-[1.1rem] rounded-full bg-red-600 px-1 text-center text-[10px] font-semibold leading-[1.1rem] text-white">{total}</span>}
      </button>
      <Modal open={open} onClose={() => setOpen(false)} size="lg" title={`${mine ? 'My' : 'Engineer'} pending actions${data ? ` – as of ${fmt(data.as_of)}` : ''}`}
        footer={<button className="btn-primary" onClick={() => setOpen(false)}>Close</button>}>
        {loading && !data ? <Spinner /> : failed && !data ? <p className="text-sm text-red-700">Could not load the pending actions.</p> : data && (
          <div className="space-y-4 text-sm">
            <div className="flex flex-wrap items-center gap-2">
              {([['all', `All (${data.counts.total})`], ['complete', `To mark complete (${data.counts.complete})`], ['report', `Reports to share (${data.counts.report})`]] as [Filter, string][]).map(([k, label]) => (
                <button key={k} type="button" aria-pressed={filter === k} onClick={() => setFilter(k)}
                  className={`rounded-full border px-3 py-1 text-xs font-medium ${filter === k ? 'border-accent-600 bg-accent-600 text-white' : 'border-slate-300 bg-white text-slate-700'}`}>{label}</button>
              ))}
            </div>
            {!mine && <p className="text-slate-600">Across {data.counts.engineers_with_items} engineer{data.counts.engineers_with_items === 1 ? '' : 's'} · {data.counts.engineers_without_items} {data.counts.engineers_without_items === 1 ? 'has' : 'have'} nothing pending</p>}
            {groups.length === 0 && <p className="rounded-md border border-slate-200 p-4 text-center text-slate-600">Nothing pending. All caught up.</p>}
            {groups.map((e) => (
              <section key={e.resource_id} aria-label={e.name}>
                <h3 className="mb-1 flex items-center justify-between font-semibold"><span>{e.name} <span className="font-normal text-slate-500">({e.code})</span></span><span className="text-xs font-normal text-slate-500">{e.items.length} pending</span></h3>
                <ul className="space-y-1.5">
                  {e.items.map((i) => (
                    <li key={i.kind + i.booking_id} className={`flex flex-wrap items-center gap-x-3 gap-y-1 rounded-md border border-slate-200 px-3 py-2 ${STATUS_ROW[i.status]}`}>
                      <span className="rounded bg-white/70 px-1.5 py-0.5 text-[11px] font-semibold ring-1 ring-slate-300 dark:bg-slate-800/60">{i.kind === 'complete' ? (i.concluded ? 'Concluded – mark complete' : 'Mark complete') : 'Share report'}</span>
                      <span className="min-w-0 flex-1">
                        <b>{i.application_name}</b> <span className="text-slate-600">v{i.application_version}</span>{i.activity_name ? ` · ${i.activity_name}` : ''}
                        <span className="block text-xs text-slate-600">{fmt(i.start_date)} – {fmt(i.end_date)} · {days(i.days_since_end, i.kind)} · <span className="font-mono">{i.booking_id.slice(0, 8)}</span></span>
                      </span>
                      <Link className="text-xs text-accent-700 underline" to={mine ? `/assignments?booking=${i.booking_id}` : `/admin/bookings?booking=${i.booking_id}`} onClick={() => setOpen(false)}>Open booking</Link>
                      {!mine && <button type="button" className="btn-secondary px-2 py-0.5 text-xs text-red-700" aria-label={`Remove ${i.application_name} from the pending list`} onClick={() => setDel(i)}><Trash2 className="h-3.5 w-3.5" />Remove</button>}
                    </li>
                  ))}
                </ul>
              </section>
            ))}
          </div>
        )}
      </Modal>
      <ConfirmDialog open={!!del} title="Remove from the pending list?" tone="danger" confirmLabel="Remove" requireReason={false} reasonLabel="Note (optional)" onClose={() => setDel(null)}
        message={<><b>{del?.application_name}</b> needs no action (for example a test or project booking). It will no longer show here or in any engineer's pending list and login reminder. <b>The booking itself is not deleted or changed</b>; you can show it again from the booking's details.</>}
        onConfirm={async (note) => {
          if (!del) return
          try { await post(`/api/admin/bookings/${del.booking_id}/dismiss-pending`, { note: note || null }); toast('success', 'Removed from the pending lists'); setDel(null); load() }
          catch (e) { toast('error', validationMessage(e)) }
        }} />
    </>
  )
}
