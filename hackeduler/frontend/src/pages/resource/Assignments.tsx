import VersionCell from '../../components/VersionCell'
import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { Search } from 'lucide-react'
import { get, post, qs, validationMessage } from '../../api/client'
import { ConfirmDialog } from '../../components/ConfirmDialog'
import { useToast } from '../../lib/toast'
import type { Booking } from '../../api/types'
import { ReportEditor } from '../../components/ReportEditor'
import { ResourceDetailsEditor } from '../../components/ResourceDetailsEditor'
import { Empty, ErrorState, KV, Modal, PageHeader, ReportLink, Spinner, StatusBadge } from '../../components/ui'
import { DaysCell } from '../../components/DaysCell'
import { STATUS_ROW } from '../../lib/status'
import { fmt, fmtDateTime } from '../../lib/dates'
import { useAsync } from '../../lib/useAsync'
import { SortTh, useSort } from '../../components/SortTh'

type Row = Booking & { requester_email?: string | null; extra_resources?: string[] }

export default function Assignments() {
  const [q, setQ] = useState('')
  const [report, setReport] = useState('')
  const [status, setStatus] = useState('')
  const [editing, setEditing] = useState(false)
  const [completing, setCompleting] = useState(false)
  const toast = useToast()
  const [params, setParams] = useSearchParams()
  const [sel, setSelState] = useState<string | null>(params.get('booking'))   // opened from the dashboard calendar
  const setSel = (id: string | null) => { setSelState(id); setEditing(false); setCompleting(false); if (!id && params.has('booking')) setParams({}, { replace: true }) }
  // the header's "Open booking" link changes ?booking= while this page is already open: follow it
  const wanted = params.get('booking')
  useEffect(() => { if (wanted) { setSelState(wanted); setEditing(false); setCompleting(false) } }, [wanted])
  const { data, error, loading, reload } = useAsync<{ total: number; items: Row[] }>(() => get('/api/resource/bookings' + qs({ q, report, status })), [q, report, status])
  const tbl = useSort(data?.items, { id: (b) => b.id, app: (b) => b.application_name, version: (b) => b.application_version, activity: (b) => b.activity_name, dates: (b) => b.start_date, poc: (b) => b.poc_name, status: (b) => b.status, report: (b) => (b.report_shared ? (b.report_type ?? 'Shared') : '') })
  const current = data?.items.find((b) => b.id === sel) ?? null
  const early = !!current?.end_date && current.end_date >= new Date().toLocaleDateString('en-CA')   // end date not yet passed: a comment is required
  return (
    <div>
      <PageHeader title="My assignments" subtitle="Bookings assigned to you. Open one to edit its details or record whether the report has been shared." />
      <div className="mb-3 flex flex-wrap items-center gap-3">
        <div className="relative"><Search className="absolute top-2.5 left-2.5 h-4 w-4 text-slate-400" /><input className="input w-72 pl-8" placeholder="Search ID, application, version, POC" aria-label="Search" value={q} onChange={(e) => setQ(e.target.value)} /></div>
        <select className="input w-44" aria-label="Report filter" value={report} onChange={(e) => setReport(e.target.value)}><option value="">All reports</option><option value="shared">Report shared</option><option value="pending">Not shared</option></select>
        <select className="input w-44" aria-label="Status filter" value={status} onChange={(e) => setStatus(e.target.value)}><option value="">All statuses</option><option value="approved">Approved</option><option value="completed">Completed</option></select>
      </div>
      <div className="card overflow-x-auto">
        {error ? <ErrorState message={error} onRetry={reload} /> : loading && !data ? <Spinner /> : !data?.items.length ? <Empty title="No assignments" hint="Approved bookings for your resource appear here." /> : (
          <table className="min-w-full divide-y divide-slate-200">
            <thead className="bg-slate-50"><tr><SortTh label="Booking ID" k="id" sort={tbl.sort} onToggle={tbl.toggle} /><SortTh label="Application" k="app" sort={tbl.sort} onToggle={tbl.toggle} /><SortTh label="Version" k="version" sort={tbl.sort} onToggle={tbl.toggle} /><SortTh label="Activity" k="activity" sort={tbl.sort} onToggle={tbl.toggle} /><SortTh label="Dates" k="dates" sort={tbl.sort} onToggle={tbl.toggle} /><th className="th">DAYS</th><SortTh label="POC" k="poc" sort={tbl.sort} onToggle={tbl.toggle} /><SortTh label="Status" k="status" sort={tbl.sort} onToggle={tbl.toggle} /><SortTh label="Report" k="report" sort={tbl.sort} onToggle={tbl.toggle} /></tr></thead>
            <tbody className="divide-y divide-slate-100">{tbl.sorted.map((b) => (
              <tr key={b.id} tabIndex={0} className={`cursor-pointer ${STATUS_ROW[b.status]}`} onClick={() => setSel(b.id)} onKeyDown={(e) => e.key === 'Enter' && setSel(b.id)}>
                <td className="td min-w-[17rem] font-mono text-xs break-all" title={b.id}>{b.id}</td><td className="td font-medium">{b.application_name}</td><VersionCell version={b.application_version} comment={b.additional_comments} /><td className="td">{b.activity_name}</td>
                <td className="td whitespace-nowrap">{fmt(b.start_date)} – {fmt(b.end_date)}</td><td className="td"><DaysCell b={b} /></td><td className="td text-xs">{b.poc_name}<div className="text-slate-500">{b.poc_email}</div></td>
                <td className="td"><StatusBadge status={b.status} /></td>
                <td className="td"><ReportLink shared={b.report_shared} type={b.report_type} url={b.report_url} />{b.report_comments && <div className="mt-1 max-w-48 truncate text-xs text-slate-500" title={b.report_comments}>{b.report_comments}</div>}</td>
              </tr>
            ))}</tbody>
          </table>
        )}
      </div>
      {current && (
        <Modal open onClose={() => setSel(null)} size="lg" title={<span>{current.application_name} <span className="ml-1 align-middle"><StatusBadge status={current.status} /></span></span>}>
          <div className="space-y-4">
            {current.status === 'approved' && !editing && <div className="flex justify-end gap-2"><button className="btn-success" onClick={() => setCompleting(true)}>{early ? 'Mark completed early' : 'Mark completed'}</button><button className="btn-secondary" onClick={() => setEditing(true)}>Edit details</button></div>}
            {editing && <ResourceDetailsEditor booking={current} onCancel={() => setEditing(false)} onSaved={() => { setEditing(false); reload() }} />}
            <KV items={[
              ['Booking ID', <span className="font-mono text-xs break-all">{current.id}</span>], ['Application', `${current.application_name} v${current.application_version}`], ['Activity', current.duration_days ? `${current.activity_name} (${current.duration_days} working days)` : current.activity_name],
              ['Dates', `${fmt(current.start_date)} – ${fmt(current.end_date)}`], ['PCI DSS scope', current.pci_dss_scope ? 'Yes' : 'No'],
              ['Product', current.product_name ?? '—'], ['Implementation', current.implementation_name ?? '—'],
              ['Requested by', current.requester_name ?? '—'], ['POC', `${current.poc_name} <${current.poc_email}>`],
              ...((current.extra_resources?.length ? [['Also assigned', current.extra_resources.join(', ')]] : []) as [string, string][]),
              ...((current.additional_comments ? [['Requester comments', current.additional_comments]] : []) as [string, string][]),
              ['Submitted', fmtDateTime(current.submitted_at)],
            ]} />
            <ReportEditor key={`${current.id}-${current.report_shared}-${current.report_type}-${current.report_comments}-${current.report_url}`} booking={current} url={`/api/resource/bookings/${current.id}/report`} onSaved={() => reload()} />
          </div>
        </Modal>
      )}
      {current && (
        <ConfirmDialog open={completing} tone="success" confirmLabel="Mark completed" onClose={() => setCompleting(false)}
          title={early ? 'Mark this assessment completed early?' : 'Mark this assessment completed?'}
          requireReason={early} reasonLabel={early ? 'Why are you completing it early?' : 'Comment (optional)'}
          message={<><b>{current.application_name} v{current.application_version}</b>{early ? <> was planned to end on <b>{fmt(current.end_date)}</b>.</> : <> ended on <b>{fmt(current.end_date)}</b>.</>}
            <div className="mt-2 rounded-md border border-amber-300 bg-amber-50 p-2 text-xs text-amber-900">Completing it records the days actually worked in the utilisation reports{early ? ', and the administrator will see your comment' : ''}.</div></>}
          onConfirm={async (note) => {
            try { await post(`/api/resource/bookings/${current.id}/complete`, { note: note || null }); toast('success', early ? 'Booking marked completed (early). Your comment was recorded.' : 'Booking marked completed'); setCompleting(false); setSel(null); reload() }
            catch (e) { toast('error', validationMessage(e)) }
          }} />
      )}
    </div>
  )
}
