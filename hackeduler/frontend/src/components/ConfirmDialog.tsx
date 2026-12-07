import { useEffect, useState } from 'react'
import { Modal } from './ui'

/** Generic confirmation dialog, optionally requiring a reason (rejection, cancellation, etc.). */
export function ConfirmDialog({ open, title, message, confirmLabel = 'Confirm', tone = 'primary', requireReason, reasonLabel = 'Reason', canConfirm = true, typeToConfirm, onConfirm, onClose }: {
  open: boolean; title: string; message: React.ReactNode; confirmLabel?: string; tone?: 'primary' | 'danger' | 'success' | 'warning'
  requireReason?: boolean; reasonLabel?: string; canConfirm?: boolean; typeToConfirm?: string; onConfirm: (reason: string) => Promise<void> | void; onClose: () => void
}) {
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const [typed, setTyped] = useState('')
  useEffect(() => { if (open) { setReason(''); setTyped('') } }, [open])
  const disabled = busy || !canConfirm || (requireReason && !reason.trim()) || (typeToConfirm !== undefined && typed.trim() !== typeToConfirm)
  return (
    <Modal open={open} onClose={onClose} title={title} size="sm"
      footer={<>
        <button className="btn-secondary" onClick={onClose}>Back</button>
        <button className={`btn-${tone}`} disabled={!!disabled} onClick={async () => { setBusy(true); try { await onConfirm(reason.trim()) } finally { setBusy(false) } }}>
          {busy ? 'Working…' : confirmLabel}
        </button>
      </>}>
      <div className="space-y-3 text-sm">
        <div>{message}</div>
        {requireReason !== undefined && (
          <div>
            <label className="label" htmlFor="confirm-reason">{reasonLabel}{requireReason && ' *'}</label>
            <textarea id="confirm-reason" className="input min-h-24" value={reason} onChange={(e) => setReason(e.target.value)} maxLength={2000} />
          </div>
        )}
        {typeToConfirm !== undefined && (
          <div>
            <label className="label" htmlFor="confirm-typed">Type <code className="rounded bg-slate-100 px-1">{typeToConfirm}</code> to confirm</label>
            <input id="confirm-typed" className="input" autoComplete="off" value={typed} onChange={(e) => setTyped(e.target.value)} />
          </div>
        )}
      </div>
    </Modal>
  )
}
