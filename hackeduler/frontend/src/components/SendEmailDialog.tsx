import { useState } from 'react'
import { get, post, validationMessage } from '../api/client'
import type { AdminBooking } from '../api/types'
import { useAsync } from '../lib/useAsync'
import { useToast } from '../lib/toast'
import { Modal } from './ui'

const LEVELS = [['low', 'Low'], ['medium', 'Medium'], ['high', 'High']] as const
export type Importance = (typeof LEVELS)[number][0]

/** An administrator's own message to the POC of each selected booking: one email per booking, the admin notification
 *  recipients always in Cc, sent in the same branded template as every other email. */
export function SendEmailDialog({ open, bookings, onClose, onSent }: { open: boolean; bookings: AdminBooking[]; onClose: () => void; onSent: () => void }) {
  const toast = useToast()
  const settings = useAsync<{ values: { admin_notification_recipients?: string[] } }>(() => Promise.resolve(get('/api/admin/settings')), [])
  const [importance, setImportance] = useState<Importance>('low')
  const [subject, setSubject] = useState('')
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  const cc = settings.data?.values?.admin_notification_recipients ?? []
  const ok = subject.trim().length > 0 && message.trim().length > 0 && bookings.length > 0

  async function send() {
    setBusy(true)
    try {
      const r = await post<{ queued: number; skipped: { application_name: string; reason: string }[] }>('/api/admin/bookings/send-email',
        { booking_ids: bookings.map((b) => b.id), subject: subject.trim(), message, importance })
      toast(r.skipped.length ? 'error' : 'success', `${r.queued} email${r.queued === 1 ? '' : 's'} queued` +
        (r.skipped.length ? `. Not sent (${r.skipped.length}): ${r.skipped.map((s) => `${s.application_name} – ${s.reason}`).join('; ')}` : '.'))
      setSubject(''); setMessage(''); setImportance('low'); onSent()
    } catch (e) { toast('error', validationMessage(e)) } finally { setBusy(false) }
  }

  return (
    <Modal open={open} onClose={() => !busy && onClose()} title="Send email to POCs" size="lg"
      footer={<>
        <button type="button" className="btn-secondary" disabled={busy} onClick={onClose}>Cancel</button>
        <button type="button" className="btn-primary" disabled={!ok || busy} onClick={send}>{busy ? 'Sending…' : `Send ${bookings.length} email${bookings.length === 1 ? '' : 's'}`}</button>
      </>}>
      <div className="space-y-3 text-sm">
        <div>
          <div className="mb-1 font-semibold text-slate-700">To (the POC of each selected booking)</div>
          <div className="max-h-28 overflow-y-auto rounded-md border border-slate-200 bg-slate-100 p-2 text-xs text-slate-700" data-testid="send-email-to">
            {bookings.map((b) => <div key={b.id}>{b.application_name} v{b.application_version} – {b.poc_name} &lt;{b.poc_email}&gt;</div>)}
          </div>
          <p className="mt-1 text-xs text-slate-500">{bookings.length} booking{bookings.length === 1 ? '' : 's'} → {bookings.length} email{bookings.length === 1 ? '' : 's'} (one per booking, each to its own POC).</p>
        </div>
        <div>
          <div className="mb-1 font-semibold text-slate-700">Cc (always: admin notification recipients in Settings)</div>
          <div className="rounded-md border border-slate-200 bg-slate-100 p-2 text-xs text-slate-700" data-testid="send-email-cc">{cc.length ? cc.join(', ') : 'None set in Settings'}</div>
        </div>
        <fieldset>
          <legend className="mb-1 font-semibold text-slate-700">Importance</legend>
          <div className="flex gap-4">
            {LEVELS.map(([k, l]) => <label key={k} className="flex items-center gap-1.5"><input type="radio" name="importance" checked={importance === k} onChange={() => setImportance(k)} />{l}</label>)}
          </div>
        </fieldset>
        <div>
          <label htmlFor="se-subject" className="mb-1 block font-semibold text-slate-700">Subject *</label>
          <input id="se-subject" className="input w-full" maxLength={200} value={subject} onChange={(e) => setSubject(e.target.value)} />
        </div>
        <div>
          <label htmlFor="se-message" className="mb-1 block font-semibold text-slate-700">Message *</label>
          <textarea id="se-message" className="input h-36 w-full" maxLength={5000} value={message} onChange={(e) => setMessage(e.target.value)} />
          <p className="mt-1 text-xs text-slate-500">Placeholders such as {'{{POC Name}}'}, {'{{Application Name}}'}, {'{{Booking ID}}'} and {'{{Start Date}}'} are filled in for each booking. The email uses the standard Hackeduler layout.</p>
        </div>
      </div>
    </Modal>
  )
}
