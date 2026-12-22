import VersionCell from '../../components/VersionCell'
import { useMemo, useState } from 'react'
import { Search } from 'lucide-react'
import { get, post, qs, validationMessage } from '../../api/client'
import type { Booking, BookingStatus } from '../../api/types'
import { ConfirmDialog } from '../../components/ConfirmDialog'
import { Empty, ErrorState, Field, KV, Modal, PageHeader, Pill, Spinner, StatusBadge, ReportBadge, ReportHistory, ReportLink } from '../../components/ui'
import { fmt, fmtDateTime } from '../../lib/dates'
import { DaysCell } from '../../components/DaysCell'
import { STATUS_LABELS, STATUS_ROW } from '../../lib/status'
import { useAuth } from '../../lib/auth'
import { useToast } from '../../lib/toast'
import { useAsync } from '../../lib/useAsync'
import { SortTh, useSort } from '../../components/SortTh'

type TabKey = 'open' | 'completed' | 'closed'
const TABS: { key: TabKey; label: string }[] = [
  { key: 'open', label: 'Upcoming / In progress' }, { key: 'completed', label: 'Completed' }, { key: 'closed', label: 'Cancelled / Rejected / Expired' },
]
/** Which tab a booking belongs to: not completed (pending, approved, concluded) / completed / released without work. */
const tabOf = (b: Booking): TabKey => (b.status === 'completed' ? 'completed' : b.status === 'cancelled' || b.status === 'rejected' || b.status === 'expired' ? 'closed' : 'open')

/** The engineer's name once the booking is no longer pending; the anonymous "Resource NN" before that. */
const resourceLabel = (b: Booking) => (b.resource_names?.length ? b.resource_names.join(', ') : b.resource_display_name)
/** Finished bookings that hold no reservation: shown in grey. */
const isReleased = (b: Booking) => b.status === 'cancelled' || b.status === 'rejected' || b.status === 'expired'

/** Everything visible in a row, as one lowercase string, so the search box matches any column. */
const searchText = (b: Booking) => [
  b.application_name, b.id, b.application_version, b.is_mine ? 'You' : b.requester_name, b.is_poc ? 'POC' : 'Requester', b.product_name, b.implementation_name,
  b.activity_name, b.duration_days ? `${b.duration_days} working days` : '', b.pci_dss_scope ? 'PCI scope' : 'Not in scope',
  b.requires_resource ? resourceLabel(b) : 'Not required',
  b.start_date ? `${fmt(b.start_date)} – ${fmt(b.end_date)} ${b.start_date} ${b.end_date ?? ''}` : 'Date flexible',
  STATUS_LABELS[b.status], b.concluded_at ? 'Concluded not completed' : '', b.pending_change_request ? 'Change requested' : '',
  b.report_shared ? `Shared ${b.report_type === 'Met' ? 'Met Report' : 'Not Met Report'}` : 'Not shared', fmtDateTime(b.submitted_at),
].filter(Boolean).join(' ').toLowerCase()

export default function MyBookings() {
  const [tab, setTab] = useState<TabKey>('open')
  const [q, setQ] = useState('')
  const [sel, setSel] = useState<Booking | null>(null)
  const { user } = useAuth()
  const [scope, setScope] = useState<'mine' | 'product'>('mine')
  const manyProducts = (user?.products?.length ?? 0) > 1
  const productLabel = manyProducts ? 'All my products' : user?.product_name ?? ''
  const { data, error, loading, reload } = useAsync<Booking[]>(() => get('/api/bookings/mine' + qs({ scope })), [scope])
  // Search runs here on every column shown in the table, so it also finds status, PCI, dates, report etc.
  const shown = useMemo(() => {
    const terms = q.toLowerCase().split(/\s+/).filter(Boolean)
    return (data ?? []).filter((b) => tabOf(b) === tab && (!terms.length || (() => { const t = searchText(b); return terms.every((x) => t.includes(x)) })()))
  }, [data, q, tab])
  const tabCount = (k: TabKey) => (data ?? []).filter((b) => tabOf(b) === k).length
  const tbl = useSort(shown, { app: (b) => b.application_name, version: (b) => b.application_version, by: (b) => b.requester_name, role: (b) => (b.is_poc ? 'POC' : b.is_mine ? 'Requester' : ''), product: (b) => b.product_name, impl: (b) => b.implementation_name, activity: (b) => b.activity_name, pci: (b) => (b.pci_dss_scope ? 1 : 0), resource: (b) => b.resource_display_name, dates: (b) => b.start_date, status: (b) => b.status, report: (b) => (b.report_shared ? (b.report_type ?? 'Shared') : ''), submitted: (b) => b.submitted_at }, { key: 'dates', dir: 'asc' })
  return (
    <div>
      <PageHeader title="My Bookings" subtitle={user?.product_name ? `Bookings you made, bookings where you are the POC, or every booking of ${manyProducts ? 'your products' : user.product_name}. Only the requester or the POC can change a booking.` : 'Bookings you made, and bookings where you are the POC.'}
        actions={user?.product_name ? (
          <div className="flex rounded-md border border-slate-300 bg-surface p-0.5" role="tablist" aria-label="Scope">
            {([['mine', 'My bookings'], ['product', manyProducts ? `${productLabel} bookings` : `${user.product_name} bookings`]] as const).map(([k, l]) => <button key={k} role="tab" aria-selected={scope === k} onClick={() => setScope(k)} className={`rounded px-3 py-1 text-sm ${scope === k ? 'bg-accent text-accent-on' : 'text-slate-600 hover:bg-slate-100'}`}>{l}</button>)}
          </div>) : undefined} />
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <div className="flex flex-wrap rounded-md border border-slate-300 bg-surface p-0.5" role="tablist">
          {TABS.map((t) => <button key={t.key} role="tab" aria-selected={tab === t.key} onClick={() => setTab(t.key)} className={`rounded px-3 py-1 text-sm ${tab === t.key ? 'bg-accent text-accent-on' : 'text-slate-600 hover:bg-slate-100'}`}>{t.label}{data ? <span className="ml-1 text-xs opacity-80">({tabCount(t.key)})</span> : null}</button>)}
        </div>
        <label className="relative ml-auto"><span className="sr-only">Search bookings</span><Search className="absolute top-2 left-2 h-4 w-4 text-slate-400" /><input className="input w-64 pl-8" placeholder="Search all columns…" value={q} onChange={(e) => setQ(e.target.value)} /></label>
      </div>
      <div className="card overflow-x-auto">
        {error ? <ErrorState message={error} onRetry={reload} /> : loading && !data ? <Spinner /> : !data?.length ? <Empty title="No bookings found" hint="Create a new booking request from the calendar." /> : !shown.length ? <Empty title="No bookings match your search" /> : (
          <table className="min-w-full divide-y divide-slate-200">
            <thead className="bg-slate-50"><tr><SortTh label="Application" k="app" sort={tbl.sort} onToggle={tbl.toggle} /><SortTh label="Version" k="version" sort={tbl.sort} onToggle={tbl.toggle} />{<SortTh label="My role" k="role" sort={tbl.sort} onToggle={tbl.toggle} />}<SortTh label="Requested by" k="by" sort={tbl.sort} onToggle={tbl.toggle} />{manyProducts && <SortTh label="Product" k="product" sort={tbl.sort} onToggle={tbl.toggle} />}<SortTh label="Implementation" k="impl" sort={tbl.sort} onToggle={tbl.toggle} /><SortTh label="Activity" k="activity" sort={tbl.sort} onToggle={tbl.toggle} /><SortTh label="PCI scope" k="pci" sort={tbl.sort} onToggle={tbl.toggle} /><SortTh label="Resource" k="resource" sort={tbl.sort} onToggle={tbl.toggle} /><SortTh label="Dates" k="dates" sort={tbl.sort} onToggle={tbl.toggle} /><th className="th">DAYS</th><SortTh label="Status" k="status" sort={tbl.sort} onToggle={tbl.toggle} /><SortTh label="Report" k="report" sort={tbl.sort} onToggle={tbl.toggle} /><SortTh label="Submitted" k="submitted" sort={tbl.sort} onToggle={tbl.toggle} /></tr></thead>
            <tbody className="divide-y divide-slate-100">
              {tbl.sorted.map((b) => (
                <tr key={b.id} className={`cursor-pointer ${STATUS_ROW[b.status]}`} tabIndex={0} onClick={() => setSel(b)} onKeyDown={(e) => e.key === 'Enter' && setSel(b)}>
                  <td className="td"><div className="font-medium">{b.application_name}</div><div className="text-xs text-slate-500"><span className="font-mono break-all">{b.id}</span></div></td>
                  <VersionCell version={b.application_version} comment={b.additional_comments} />
                  <td className="td text-xs">{b.is_poc ? <Pill className="bg-accent-50 text-accent-700">POC</Pill> : b.is_mine ? <Pill className="bg-slate-100 text-slate-600">Requester</Pill> : <span className="text-slate-400">—</span>}</td>
                  <td className="td text-xs">{b.is_mine ? 'You' : b.requester_name}</td>
                  {manyProducts && <td className="td text-xs">{b.product_name ?? '—'}</td>}
                  <td className="td text-xs">{b.implementation_name ?? '—'}</td>
                  <td className="td">{b.activity_name}{b.duration_days ? <div className="text-xs text-slate-500">{b.duration_days} working days</div> : null}</td>
                  <td className="td">{b.pci_dss_scope ? <Pill className="bg-amber-100 text-amber-800">PCI</Pill> : <span className="text-xs text-slate-500">Not in scope</span>}</td>
                  <td className={`td ${isReleased(b) ? 'text-slate-400' : ''}`}>{b.requires_resource ? (resourceLabel(b) ?? '—') : <span className="text-xs text-slate-500">Not required</span>}</td>
                  <td className={`td whitespace-nowrap ${isReleased(b) ? 'text-slate-400' : ''}`}>{b.start_date ? <>{fmt(b.start_date)} – {fmt(b.end_date)}</> : <span className="text-xs text-slate-500">Date flexible</span>}</td><td className="td"><DaysCell b={b} /></td>
                  <td className="td"><StatusBadge status={b.status} concluded={!!b.concluded_at} />{b.pending_change_request && <div className="mt-1 text-xs text-amber-700">Change requested</div>}</td>
                  <td className="td"><ReportLink shared={b.report_shared} type={b.report_type} url={b.report_url} />{(b.reports?.length ?? 0) > 1 && <div className="mt-0.5 text-[11px] text-slate-500">latest of {b.reports!.length} reports</div>}{b.report_comments && <div className="mt-1 max-w-48 truncate text-xs text-slate-500" title={b.report_comments}>{b.report_comments}</div>}</td>
                  <td className="td text-xs text-slate-500">{fmtDateTime(b.submitted_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      {sel && <BookingDetail booking={sel} onClose={() => setSel(null)} onChanged={() => { setSel(null); reload() }} />}
    </div>
  )
}

function BookingDetail({ booking: b, onClose, onChanged }: { booking: Booking; onClose: () => void; onChanged: () => void }) {
  const toast = useToast()
  const hist = useAsync<any>(() => get(`/api/bookings/${b.id}/history`), [b.id])
  const settings = useAsync<any>(() => get('/api/settings/public'))
  const [mode, setMode] = useState<null | 'cancel' | 'reschedule'>(null)
  const [newStart, setNewStart] = useState('')
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const active = b.status === 'pending_approval' || b.status === 'approved'
  const directCancel = b.status === 'pending_approval' && settings.data?.requester_direct_cancel_pending

  async function cancelDirect(r: string) {
    try { await post(`/api/bookings/${b.id}/cancel`, { reason: r }); toast('success', 'Booking cancelled; reservation released'); onChanged() }
    catch (e) { toast('error', validationMessage(e)) }
  }
  async function requestChange() {
    setBusy(true)
    try {
      const r = await post<any>(`/api/bookings/${b.id}/change-requests`, { request_type: mode, reason, proposed_start_date: mode === 'reschedule' ? newStart : null })
      if (r.preview && !r.preview.available) toast('info', 'Request submitted. Note: the proposed dates currently show a conflict; the admin will review alternatives.')
      else toast('success', mode === 'cancel' ? 'Cancellation request submitted' : `Reschedule request submitted${r.preview?.end_date ? ` (new end date would be ${fmt(r.preview.end_date)})` : ''}`)
      onChanged()
    } catch (e) { toast('error', validationMessage(e)) } finally { setBusy(false) }
  }

  return (
    <Modal open onClose={onClose} size="lg" title={<span>{b.application_name} <span className="ml-1 align-middle"><StatusBadge status={b.status} concluded={!!b.concluded_at} /></span>{b.is_poc && <Pill className="ml-2 bg-accent-50 text-accent-700">You are the POC</Pill>}</span>}
      footer={active && (b.is_mine || b.is_poc) && !b.pending_change_request ? <>
        {directCancel ? <button className="btn-danger" onClick={() => setMode('cancel')}>Cancel request</button> : <button className="btn-secondary" onClick={() => setMode('cancel')}>Request cancellation</button>}
        <button className="btn-secondary" onClick={() => setMode('reschedule')}>Request reschedule</button>
      </> : undefined}>
      <div className="space-y-4">
        <KV items={[
          ...((b.concluded_at && b.status === 'approved' ? [['Concluded by engineer', `${b.concluded_note ?? ''} (${fmtDateTime(b.concluded_at)})`]] : []) as [string, string][]),
          ['Booking ID', <span className="font-mono text-xs break-all">{b.id}</span>], ['Resource', b.requires_resource ? <span className={isReleased(b) ? 'text-slate-400' : ''}>{resourceLabel(b) ?? '—'}</span> : 'Not required'],
          ['Activity', b.duration_days ? `${b.activity_name} (${b.duration_days} working days)` : b.activity_name], ['Application version', b.application_version],
          ['Product', b.product_name ?? '—'], ['Implementation', b.implementation_name ?? '—'],
          ...(!b.is_mine ? [['Requested by', b.requester_name ?? '—'] as [string, string]] : []),
          ['Start date', fmt(b.start_date)], ['Expected end date', fmt(b.end_date)], ['PCI DSS scope', b.pci_dss_scope ? 'Yes' : 'No'],
          ['POC', `${b.poc_name} <${b.poc_email}>`], ['Submitted', fmtDateTime(b.submitted_at)],
          ...(b.expires_at && b.status === 'pending_approval' ? [['Reservation held until', fmtDateTime(b.expires_at)] as [string, string]] : []),
          ...(b.rejection_reason ? [['Rejection reason', b.rejection_reason] as [string, string]] : []),
          ...(b.cancellation_reason ? [['Cancellation reason', b.cancellation_reason] as [string, string]] : []),
          ['Report', <ReportBadge shared={b.report_shared} type={b.report_type} />],
          ...((b.reports?.length ?? 0) > 1 ? [['All reports', <ReportHistory reports={b.reports!} />] as [string, React.ReactNode]] : []),
          ...(b.report_shared && b.report_url ? [['Report link', <span><ReportLink shared type={b.report_type} url={b.report_url} label="Open" /><div className="mt-1 text-xs text-slate-500">Opens in a new tab. You may be asked to sign in to your company account.</div></span>] as [string, React.ReactNode]] : []),
          ...(b.report_comments ? [['Report comments', <span className="whitespace-pre-wrap">{b.report_comments}</span>] as [string, React.ReactNode]] : []),
          ...(b.additional_comments ? [['Comments', b.additional_comments] as [string, string]] : []),
        ]} />
        {b.pending_change_request && <div className="rounded border border-amber-300 bg-amber-50 p-2 text-sm">A {b.pending_change_request.request_type} request is awaiting admin review{b.pending_change_request.proposed_start_date ? ` (proposed start ${fmt(b.pending_change_request.proposed_start_date)})` : ''}.</div>}
        {mode && !(mode === 'cancel' && directCancel) && (
          <div className="space-y-3 rounded-md border border-slate-200 bg-slate-50 p-3">
            <div className="text-sm font-semibold">{mode === 'cancel' ? 'Request cancellation' : 'Request reschedule'}</div>
            {mode === 'reschedule' && <Field label="Proposed new start date *" htmlFor="ns"><input id="ns" type="date" className="input w-48" value={newStart} onChange={(e) => setNewStart(e.target.value)} /></Field>}
            <Field label="Reason *" htmlFor="rr"><textarea id="rr" className="input min-h-16" value={reason} maxLength={2000} onChange={(e) => setReason(e.target.value)} /></Field>
            <div className="flex gap-2"><button className="btn-secondary" onClick={() => setMode(null)}>Back</button><button className="btn-primary" disabled={busy || !reason.trim() || (mode === 'reschedule' && !newStart)} onClick={requestChange}>Submit request</button></div>
          </div>
        )}
        <div>
          <div className="label">History</div>
          {hist.loading ? <Spinner /> : (
            <ol className="relative space-y-2 border-l border-slate-200 pl-4 text-sm">
              {hist.data?.events.map((e: any, i: number) => (
                <li key={i}><div className="absolute -left-1.5 mt-1.5 h-3 w-3 rounded-full border-2 border-surface bg-accent" />
                  <div className="text-xs text-slate-500">{fmtDateTime(e.at)}</div>
                  <div>{e.type === 'status' ? <>Status → <span className="font-medium">{STATUS_LABELS[e.to_status as BookingStatus] ?? e.to_status}</span></> : e.type === 'change_request' ? <>Requested {e.request_type}{e.proposed_start_date ? ` (start ${fmt(e.proposed_start_date)})` : ''}</> : <>Change request {e.status}</>}</div>
                  {e.note && <div className="text-xs text-slate-600">{e.note}</div>}
                </li>
              ))}
            </ol>
          )}
        </div>
      </div>
      <ConfirmDialog open={mode === 'cancel' && !!directCancel} title="Cancel booking request" tone="danger" confirmLabel="Cancel booking"
        message="Your pending reservation will be released immediately." requireReason reasonLabel="Reason for cancellation"
        onConfirm={cancelDirect} onClose={() => setMode(null)} />
    </Modal>
  )
}
