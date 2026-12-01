import { useEffect, useState } from 'react'
import { BellRing } from 'lucide-react'
import { get, post, validationMessage } from '../api/client'
import { fmt } from '../lib/dates'
import { useToast } from '../lib/toast'
import { Modal, Pill } from './ui'

type Item = { id: string; application_name: string; application_version: string; activity_name: string; start_date: string | null; end_date: string | null; days_ago: number }
export const REMINDER_KEY = 'completion-reminder-shown'

const ago = (n: number) => (n <= 0 ? 'today' : n === 1 ? '1 day ago' : `${n} days ago`)

/** Engineers: bookings whose end date has passed but that are still Approved (nothing completes them automatically).
 *  Opens once per login as a popup and stays as a banner until every booking has been marked completed. */
export function CompletionReminder({ wait = false }: { wait?: boolean } = {}) {
  const toast = useToast()
  const [items, setItems] = useState<Item[]>([])
  const [done, setDone] = useState<string[]>([])
  const [open, setOpen] = useState(false)
  const [pending, setPending] = useState(false)       // should open once the "today" popup (if any) has been closed
  useEffect(() => { if (pending && !wait) { setOpen(true); setPending(false) } }, [pending, wait])
  const [busy, setBusy] = useState<string | null>(null)

  useEffect(() => {
    let live = true
    Promise.resolve(get<{ items: Item[] }>('/api/resource/pending-completion')).then((r) => {
      if (!live || !r?.items) return
      setItems(r.items)
      let shown = false
      try { shown = sessionStorage.getItem(REMINDER_KEY) === '1' } catch { /* storage may be unavailable */ }
      if (r.items.length && !shown) setPending(true)
    }).catch(() => undefined)
    return () => { live = false }
  }, [])

  const close = () => {
    setOpen(false)
    try { sessionStorage.setItem(REMINDER_KEY, '1') } catch { /* ignore */ }
  }
  const left = items.filter((i) => !done.includes(i.id))
  if (!items.length) return null

  async function one(id: string) {
    setBusy(id)
    try { await post(`/api/resource/bookings/${id}/complete`, {}); setDone((d) => [...d, id]) } catch (e) { toast('error', validationMessage(e)) } finally { setBusy(null) }
  }
  async function all() {
    setBusy('all')
    try { await post('/api/resource/pending-completion/complete-all', {}); setDone(items.map((i) => i.id)); toast('success', 'Bookings marked completed') } catch (e) { toast('error', validationMessage(e)) } finally { setBusy(null) }
  }

  return (
    <>
      {left.length > 0 && (
        <div role="status" className="mb-4 flex flex-wrap items-center gap-3 rounded-md border border-amber-300 bg-amber-50 px-4 py-2.5 text-sm">
          <BellRing className="h-4 w-4 text-amber-700" aria-hidden />
          <span className="flex-1"><b>{left.length} of your booking{left.length === 1 ? ' has' : 's have'} ended but {left.length === 1 ? 'is' : 'are'} not marked completed.</b> Please close {left.length === 1 ? 'it' : 'them'} once the testing is done.</span>
          <button className="btn-secondary" onClick={() => setOpen(true)}>Review &amp; complete</button>
        </div>
      )}
      <Modal open={open} onClose={close} size="xl"
        title={left.length ? `${left.length} assignment${left.length === 1 ? '' : 's'} need${left.length === 1 ? 's' : ''} to be closed` : 'All caught up'}
        footer={left.length
          ? <><button className="btn-secondary" onClick={close}>Remind me later</button><button className="btn-primary" disabled={busy !== null} onClick={all}>{busy === 'all' ? 'Saving…' : 'Mark all as completed'}</button></>
          : <button className="btn-primary" onClick={close}>Close</button>}>
        <p className="mb-3 text-sm text-slate-600">{left.length
          ? <>These bookings have ended, but are still <b>Approved</b>. Please mark each one as completed once the testing is done.</>
          : 'Every ended booking assigned to you is now marked completed. Thank you!'}</p>
        <div className="overflow-x-auto rounded-md border border-slate-200">
          <table className="w-full text-sm">
            <thead className="bg-slate-50 text-left text-xs uppercase text-slate-600"><tr><th className="px-3 py-2">Application</th><th className="px-3 py-2">Activity</th><th className="px-3 py-2">Dates</th><th className="px-3 py-2">Ended</th><th className="px-3 py-2" /></tr></thead>
            <tbody>
              {items.map((i) => {
                const d = done.includes(i.id)
                return (
                  <tr key={i.id} className={`border-t border-slate-100 ${d ? 'opacity-55' : ''}`}>
                    <td className="px-3 py-2"><div className="font-medium">{i.application_name} {i.application_version}</div><div className="font-mono text-[11px] text-slate-500">{i.id}</div></td>
                    <td className="px-3 py-2">{i.activity_name}</td>
                    <td className="px-3 py-2 whitespace-nowrap">{fmt(i.start_date, 'dd MMM')} – {fmt(i.end_date)}</td>
                    <td className="px-3 py-2"><Pill className="bg-amber-100 text-amber-800">{ago(i.days_ago)}</Pill></td>
                    <td className="px-3 py-2 text-right">{d ? <span className="font-semibold text-emerald-700">✔ Marked completed</span>
                      : <button className="btn-primary" disabled={busy !== null} onClick={() => one(i.id)}>{busy === i.id ? 'Saving…' : 'Mark as completed'}</button>}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
        <p className="mt-3 text-xs text-slate-500">“Remind me later” hides this until your next login. Nothing is emailed when you mark a booking completed.</p>
      </Modal>
    </>
  )
}
