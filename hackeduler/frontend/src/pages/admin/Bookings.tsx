import VersionCell from '../../components/VersionCell'
import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { AlertTriangle, CalendarPlus, Download, Mail, Search } from 'lucide-react'
import { SendEmailDialog } from '../../components/SendEmailDialog'
import { get, qs } from '../../api/client'
import type { ActivityType, AdminBooking, Product, ResourceAdmin } from '../../api/types'
import { AdminBookingModal } from '../../components/AdminBookingModal'
import { SortTh, type SortState } from '../../components/SortTh'
import { Empty, ErrorState, PageHeader, Pill, ScanPill, Spinner, StatusBadge, ReportLink } from '../../components/ui'
import { fmt, fmtDateTime } from '../../lib/dates'
import { DaysCell } from '../../components/DaysCell'
import { STATUS_LABELS, STATUS_ROW } from '../../lib/status'

type TabKey = 'open' | 'completed' | 'closed'
const TABS: { key: TabKey; label: string; statuses: string[] }[] = [
  { key: 'open', label: 'Upcoming / In progress', statuses: ['pending_approval', 'approved'] },
  { key: 'completed', label: 'Completed', statuses: [] },
  { key: 'closed', label: 'Cancelled / Rejected / Expired', statuses: ['cancelled', 'rejected', 'expired'] },
]
const tabOfStatus = (s: string): TabKey => (s === 'completed' ? 'completed' : ['cancelled', 'rejected', 'expired'].includes(s) ? 'closed' : 'open')
import { useAsync } from '../../lib/useAsync'

export default function AdminBookings() {
  const [sp, setSp] = useSearchParams()
  const f = { status: sp.get('status') ?? '', resource_id: sp.get('resource_id') ?? '', product_id: sp.get('product_id') ?? '', activity_type_id: sp.get('activity_type_id') ?? '', q: sp.get('q') ?? '', start: sp.get('start') ?? '', end: sp.get('end') ?? '', needs_review: sp.get('needs_review') ?? '', pci: sp.get('pci') ?? '', report: sp.get('report') ?? '', scan: sp.get('scan') ?? '', sort_by: sp.get('sort_by') ?? '', sort_dir: sp.get('sort_dir') ?? '' }
  // 'report' filter -> API params: shared / not_shared / V1 / Met
  const reportQs = f.report === 'shared' ? { report_shared: 'true' } : f.report === 'not_shared' ? { report_shared: 'false' } : f.report ? { report_shared: 'true', report_type: f.report } : {}
  const tab: TabKey = (['open', 'completed', 'closed'] as const).find((t) => t === sp.get('tab')) ?? (f.status ? tabOfStatus(f.status) : 'open')   // a link like ?status=completed opens the right tab
  const { report: _r, ...fApi0 } = f
  const fApi = { ...fApi0, tab, sort_by: f.sort_by || 'dates', sort_dir: f.sort_by ? f.sort_dir : 'asc' }   // opens sorted by dates, earliest first
  const showDeleted = sp.get('deleted') === '1'
  const set = (k: keyof typeof f, v: string) => { const n = new URLSearchParams(sp); v ? n.set(k, v) : n.delete(k); setSp(n, { replace: true }) }
  const [page, setPage] = useState(0)
  const [picked, setPicked] = useState<Record<string, AdminBooking>>({})      // rows ticked for "Send email" (kept across tabs and pages)
  const [mailing, setMailing] = useState(false)
  const pickedList = Object.values(picked)
  const toggleOne = (b: AdminBooking) => setPicked((p) => { const n = { ...p }; if (n[b.id]) delete n[b.id]; else n[b.id] = b; return n })
  const sort: SortState | null = f.sort_by ? { key: f.sort_by, dir: f.sort_dir === 'desc' ? 'desc' : 'asc' } : { key: 'dates', dir: 'asc' }
  const toggleSort = (k: string) => {
    const n = new URLSearchParams(sp)
    if (!sort || sort.key !== k) { n.set('sort_by', k); n.set('sort_dir', 'asc') } else if (sort.dir === 'asc') { n.set('sort_dir', 'desc') } else { n.delete('sort_by'); n.delete('sort_dir') }
    setPage(0); setSp(n, { replace: true })
  }
  // The open booking lives in the address (?booking=<id>) so a link from the Team Calendar, or a copied address, opens its details.
  const sel = sp.get('booking')
  const setSel = (id: string | null) => { const n = new URLSearchParams(sp); if (id) n.set('booking', id); else n.delete('booking'); setSp(n, { replace: true }) }
  const PAGE = 50
  const { data, error, loading, reload } = useAsync<{ total: number; items: AdminBooking[]; summary?: { total: number; pci: number; non_pci: number; report_shared: number; report_not_shared: number }; tab_counts?: Record<TabKey, number> }>(() => get('/api/admin/bookings' + qs({ ...fApi, ...reportQs, ...(showDeleted ? { include_deleted: 'true' } : {}), limit: PAGE, offset: page * PAGE })), [sp.toString(), page])
  const resources = useAsync<ResourceAdmin[]>(() => get('/api/admin/resources'))
  const acts = useAsync<ActivityType[]>(() => get('/api/admin/activity-types'))
  const products = useAsync<Product[]>(() => get('/api/admin/products'))
  return (
    <div>
      <PageHeader title="Bookings" subtitle="Review, approve, reject, modify and reassign bookings."
        actions={<>
          <button type="button" className="btn-primary" disabled={!pickedList.length} onClick={() => setMailing(true)} title={pickedList.length ? 'Email the POC of each selected booking' : 'Tick one or more bookings first'}><Mail className="h-4 w-4" />Send email{pickedList.length ? ` (${pickedList.length})` : ''}</button>
          <a className="btn-secondary" href={'/api/admin/reports/bookings.csv' + qs({ status: f.status, start: f.start, end: f.end, resource_id: f.resource_id, product_id: f.product_id, pci: f.pci, scan: f.scan, ...reportQs })}><Download className="h-4 w-4" />CSV</a>
          <a className="btn-secondary" href={'/api/admin/reports/bookings.xlsx' + qs({ status: f.status, start: f.start, end: f.end, resource_id: f.resource_id, product_id: f.product_id, pci: f.pci, scan: f.scan, ...reportQs })}><Download className="h-4 w-4" />Excel</a>
          <Link className="btn-primary" to="/admin/bookings/new"><CalendarPlus className="h-4 w-4" />Manual allocation</Link>
        </>} />
      <div className="mb-3 flex flex-wrap gap-2 text-sm" aria-live="polite" data-testid="booking-counts">
        <span className="card px-3 py-1.5"><b className="tabular-nums">{data?.summary?.total ?? data?.total ?? '…'}</b> {(data?.summary?.total ?? data?.total) === 1 ? 'booking' : 'bookings'}</span>
        <span className="card px-3 py-1.5">PCI <b className="tabular-nums">{data?.summary?.pci ?? '…'}</b> · Non-PCI <b className="tabular-nums">{data?.summary?.non_pci ?? '…'}</b></span>
        <span className="card px-3 py-1.5">Report shared <b className="tabular-nums">{data?.summary?.report_shared ?? '…'}</b> · Not shared <b className="tabular-nums">{data?.summary?.report_not_shared ?? '…'}</b></span>
      </div>
      <div className="card mb-3 grid gap-2 p-3 sm:grid-cols-2 lg:grid-cols-5">
        <label className="relative sm:col-span-2"><span className="sr-only">Search</span><Search className="absolute top-2 left-2 h-4 w-4 text-slate-400" /><input className="input pl-8" placeholder="Booking ID, application, version, POC…" value={f.q} onChange={(e) => set('q', e.target.value)} /></label>
        <label className="flex items-center gap-2 text-sm text-slate-700"><input type="checkbox" checked={showDeleted} onChange={(e) => { const n = new URLSearchParams(sp); e.target.checked ? n.set('deleted', '1') : n.delete('deleted'); setPage(0); setSp(n, { replace: true }) }} />Show deleted bookings</label>
        <select className="input" aria-label="Status" value={f.status} onChange={(e) => { const n = new URLSearchParams(sp); const v = e.target.value; if (v) { n.set('status', v); n.set('tab', tabOfStatus(v)) } else n.delete('status'); setPage(0); setSp(n, { replace: true }) }}><option value="">All statuses</option>{Object.entries(STATUS_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
        <select className="input" aria-label="Resource" value={f.resource_id} onChange={(e) => set('resource_id', e.target.value)}><option value="">All resources</option>{resources.data?.map((r) => <option key={r.id} value={r.id}>{r.display_name} – {r.engineer_name}</option>)}</select>
        <select className="input" aria-label="Product" value={f.product_id} onChange={(e) => set('product_id', e.target.value)}><option value="">All products</option>{products.data?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select>
        <select className="input" aria-label="Activity type" value={f.activity_type_id} onChange={(e) => set('activity_type_id', e.target.value)}><option value="">All activities</option>{acts.data?.map((a) => <option key={a.id} value={a.id}>{a.name}{a.base_duration_days ? ` (${a.base_duration_days}d)` : ''}</option>)}</select>
        <input type="date" className="input" aria-label="From" value={f.start} onChange={(e) => set('start', e.target.value)} />
        <input type="date" className="input" aria-label="To" value={f.end} onChange={(e) => set('end', e.target.value)} />
        <select className="input" aria-label="Review flag" value={f.needs_review} onChange={(e) => set('needs_review', e.target.value)}><option value="">Any review state</option><option value="true">Needs review</option><option value="false">No review flag</option></select>
        <select className="input" aria-label="PCI DSS scope" value={f.pci} onChange={(e) => set('pci', e.target.value)}><option value="">Any PCI scope</option><option value="true">PCI in scope</option><option value="false">Not PCI</option></select>
        <select className="input" aria-label="Report" value={f.report} onChange={(e) => set('report', e.target.value)}><option value="">Any report state</option><option value="shared">Report shared</option><option value="not_shared">Report not shared</option><option value="V1">Shared – Not Met Report</option><option value="Met">Shared – Met Report</option></select>
        <select className="input" aria-label="Scan suitability" value={f.scan} onChange={(e) => set('scan', e.target.value)}><option value="">Any scan state</option><option value="yes">Suitable to scan</option><option value="no">Not suitable</option><option value="none">Not decided yet</option></select>
      </div>
      <div className="mb-0 flex flex-wrap border-b-2 border-slate-200" role="tablist" aria-label="Booking tabs">
        {TABS.map((t) => (
          <button key={t.key} role="tab" aria-selected={tab === t.key} onClick={() => { const n = new URLSearchParams(sp); n.set('tab', t.key); n.delete('status'); setPage(0); setSp(n, { replace: true }) }}
            className={`-mb-0.5 rounded-t-md border-b-[3px] px-4 py-2 text-sm ${tab === t.key ? 'border-accent bg-surface font-semibold text-accent-700' : 'border-transparent text-slate-600 hover:bg-slate-100'}`}>{t.label}{data?.tab_counts ? <span className="ml-1 text-xs opacity-80">({data.tab_counts[t.key]})</span> : null}</button>
        ))}
      </div>
      {pickedList.length > 0 && <div className="my-2 flex flex-wrap items-center gap-3 rounded-md border border-blue-200 bg-blue-50 px-3 py-1.5 text-sm" data-testid="selection-bar"><b>{pickedList.length} selected</b><button type="button" className="text-accent-700 underline" onClick={() => setPicked({})}>Clear selection</button><span className="text-xs text-slate-500">The selection is kept when you change tab or page.</span></div>}
      <div className="card overflow-x-auto rounded-t-none">
        {error ? <ErrorState message={error} onRetry={reload} /> : loading && !data ? <Spinner /> : !data?.items.length ? <Empty title="No bookings match the filters" /> : (
          <table className="min-w-full divide-y divide-slate-200">
            <thead className="bg-slate-50"><tr><th className="th w-8"><input type="checkbox" aria-label="Select all bookings on this page" checked={data.items.length > 0 && data.items.every((b) => picked[b.id])} onChange={(e) => setPicked((p) => { const n = { ...p }; for (const b of data.items) { if (e.target.checked) n[b.id] = b; else delete n[b.id] } return n })} /></th><SortTh label="Booking" k="id" sort={sort} onToggle={toggleSort} /><SortTh label="Application" k="application" sort={sort} onToggle={toggleSort} /><SortTh label="Version" k="version" sort={sort} onToggle={toggleSort} /><SortTh label="Product" k="product" sort={sort} onToggle={toggleSort} /><SortTh label="Activity" k="activity" sort={sort} onToggle={toggleSort} /><SortTh label="PCI" k="pci" sort={sort} onToggle={toggleSort} /><SortTh label="Resource / Engineer" k="resource" sort={sort} onToggle={toggleSort} /><SortTh label="Dates" k="dates" sort={sort} onToggle={toggleSort} /><th className="th">DAYS</th><SortTh label="POC" k="poc" sort={sort} onToggle={toggleSort} /><SortTh label="Requester" k="requester" sort={sort} onToggle={toggleSort} /><SortTh label="Submitted" k="submitted" sort={sort} onToggle={toggleSort} /><SortTh label="Status" k="status" sort={sort} onToggle={toggleSort} /><SortTh label="Report" k="report" sort={sort} onToggle={toggleSort} /></tr></thead>
            <tbody className="divide-y divide-slate-100">
              {data.items.map((b) => (
                <tr key={b.id} tabIndex={0} className={`cursor-pointer ${b.deleted_at ? 'bg-slate-100 text-slate-500 line-through dark:bg-slate-500/10' : STATUS_ROW[b.status]}`} onClick={() => setSel(b.id)} onKeyDown={(e) => e.key === 'Enter' && setSel(b.id)}>
                  <td className="td w-8" onClick={(e) => e.stopPropagation()} onKeyDown={(e) => e.stopPropagation()}><input type="checkbox" aria-label={`Select booking ${b.application_name}`} checked={!!picked[b.id]} onChange={() => toggleOne(b)} /></td>
                  <td className="td min-w-[17rem] font-mono text-xs break-all" title={b.id}>{b.id}</td>
                  <td className="td"><div className="font-medium">{b.application_name}</div><div className="mt-1"><ScanPill value={b.suitable_to_scan} /></div></td>
                  <VersionCell version={b.application_version} comment={b.additional_comments} />
                  <td className="td text-xs">{b.product_name ?? <span className="text-slate-400">—</span>}{b.implementation_name && <div className="text-slate-500">{b.implementation_name}</div>}</td>
                  <td className="td">{b.activity_name}<div className="text-xs text-slate-500">{b.duration_days ? `${b.duration_days}d` : 'no duration'}</div></td>
                  <td className="td">{b.pci_dss_scope ? 'Yes' : 'No'}</td>
                  <td className="td">{b.requires_resource ? <>{b.resource_display_name}{b.extra_resources?.length > 0 && <span className="ml-1 rounded bg-blue-100 px-1 text-xs text-blue-800" title={b.extra_resources.map((r) => r.display_name).join(', ')}>+{b.extra_resources.length}</span>}<div className="text-xs text-slate-500">{b.engineer_name}</div></> : <span className="text-xs text-slate-500">Not required</span>}</td>
                  <td className="td whitespace-nowrap">{b.start_date ? <>{fmt(b.start_date)}<div className="text-xs text-slate-500">→ {fmt(b.end_date)}</div></> : <span className="text-xs text-slate-500">Date flexible</span>}</td><td className="td"><DaysCell b={b} /></td>
                  <td className="td">{b.poc_name}<div className="text-xs text-slate-500">{b.poc_email}</div></td>
                  <td className="td text-xs">{b.requester_name}</td>
                  <td className="td text-xs whitespace-nowrap">{fmtDateTime(b.submitted_at)}</td>
                  <td className="td">{b.deleted_at ? <span className="inline-flex rounded-full bg-slate-200 px-2 py-0.5 text-xs font-medium text-slate-700 no-underline">Deleted</span> : <StatusBadge status={b.status} concluded={!!b.concluded_at} />}<div className="mt-1 flex flex-wrap gap-1">
                    {b.is_force_allocated && <Pill className="bg-red-100 text-red-800">Forced</Pill>}
                    {b.needs_review && <Pill className="bg-amber-100 text-amber-800"><AlertTriangle className="h-3 w-3" />Review</Pill>}
                    {b.pending_change_request && <Pill className="bg-violet-100 text-violet-800">Change req.</Pill>}
                  </div></td>
                  <td className="td"><ReportLink shared={b.report_shared} type={b.report_type} url={b.report_url} />{b.report_comments && <div className="mt-1 max-w-48 truncate text-xs text-slate-500" title={b.report_comments}>{b.report_comments}</div>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      {data && data.total > PAGE && (
        <div className="mt-3 flex items-center justify-end gap-2 text-sm"><span className="text-slate-500">{page * PAGE + 1}–{Math.min((page + 1) * PAGE, data.total)} of {data.total}</span>
          <button className="btn-secondary" disabled={page === 0} onClick={() => setPage(page - 1)}>Previous</button><button className="btn-secondary" disabled={(page + 1) * PAGE >= data.total} onClick={() => setPage(page + 1)}>Next</button></div>
      )}
      <SendEmailDialog open={mailing} bookings={pickedList} onClose={() => setMailing(false)} onSent={() => { setMailing(false); setPicked({}) }} />
      {sel && <AdminBookingModal bookingId={sel} onClose={() => setSel(null)} onChanged={reload} />}
    </div>
  )
}
