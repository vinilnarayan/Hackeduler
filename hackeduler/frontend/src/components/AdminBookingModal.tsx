import { useEffect, useState } from 'react'
import { AlertTriangle, Check, Pencil, RotateCcw, Trash2, X } from 'lucide-react'
import { get, patch, post, validationMessage } from '../api/client'
import type { ActivityType, AdminBooking, AuditEntry, AvailabilityResult, ForcePayload, Product, RangeResult, ResourceAdmin } from '../api/types'
import { fmt, fmtDateTime } from '../lib/dates'
import { CONFLICT_TYPE_LABELS, STATUS_LABELS } from '../lib/status'
import { useToast } from '../lib/toast'
import { useAsync } from '../lib/useAsync'
import { ConfirmDialog } from './ConfirmDialog'
import { useForceFlow } from './useForceFlow'
import { ErrorState, Field, KV, Modal, Pill, ReportHistory, ScanPill, Spinner, StatusBadge } from './ui'
import { ReportEditor } from './ReportEditor'
import { SortTh, useSort } from './SortTh'

export function AuditChanges({ a }: { a: AuditEntry }) {
  const prev = a.previous_value ?? {}
  const next = a.new_value ?? {}
  const keys = Array.from(new Set([...Object.keys(prev || {}), ...Object.keys(next || {})])).filter((k) => JSON.stringify(prev?.[k]) !== JSON.stringify(next?.[k]))
  if (!keys.length) return null
  return (
    <table className="mt-1 w-full text-xs">
      <tbody>
        {keys.slice(0, 30).map((k) => (
          <tr key={k} className="align-top"><td className="pr-2 font-medium text-slate-600">{k}</td>
            <td className="pr-2 break-all text-red-700 line-through decoration-red-300">{fmtVal(prev?.[k])}</td>
            <td className="break-all text-emerald-700">{fmtVal(next?.[k])}</td></tr>
        ))}
      </tbody>
    </table>
  )
}
const fmtVal = (v: any) => (v === undefined || v === null ? '—' : typeof v === 'object' ? JSON.stringify(v) : String(v))

function InitiationStatus({ b, onSent }: { b: AdminBooking; onSent: () => void }) {
  const toast = useToast()
  const [busy, setBusy] = useState(false)
  const i = b.initiation_email
  if (!i) return <>—</>
  const text = i.state === 'sent' ? `Sent ${fmtDateTime(i.sent_at)}`
    : i.state === 'scheduled' ? `Will be sent on ${fmt(i.scheduled_for)} (${i.days_before} day${i.days_before === 1 ? '' : 's'} before the start date)`
    : i.state === 'disabled' ? 'Automatic sending is turned off for this booking' : (i.note || 'Not applicable')
  return (
    <span className="flex flex-wrap items-center gap-2">
      <span>{text}</span>
      {i.can_send && <button type="button" className="btn-secondary" disabled={busy}
        onClick={async () => { setBusy(true); try { await post(`/api/admin/bookings/${b.id}/send-initiation-email`, {}); toast('success', 'Initiation email queued'); onSent() } catch (e) { toast('error', validationMessage(e)) } finally { setBusy(false) } }}>
        {busy ? 'Sending…' : i.state === 'sent' ? 'Resend initiation email' : 'Send initiation email now'}</button>}
    </span>
  )
}

export function AdminBookingModal({ bookingId, onClose, onChanged }: { bookingId: string; onClose: () => void; onChanged?: () => void }) {
  const toast = useToast()
  const { data, error, loading, reload } = useAsync<any>(() => get(`/api/admin/bookings/${bookingId}`), [bookingId])
  const [tab, setTab] = useState<'overview' | 'edit' | 'audit' | 'conflicts' | 'emails'>('overview')
  const [dlg, setDlg] = useState<null | 'approve' | 'reject' | 'cancel' | 'complete' | 'conclude' | 'delete' | 'restore'>(null)
  const [scan, setScan] = useState<'' | 'yes' | 'no'>('')       // the admin's answer in the Approve dialog; no default, it must be chosen
  useEffect(() => { if (dlg === 'approve') setScan('') }, [dlg])
  const force = useForceFlow()
  const changed = () => { reload(); onChanged?.() }

  if (error) return <Modal open onClose={onClose} title="Booking"><ErrorState message={error} onRetry={reload} /></Modal>
  if (loading || !data) return <Modal open onClose={onClose} title="Booking"><Spinner /></Modal>
  const b: AdminBooking = data.booking
  const deleted = !!b.deleted_at
  const active = !deleted && (b.status === 'pending_approval' || b.status === 'approved')

  const approve = () => force.run((f?: ForcePayload) => post(`/api/admin/bookings/${b.id}/approve`, { suitable_to_scan: scan === 'yes', ...(f ? { force: f } : {}) }), () => { toast('success', 'Booking approved; POC notified'); setDlg(null); changed() })

  const tabs = [['overview', 'Overview'], ['edit', 'Modify / Reassign'], ['audit', `Audit (${data.audit.length})`], ['conflicts', `Conflicts (${data.conflicts.length})`], ['emails', `Emails (${data.emails.length})`]] as const
  return (
    <Modal open onClose={onClose} size="xl" title={<span className="flex flex-wrap items-center gap-2">{b.application_name} <StatusBadge status={b.status} concluded={!!b.concluded_at} />{b.is_force_allocated && <Pill className="bg-red-100 text-red-800">Force allocated</Pill>}{b.needs_review && <Pill className="bg-amber-100 text-amber-800"><AlertTriangle className="h-3 w-3" />Needs review</Pill>}</span>}
      footer={<>
        {deleted && <button className="btn-primary" onClick={() => setDlg('restore')}><RotateCcw className="h-4 w-4" />Restore booking</button>}
        {!deleted && b.status === 'pending_approval' && <><button className="btn-success" onClick={() => setDlg('approve')}><Check className="h-4 w-4" />Approve</button><button className="btn-danger" onClick={() => setDlg('reject')}><X className="h-4 w-4" />Reject</button></>}
        {!deleted && b.status === 'approved' && <button className="btn-success" onClick={() => setDlg('complete')}><Check className="h-4 w-4" />Mark completed</button>}
        {!deleted && b.status === 'approved' && b.requires_resource && !b.concluded_at && <button className="btn-warning" onClick={() => setDlg('conclude')}>Concluded, not completed</button>}
        {active && <button className="btn-secondary" onClick={() => setDlg('cancel')}><Trash2 className="h-4 w-4" />Cancel booking</button>}
        {!deleted && <button className="btn-secondary" onClick={() => setTab('edit')}><Pencil className="h-4 w-4" />Modify</button>}
        {!deleted && <button className="btn-secondary text-red-700" onClick={() => setDlg('delete')}><Trash2 className="h-4 w-4" />Delete booking</button>}
      </>}>
      {deleted && <div role="status" className="mb-3 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-900"><b>Deleted</b> on {fmtDateTime(b.deleted_at!)} by {b.deleted_by_name ?? 'an administrator'}{b.deleted_reason ? <> — “{b.deleted_reason}”</> : null}. It is hidden from everyone else and its resource days are free. Restore it to bring it back.</div>}
      {b.pending_dismissed_at && <div role="status" className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-md border border-slate-300 bg-slate-50 px-3 py-2 text-sm text-slate-700"><span>Hidden from the pending-action lists (no action needed) by {b.pending_dismissed_by_name ?? 'an administrator'} on {fmtDateTime(b.pending_dismissed_at)}{b.pending_dismissed_reason ? <> — “{b.pending_dismissed_reason}”</> : null}.</span>
        <button className="btn-secondary" onClick={async () => { try { await post(`/api/admin/bookings/${b.id}/undismiss-pending`, {}); toast('success', 'It will show in the pending lists again'); changed() } catch (e) { toast('error', validationMessage(e)) } }}>Show in pending lists again</button></div>}
      <div className="mb-3 flex flex-wrap gap-1 border-b border-slate-200" role="tablist">
        {tabs.map(([k, l]) => <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)} className={`-mb-px border-b-2 px-3 py-1.5 text-sm ${tab === k ? 'border-accent font-medium text-blue-800' : 'border-transparent text-slate-600 hover:text-slate-900'}`}>{l}</button>)}
      </div>
      {tab === 'overview' && (
        <div className="space-y-4">
          {b.concluded_at && b.status === 'approved' && (
            <div className="rounded-md border border-orange-300 bg-orange-50 p-3 text-sm text-orange-900" data-testid="concluded-note">
              <b>Concluded by the engineer, not completed</b> ({fmtDateTime(b.concluded_at)}). <span className="block">{b.concluded_note}</span>
              <span className="block text-xs">Use “Mark completed” once the work is fully done.</span>
            </div>)}
          {b.utilization && b.utilization.length > 0 && (
            <section aria-label="Days planned and utilised" className="rounded-md border border-slate-200 p-3 text-sm">
              <h3 className="mb-1 font-semibold">Days planned and utilised</h3>
              <table className="w-full text-sm"><thead><tr className="text-left text-xs text-slate-500"><th className="pr-3">Engineer</th><th className="pr-3">Planned</th><th className="pr-3">Work period used</th><th>Utilised</th></tr></thead>
                <tbody>{b.utilization.map((u) => (
                  <tr key={u.resource_id} className="border-t border-slate-100">
                    <td className="py-1 pr-3">{u.engineer_name ?? u.resource ?? '—'}</td><td className="pr-3">{u.planned_days} days</td>
                    <td className="pr-3">{fmt(u.worked_from)} → {fmt(u.worked_until)} (completed {fmt(u.worked_until)})</td><td><b>{u.utilized_days} working day{u.utilized_days === 1 ? '' : 's'}</b></td>
                  </tr>))}</tbody></table>
              <p className="mt-1 text-xs text-slate-500">Worked out automatically when the booking was completed: working days from the start to the completion day, on each engineer's own calendar and leave.</p>
            </section>
          )}
          <KV items={[
            ['Booking ID', <span className="font-mono text-xs break-all">{b.id}</span>], ['Status', STATUS_LABELS[b.status]],
            ['Application', `${b.application_name} v${b.application_version}`], ['PCI DSS scope', b.pci_dss_scope ? 'Yes' : 'No'],
            ['Activity type', b.duration_days ? `${b.activity_name} (${b.duration_days} working days${b.duration_overridden ? ', overridden' : ''}${b.base_duration_snapshot ? `; snapshot base ${b.base_duration_snapshot}` : ''})` : b.activity_name],
            ['Resource', b.requires_resource ? `${b.resource_display_name} (${b.resource_code})` : 'Not required for this activity'],
            ['Assigned engineer', b.requires_resource ? <span className="font-medium">{b.engineer_name}</span> : '—'],
            ...(b.extra_resources?.length ? [['Additional resources', <span className="font-medium">{b.extra_resources.map((r) => `${r.display_name} (${r.engineer_name})`).join(', ')}</span>] as [string, React.ReactNode]] : []),
            ['Product', b.product_name ?? '—'], ['Implementation', b.implementation_name ?? '—'],
            ['Suitable to scan', <ScanPill value={b.suitable_to_scan} long />],
            ['Start date', fmt(b.start_date)], ['Expected end date', fmt(b.end_date)],
            ['POC', `${b.poc_name} <${b.poc_email}>`], ['Requester', `${b.requester_name} <${b.requester_email}>`],
            ['Source', b.source === 'admin' ? 'Admin-created' : 'Requester'], ['Submitted', fmtDateTime(b.submitted_at)],
            ['Approved at', fmtDateTime(b.approved_at)], ['Pending expiry', b.status === 'pending_approval' ? fmtDateTime(b.expires_at) : '—'],
            ['Initiation email', <InitiationStatus b={b} onSent={changed} />],
            ...(b.rejection_reason ? [['Rejection reason', b.rejection_reason] as [string, string]] : []),
            ...(b.cancellation_reason ? [['Cancellation reason', b.cancellation_reason] as [string, string]] : []),
            ...(b.additional_comments ? [['Comments', b.additional_comments] as [string, string]] : []),
          ]} />
          {(b.status === 'approved' || b.status === 'completed')
            ? <ReportEditor key={`${b.id}-${b.report_shared}-${b.report_type}-${b.report_comments}-${b.report_url}`} booking={b} url={`/api/admin/bookings/${b.id}/report`} onSaved={changed} />
            : null}
          {(b.reports?.length ?? 0) > 0 && <div><div className="label">Report history</div><ReportHistory reports={b.reports!} showSource /></div>}
          {b.pending_change_request && <div className="rounded border border-amber-300 bg-amber-50 p-2 text-sm">Pending requester {b.pending_change_request.request_type} request: “{b.pending_change_request.reason}”{b.pending_change_request.proposed_start_date ? ` → start ${fmt(b.pending_change_request.proposed_start_date)}` : ''}. Review it under Change Requests.</div>}
          <div>
            <div className="label">Status history</div>
            <ul className="space-y-1 text-sm">{data.status_history.map((h: any, i: number) => <li key={i} className="flex flex-wrap gap-2"><span className="text-xs text-slate-500">{fmtDateTime(h.changed_at)}</span><span>{h.from_status ? `${STATUS_LABELS[h.from_status as keyof typeof STATUS_LABELS]} → ` : ''}<b>{STATUS_LABELS[h.to_status as keyof typeof STATUS_LABELS]}</b></span><span className="text-xs text-slate-500">by {h.changed_by}</span>{h.reason && <span className="text-xs text-slate-600">– {h.reason}</span>}</li>)}</ul>
          </div>
          <div>
            <div className="label">Reserved working days</div>
            <div className="flex flex-wrap gap-1">{data.locks.filter((l: any) => l.lock_status !== 'released').map((l: any) => <Pill key={l.work_date + l.resource_id} className={l.is_forced ? 'bg-red-100 text-red-800' : l.lock_status === 'confirmed' ? 'bg-emerald-100 text-emerald-800' : 'bg-blue-100 text-blue-800'}>{fmt(l.work_date, 'dd MMM')}{l.is_forced ? ' (forced)' : ''}</Pill>)}</div>
          </div>
        </div>
      )}
      {tab === 'edit' && (b.status === 'approved' || b.status === 'completed') && (
        <div className="mb-4"><ReportEditor key={`edit-${b.id}-${b.report_shared}-${b.report_type}-${b.report_comments}-${b.report_url}`} booking={b} url={`/api/admin/bookings/${b.id}/report`} onSaved={changed} /></div>
      )}
      {tab === 'edit' && <EditBooking b={b} run={force.run} onCancel={() => setTab('overview')}
        onSaved={(n) => { toast('success', n === true ? 'Booking updated. Email sent to the POC and requester.' : n === false ? 'Booking updated. No email was sent.' : 'Booking updated'); setTab('overview'); changed() }} />}
      {tab === 'audit' && (
        <ol className="space-y-3">{data.audit.slice().reverse().map((a: AuditEntry) => (
          <li key={a.id} className="rounded border border-slate-200 p-2 text-sm">
            <div className="flex flex-wrap items-center gap-2"><Pill className={a.action.includes('force') ? 'bg-red-100 text-red-800' : 'bg-slate-100 text-slate-700'}>{a.action}</Pill><span className="text-xs text-slate-500">{fmtDateTime(a.created_at)} · {a.actor_email} ({a.actor_role}){a.acted_by_email ? ` · via admin ${a.acted_by_email}` : ''}</span></div>
            {a.reason && <div className="mt-1 text-xs"><b>Reason:</b> {a.reason}</div>}
            <AuditChanges a={a} />
          </li>
        ))}</ol>
      )}
      {tab === 'conflicts' && (data.conflicts.length === 0 ? <p className="text-sm text-slate-500">No conflicts recorded for this booking.</p> : (
        <ul className="space-y-2">{data.conflicts.map((c: any) => (
          <li key={c.id} className="rounded border border-slate-200 p-2 text-sm"><div className="flex flex-wrap gap-2"><Pill className={c.status === 'open' ? 'bg-red-100 text-red-800' : 'bg-emerald-100 text-emerald-800'}>{c.status}</Pill><Pill>{CONFLICT_TYPE_LABELS[c.conflict_type]}</Pill><span className="text-xs text-slate-500">{fmtDateTime(c.created_at)}</span></div><div className="mt-1">{c.description}</div>{c.resolution_note && <div className="text-xs text-emerald-800">Resolution: {c.resolution_note}</div>}</li>
        ))}</ul>
      ))}
      {tab === 'emails' && (
        <EmailsTable emails={data.emails} />
      )}

      <ConfirmDialog open={dlg === 'approve'} title="Approve booking" tone="success" confirmLabel="Approve" canConfirm={scan !== ''} onClose={() => setDlg(null)}
        message={<>Availability will be revalidated on the server. If the reservation is no longer valid you will be shown the conflict. Approve <b>{b.application_name}</b>{b.requires_resource ? <> on {b.resource_display_name} ({fmt(b.start_date)} – {fmt(b.end_date)})</> : ' (no security resource needed)'}?
          <fieldset className="mt-4" aria-required="true">
            <legend className="label">Suitable to scan? *</legend>
            <div className="grid grid-cols-2 gap-2" role="radiogroup" aria-label="Suitable to scan">
              {([['yes', 'Yes', 'Can be scanned'], ['no', 'No', 'Not suitable for scanning']] as const).map(([v, t, hint]) => (
                <label key={v} className={`flex cursor-pointer items-center gap-2 rounded-lg border px-3 py-2 ${scan === v ? 'border-accent bg-accent-50' : 'border-slate-300 hover:bg-slate-50'}`}>
                  <input type="radio" name="scan-decision" className="accent-[var(--ac-solid)]" checked={scan === v} onChange={() => setScan(v)} />
                  <span><span className="block text-sm font-semibold">{t}</span><span className="block text-xs text-slate-500">{hint}</span></span>
                </label>
              ))}
            </div>
            <p className="mt-1.5 text-xs text-slate-500">Required. Shown on the booking and used to filter the Bookings list.</p>
          </fieldset>
        </>}
        onConfirm={async () => { setDlg(null); await approve() }} />
      <ConfirmDialog open={dlg === 'reject'} title="Reject booking" tone="danger" confirmLabel="Reject" requireReason reasonLabel="Rejection reason (sent to the POC)" onClose={() => setDlg(null)}
        message="The temporary reservation will be released and the POC notified with the reason."
        onConfirm={async (reason) => { try { await post(`/api/admin/bookings/${b.id}/reject`, { reason }); toast('success', 'Booking rejected; POC notified'); setDlg(null); changed() } catch (e) { toast('error', validationMessage(e)) } }} />
      <ConfirmDialog open={dlg === 'cancel'} title="Cancel booking" tone="danger" confirmLabel="Cancel booking" requireReason reasonLabel="Cancellation reason" onClose={() => setDlg(null)}
        message={b.status === 'approved' ? 'This is an approved booking. The POC will be notified and the resource released.' : 'The pending reservation will be released.'}
        onConfirm={async (reason) => { try { await post(`/api/admin/bookings/${b.id}/cancel`, { reason }); toast('success', 'Booking cancelled'); setDlg(null); changed() } catch (e) { toast('error', validationMessage(e)) } }} />
      <ConfirmDialog open={dlg === 'delete'} title="Delete booking?" tone="danger" confirmLabel="Delete booking" requireReason reasonLabel="Reason" typeToConfirm="DELETE" onClose={() => setDlg(null)}
        message={<>This removes <b>{b.application_name}</b> from every screen, report and calendar and frees its resource days. <b>Nobody is emailed</b> (use “Cancel booking” if the requester should be told). It stays in the audit log and an admin can restore it.</>}
        onConfirm={async (reason) => { try { await post(`/api/admin/bookings/${b.id}/delete`, { reason }); toast('success', 'Booking deleted'); setDlg(null); changed() } catch (e) { toast('error', validationMessage(e)) } }} />
      <ConfirmDialog open={dlg === 'restore'} title="Restore booking?" tone="primary" confirmLabel="Restore booking" onClose={() => setDlg(null)}
        message="The booking comes back with the status it had and its resource days are reserved again. This fails if someone else has since booked those days."
        onConfirm={async () => { try { await post(`/api/admin/bookings/${b.id}/restore`, {}); toast('success', 'Booking restored'); setDlg(null); changed() } catch (e) { toast('error', validationMessage(e)) } }} />
      <ConfirmDialog open={dlg === 'complete'} title="Mark completed" tone="success" confirmLabel="Mark completed" requireReason={false} reasonLabel="Note (optional)" onClose={() => setDlg(null)}
        message={b.requires_resource ? 'Mark this booking completed on behalf of the engineer (for example when they forgot to). The days utilised are worked out automatically from the start date to today.' : 'Confirm that this activity has been carried out.'}
        onConfirm={async (note) => { try { await post(`/api/admin/bookings/${b.id}/complete`, { note: note || null }); toast('success', 'Booking marked completed'); setDlg(null); changed() } catch (e) { toast('error', validationMessage(e)) } }} />
      <ConfirmDialog open={dlg === 'conclude'} title="Concluded but not completed" tone="warning" confirmLabel="Save as concluded" requireReason reasonLabel="What is still pending, and why is it not completed?" onClose={() => setDlg(null)}
        message="The booking stays open and shows “Concluded – not completed” until it is marked completed. The engineer, the requester and administrators see your comment."
        onConfirm={async (note) => { try { await post(`/api/admin/bookings/${b.id}/conclude`, { note }); toast('success', 'Marked as concluded, not completed'); setDlg(null); changed() } catch (e) { toast('error', validationMessage(e)) } }} />
      {force.dialog}
    </Modal>
  )
}

function EditBooking({ b, run, onSaved, onCancel }: { b: AdminBooking; run: ReturnType<typeof useForceFlow>['run']; onSaved: (notified: boolean | null) => void; onCancel: () => void }) {
  const resources = useAsync<ResourceAdmin[]>(() => get('/api/admin/resources'))
  const acts = useAsync<ActivityType[]>(() => get('/api/admin/activity-types?include_deleted=true'))
  const products = useAsync<Product[]>(() => get('/api/admin/products'))
  const [f, setF] = useState({
    resource_id: b.resource_id ?? '', start_date: b.start_date ?? '', activity_type_id: b.activity_type_id, additional_days: b.additional_days,
    duration_mode: 'keep' as 'keep' | 'recalculate' | 'duration' | 'end_date', duration_days: b.duration_days ?? 1, end_date: b.end_date ?? '',
    product_id: b.product_id ?? '', implementation_id: b.implementation_id ?? '',
    application_name: b.application_name, application_version: b.application_version, pci: b.pci_dss_scope, scan: (b.suitable_to_scan == null ? '' : b.suitable_to_scan ? 'yes' : 'no') as '' | 'yes' | 'no', poc_name: b.poc_name,
    poc_email: b.poc_email, additional_comments: b.additional_comments ?? '', reason: '',
  })
  const [busy, setBusy] = useState(false)
  const [ask, setAsk] = useState(false)      // the "notify the POC and requester?" question
  const noSchedule = !['pending_approval', 'approved', 'completed'].includes(b.status)   // rejected / cancelled / expired: no reservation
  // Additional resources ("Also block other resources"): pre-filled from the booking, edited as one full list.
  const initialExtras = b.extra_resources ?? []
  const initialSlice: Record<string, { start_date: string; working_days: string }> = {}
  for (const x of initialExtras) {
    const own = !!x.start_date && !(x.start_date === b.start_date && x.end_date === b.end_date)
    initialSlice[x.id] = own ? { start_date: x.start_date ?? '', working_days: String(x.working_days ?? '') } : { start_date: '', working_days: '' }
  }
  const [extras, setExtras] = useState<string[]>(initialExtras.map((x) => x.id))
  const [slice, setSlice] = useState(initialSlice)
  const [free, setFree] = useState<Record<string, AvailabilityResult>>({})
  const extrasPayload = () => extras.map((id) => ({
    resource_id: id, ...(slice[id]?.start_date ? { start_date: slice[id].start_date } : {}),
    ...(Number(slice[id]?.working_days) > 0 ? { working_days: Number(slice[id].working_days) } : {}) }))
  const extrasChanged = JSON.stringify(extrasPayload()) !== JSON.stringify(initialExtras.map((x) => ({
    resource_id: x.id, ...(initialSlice[x.id].start_date ? { start_date: initialSlice[x.id].start_date } : {}),
    ...(Number(initialSlice[x.id].working_days) > 0 ? { working_days: Number(initialSlice[x.id].working_days) } : {}) })))
  const [range, setRange] = useState<RangeResult | null>(null)
  const rid = f.resource_id || b.resource_id || ''
  // Preview of the typed end date: working days actually reserved (this booking's own days are not counted as conflicts).
  useEffect(() => {
    setRange(null)
    if (f.duration_mode !== 'end_date' || !f.start_date || !f.end_date || f.end_date < f.start_date || extras.length) return
    const t = setTimeout(() => post<RangeResult>('/api/admin/availability/range', { resource_id: rid || null, start_date: f.start_date, end_date: f.end_date, exclude_booking_id: b.id }).then(setRange).catch(() => setRange(null)), 250)
    return () => clearTimeout(t)
  }, [rid, f.start_date, f.end_date, f.duration_mode])
  // Free / busy status of the other resources for these dates (this booking's own days are not conflicts).
  useEffect(() => {
    setFree({})
    setExtras((x) => x.filter((id) => id !== rid))
    if (!rid || !f.activity_type_id || !f.start_date) return
    let live = true
    const t = setTimeout(() => {
      (resources.data ?? []).filter((r) => r.is_active && r.id !== rid).forEach((r) =>
        post<AvailabilityResult>('/api/admin/availability/check', { resource_id: r.id, activity_type_id: f.activity_type_id, start_date: f.start_date, additional_days: f.additional_days, exclude_booking_id: b.id })
          .then((res) => { if (live) setFree((cur) => ({ ...cur, [r.id]: res })) }).catch(() => undefined))
    }, 300)
    return () => { live = false; clearTimeout(t) }
  }, [rid, f.activity_type_id, f.start_date, f.additional_days, resources.data])
  useEffect(() => { if (f.activity_type_id !== b.activity_type_id && f.duration_mode === 'keep') setF((x) => ({ ...x, duration_mode: 'recalculate' })) }, [f.activity_type_id])
  const s = (k: keyof typeof f) => (e: React.ChangeEvent<any>) => setF({ ...f, [k]: e.target.type === 'number' ? parseInt(e.target.value || '0', 10) : e.target.value })

  function body(force?: ForcePayload) {
    const out: Record<string, any> = { reason: f.reason }
    if (f.resource_id && f.resource_id !== b.resource_id && act?.requires_resource !== false) out.resource_id = f.resource_id
    if (f.start_date && f.start_date !== b.start_date) out.start_date = f.start_date
    if ((f.product_id || null) !== b.product_id) out.product_id = f.product_id || null
    if ((f.implementation_id || null) !== b.implementation_id) out.implementation_id = f.implementation_id || null
    if (f.activity_type_id !== b.activity_type_id) out.activity_type_id = f.activity_type_id
    if (f.additional_days !== b.additional_days) out.additional_days = f.additional_days
    if (f.duration_mode === 'recalculate') out.recalculate = true
    if (f.duration_mode === 'duration') out.duration_days = f.duration_days
    if (f.duration_mode === 'end_date') out.end_date = f.end_date
    for (const [k, bk] of [['application_name', 'application_name'], ['application_version', 'application_version'], ['poc_name', 'poc_name'], ['poc_email', 'poc_email']] as const)
      if ((f as any)[k] !== (b as any)[bk]) out[k] = (f as any)[k]
    if (f.pci !== b.pci_dss_scope) out.pci_dss_scope = f.pci
    if (f.scan && f.scan !== (b.suitable_to_scan == null ? '' : b.suitable_to_scan ? 'yes' : 'no')) out.suitable_to_scan = f.scan === 'yes'
    if ((f.additional_comments || null) !== (b.additional_comments || null)) out.additional_comments = f.additional_comments || null
    const scheduleChange = ['resource_id', 'start_date', 'activity_type_id', 'additional_days', 'duration_days', 'end_date', 'recalculate'].some((k) => k in out)
    if (extrasChanged || (scheduleChange && extras.length)) out.additional_resources = extrasPayload()
    if (force) out.force = force
    return out
  }
  // Anything except the internal "suitable to scan" decision is emailed to the POC / requester, so only then is the admin asked.
  const notifiable = () => Object.keys(body()).some((k) => !['reason', 'suitable_to_scan', 'force'].includes(k))
  async function save(notify: boolean | null) {
    setAsk(false); setBusy(true)
    await run((force) => patch(`/api/admin/bookings/${b.id}`, { ...body(force), ...(notify === null ? {} : { notify }) }), () => onSaved(notify))
    setBusy(false)
  }
  const resName = (id: string) => { const r = resources.data?.find((x) => x.id === id); return r ? `${r.display_name} – ${r.engineer_name}` : '' }
  const summary = (): string[] => {
    const o = body(); const out: string[] = []
    if ('resource_id' in o) out.push(`Resource: ${b.resource_display_name ?? 'none'} → ${resName(o.resource_id) || 'new resource'}`)
    if ('start_date' in o) out.push(`Start date: ${fmt(b.start_date)} → ${fmt(o.start_date)}`)
    if ('end_date' in o) out.push(`End date: ${fmt(b.end_date)} → ${fmt(o.end_date)}`)
    else if ('duration_days' in o || 'recalculate' in o || 'activity_type_id' in o || 'additional_days' in o) out.push('Duration / activity changed')
    for (const [k, l] of [['application_name', 'Application'], ['application_version', 'Version'], ['poc_name', 'POC name'], ['poc_email', 'POC email'], ['additional_comments', 'Comments']] as const)
      if (k in o) out.push(`${l}: ${(b as any)[k] || '—'} → ${o[k] || '—'}`)
    if ('pci_dss_scope' in o) out.push(`PCI DSS scope: ${b.pci_dss_scope ? 'Yes' : 'No'} → ${o.pci_dss_scope ? 'Yes' : 'No'}`)
    if ('additional_resources' in o) out.push('Additional resources changed')
    if ('product_id' in o || 'implementation_id' in o) out.push('Product / implementation changed')
    return out
  }
  const act = acts.data?.find((a) => a.id === f.activity_type_id)
  const needsRes = act?.requires_resource ?? b.requires_resource
  const prod = products.data?.find((p) => p.id === f.product_id)
  return (
    <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); if (notifiable()) setAsk(true); else save(null) }}>
      <p className="text-xs text-slate-500">All changes are revalidated on the server, audited with previous values, and notify the POC if the booking is approved. The old reservation is only released when the new allocation commits.</p>
      {noSchedule && <p className="rounded-md border border-amber-300 bg-amber-50 p-3 text-sm" role="note">This booking is {STATUS_LABELS[b.status].toLowerCase()}, so it holds no reservation: its details and product can be edited, but not its dates, activity or resources.</p>}
      <fieldset disabled={noSchedule} className="m-0 min-w-0 space-y-4 border-0 p-0">
      <div className="grid gap-3 md:grid-cols-3">
        <Field label="Activity type" htmlFor="e-act"><select id="e-act" className="input" value={f.activity_type_id} onChange={s('activity_type_id')}>{acts.data?.filter((a) => !a.deleted_at || a.id === b.activity_type_id).map((a) => <option key={a.id} value={a.id} disabled={(!a.is_active || !!a.deleted_at) && a.id !== b.activity_type_id}>{a.name}{a.base_duration_days ? ` (${a.base_duration_days}d)` : ''}{a.requires_resource ? '' : ' – no resource'}{a.deleted_at ? ' – removed' : a.is_active ? '' : ' – inactive'}</option>)}</select></Field>
        {needsRes ? (
          <Field label="Resource (reassign)" htmlFor="e-res" hint={!b.resource_id ? 'Leave on auto to pick the best available engineer.' : undefined}><select id="e-res" className="input" value={f.resource_id} onChange={s('resource_id')}>
            {!b.resource_id && <option value="">Auto-assign best available</option>}
            {resources.data?.map((r) => <option key={r.id} value={r.id}>{r.display_name} – {r.engineer_name}{r.is_active ? '' : ' (inactive)'}</option>)}</select></Field>
        ) : <Field label="Resource" htmlFor="e-res"><input id="e-res" className="input" disabled value="Not required" /></Field>}
        <Field label={needsRes ? 'Start date' : 'Date (optional)'} htmlFor="e-start"><input id="e-start" type="date" className="input" value={f.start_date} onChange={s('start_date')} /></Field>
        <Field label="Duration" htmlFor="e-dm">
          <select id="e-dm" className="input" value={f.duration_mode} onChange={(e) => setF({ ...f, duration_mode: e.target.value as typeof f.duration_mode, end_date: e.target.value === 'end_date' ? f.end_date : (b.end_date ?? '') })}>
            <option value="keep">Keep current ({b.duration_days ? `${b.duration_days} working days` : 'none'})</option>
            <option value="recalculate">Recalculate from activity{act?.base_duration_days ? ` (${act.base_duration_days + (f.additional_days || 0)}d)` : ''}</option>
            <option value="duration">Override working days</option>
            <option value="end_date">Set explicit end date</option>
          </select>
        </Field>
        {f.duration_mode === 'duration' && <Field label="Working days" htmlFor="e-dd"><input id="e-dd" type="number" min={1} max={250} className="input" value={f.duration_days} onChange={s('duration_days')} /></Field>}
        <Field label="End date" htmlFor="e-ed" hint="Change it to extend or shorten the booking; weekends, holidays and leave are skipped.">
          <input id="e-ed" type="date" className="input" min={f.start_date || undefined} value={f.end_date}
            onChange={(e) => setF({ ...f, end_date: e.target.value, duration_mode: e.target.value && e.target.value !== (b.end_date ?? '') ? 'end_date' : f.duration_mode })} />
        </Field>
        {act?.allow_additional_days && <Field label="Additional days" htmlFor="e-ad"><input id="e-ad" type="number" min={0} max={act.max_additional_days} className="input" value={f.additional_days} onChange={s('additional_days')} /></Field>}
      </div>
      {f.duration_mode === 'end_date' && f.end_date && f.start_date && f.end_date < f.start_date && <div className="rounded-md border border-amber-300 bg-amber-50 p-3 text-sm" role="alert">End date must be on or after the start date.</div>}
      {range && (
        <div className={`rounded-md border p-3 text-sm ${range.available && range.working_days > 0 ? 'border-emerald-300 bg-emerald-50' : 'border-amber-300 bg-amber-50'}`} aria-live="polite" data-testid="edit-range">
          <div className="font-semibold">Actual calculation: {fmt(range.start_date)} – {fmt(range.end_date)} ({range.working_days} working {range.working_days === 1 ? 'day' : 'days'} of {range.calendar_days} calendar {range.calendar_days === 1 ? 'day' : 'days'})</div>
          <div className="mt-1 text-xs">Excluded: {range.skipped.weekend} weekend {range.skipped.weekend === 1 ? 'day' : 'days'}, {range.skipped.holiday} {range.skipped.holiday === 1 ? 'holiday' : 'holidays'}{range.leave_considered ? `, ${range.skipped.leave} leave ${range.skipped.leave === 1 ? 'day' : 'days'}` : ''}</div>
          {range.skipped_dates.filter((d) => d.reason !== 'weekend').map((d) => <div key={d.date} className="text-xs text-slate-700">• {fmt(d.date)} – {d.reason === 'holiday' ? `Holiday${d.label ? ` (${d.label})` : ''}` : 'Leave'}</div>)}
          {range.working_days === 0 && <div className="text-xs font-medium text-amber-800">No working days fall in this range.</div>}
          {range.issues.map((i, n) => <div key={n} className="text-xs text-slate-700">• {i.message}</div>)}
        </div>
      )}
      {needsRes && rid && f.activity_type_id && f.start_date && (
        <fieldset className="rounded-md border border-slate-200 p-3">
          <legend className="px-1 text-sm font-medium">Also block other resources for this booking (optional)</legend>
          <p className="mb-2 text-xs text-slate-500">Tick to add a resource to this booking, untick to release one. Resources already on the booking are pre-ticked. All selected resources stay in one confirmed booking, and only resources that are free for the whole period can be added.</p>
          <div className="grid gap-1 sm:grid-cols-2 lg:grid-cols-3">
            {(resources.data ?? []).filter((r) => (r.is_active || initialExtras.some((x) => x.id === r.id)) && r.id !== rid).map((r) => {
              const st = free[r.id]
              const onBooking = initialExtras.some((x) => x.id === r.id)
              const busy = !onBooking && !!st && !st.available
              return (
                <label key={r.id} className={`flex items-start gap-2 rounded border border-slate-200 p-2 text-sm ${busy ? 'opacity-60' : ''}`} title={busy ? st.message : undefined}>
                  <input type="checkbox" className="mt-0.5" checked={extras.includes(r.id)}
                    onChange={(e) => setExtras(e.target.checked ? [...extras, r.id] : extras.filter((x) => x !== r.id))} />
                  <span className="flex-1">{r.display_name} – {r.engineer_name}</span>
                  <span className={`text-xs font-medium ${onBooking ? 'text-accent-700' : !st ? 'text-slate-400' : busy ? 'text-amber-700' : 'text-emerald-700'}`}>{onBooking ? 'On this booking' : !st ? '…' : busy ? 'Busy in these dates' : 'Free'}</span>
                </label>
              )
            })}
          </div>
          {extras.length > 0 && (
            <div className="mt-3 space-y-2">
              <p className="text-xs text-slate-600">By default every resource is blocked for the same dates. To split the activity, give a resource its own <b>start date</b> and number of <b>working days</b>.</p>
              {extras.map((id) => {
                const r = (resources.data ?? []).find((x) => x.id === id)
                const v = slice[id] ?? { start_date: '', working_days: '' }
                return (
                  <div key={id} className="grid items-end gap-2 rounded border border-slate-200 p-2 sm:grid-cols-3">
                    <div className="text-sm font-medium">{r?.display_name} – {r?.engineer_name}</div>
                    <Field label="Start date (optional)" htmlFor={`ex-sd-${id}`}><input id={`ex-sd-${id}`} type="date" className="input" min={f.start_date || undefined} value={v.start_date} onChange={(e) => setSlice({ ...slice, [id]: { ...v, start_date: e.target.value } })} /></Field>
                    <Field label="Working days (optional)" htmlFor={`ex-wd-${id}`}><input id={`ex-wd-${id}`} type="number" min={1} max={250} className="input" placeholder="same as main" value={v.working_days} onChange={(e) => setSlice({ ...slice, [id]: { ...v, working_days: e.target.value } })} /></Field>
                  </div>
                )
              })}
              <p className="text-xs text-slate-600">{extras.length + 1} resources will be blocked in one confirmed booking. Force Allocate is not available for multi-resource bookings. The POC, the engineers on the booking and any engineer taken off it are emailed.</p>
            </div>
          )}
        </fieldset>
      )}
      </fieldset>
      <div className="grid gap-3 md:grid-cols-3">
        <Field label="Application name" htmlFor="e-an"><input id="e-an" className="input" value={f.application_name} onChange={s('application_name')} /></Field>
        <Field label="Version" htmlFor="e-av"><input id="e-av" className="input" value={f.application_version} onChange={s('application_version')} /></Field>
        <Field label="Suitable to scan" htmlFor="e-scan" hint="Internal; the POC is not emailed about this."><select id="e-scan" className="input" value={f.scan} onChange={(e) => setF({ ...f, scan: e.target.value as '' | 'yes' | 'no' })}>{f.scan === '' && <option value="">Not decided</option>}<option value="yes">Yes</option><option value="no">No</option></select></Field>
        <Field label="PCI DSS scope" htmlFor="e-pci"><select id="e-pci" className="input" value={f.pci ? 'yes' : 'no'} onChange={(e) => setF({ ...f, pci: e.target.value === 'yes' })}><option value="yes">Yes</option><option value="no">No</option></select></Field>
        <Field label="POC name" htmlFor="e-pn"><input id="e-pn" className="input" value={f.poc_name} onChange={s('poc_name')} /></Field>
        <Field label="POC email(s)" htmlFor="e-pe" hint="Separate several addresses with commas."><input id="e-pe" type="text" inputMode="email" className="input" value={f.poc_email} onChange={s('poc_email')} /></Field>
        <Field label="Comments" htmlFor="e-c"><input id="e-c" className="input" value={f.additional_comments} onChange={s('additional_comments')} /></Field>
        <Field label="Product" htmlFor="e-prod"><select id="e-prod" className="input" value={f.product_id} onChange={(e) => setF({ ...f, product_id: e.target.value, implementation_id: '' })}><option value="">— None —</option>{products.data?.map((p) => <option key={p.id} value={p.id}>{p.name}{p.is_active ? '' : ' (inactive)'}</option>)}</select></Field>
        <Field label="Implementation" htmlFor="e-impl"><select id="e-impl" className="input" value={f.implementation_id} onChange={s('implementation_id')} disabled={!prod}><option value="">— None —</option>{prod?.implementations.map((i) => <option key={i.id} value={i.id}>{i.name}</option>)}</select></Field>
      </div>
      <Field label="Reason for change *" htmlFor="e-r"><textarea id="e-r" className="input min-h-16" maxLength={2000} value={f.reason} onChange={s('reason')} /></Field>
      <div className="flex justify-end gap-2"><button type="button" className="btn-secondary" disabled={busy} onClick={onCancel}>Cancel</button><button className="btn-primary" disabled={busy || !f.reason.trim()}>{busy ? 'Saving…' : 'Save changes'}</button></div>
      <Modal open={ask} onClose={() => setAsk(false)} title="Notify about this change?" size="md"
        footer={<>
          <button type="button" className="btn-secondary" onClick={() => setAsk(false)}>Cancel update</button>
          <button type="button" className="btn-secondary" onClick={() => save(false)}>No, save without email</button>
          <button type="button" className="btn-success" onClick={() => save(true)}>Yes, save and send email</button>
        </>}>
        <div className="space-y-3 text-sm">
          <p>Do you want to email the requester and POC about this update?</p>
          <div className="space-y-1 rounded-md bg-slate-100 p-3 text-xs" data-testid="notify-who">
            <div><b>Requester:</b> {b.source === 'requester' && b.requester_name ? `${b.requester_name} (${b.requester_email})` : 'no separate requester (booked by an admin)'}</div>
            <div><b>POC:</b> {f.poc_name} ({f.poc_email})</div>
            <div><b>Cc:</b> the assigned engineer(s){'resource_id' in body() && b.engineer_name ? `, and the previous engineer (${b.engineer_name})` : ''}</div>
          </div>
          <ul className="space-y-0.5 border-l-4 border-amber-400 pl-2 text-xs text-slate-600" data-testid="notify-summary">{summary().map((l) => <li key={l}>{l}</li>)}</ul>
          <p className="text-xs text-slate-500">“Cancel update” saves nothing and takes you back to the form.</p>
        </div>
      </Modal>
    </form>
  )
}

function EmailsTable({ emails }: { emails: any[] }) {
  const tbl = useSort(emails, { template: (e) => e.template_key, recipient: (e) => e.recipient, status: (e) => e.status, created: (e) => e.created_at })
  return (
    <table className="min-w-full text-sm"><thead><tr><SortTh label="Template" k="template" sort={tbl.sort} onToggle={tbl.toggle} /><SortTh label="Recipient" k="recipient" sort={tbl.sort} onToggle={tbl.toggle} /><SortTh label="Status" k="status" sort={tbl.sort} onToggle={tbl.toggle} /><SortTh label="Created" k="created" sort={tbl.sort} onToggle={tbl.toggle} /></tr></thead>
      <tbody>{tbl.sorted.map((e: any) => <tr key={e.id}><td className="td">{e.template_key}</td><td className="td">{e.recipient}{e.cc && <div className="text-xs text-slate-500">Cc: {e.cc}</div>}</td><td className="td">{e.status}{e.last_error && <div className="text-xs text-red-700">{e.last_error}</div>}</td><td className="td text-xs">{fmtDateTime(e.created_at)}</td></tr>)}</tbody></table>
  )
}
