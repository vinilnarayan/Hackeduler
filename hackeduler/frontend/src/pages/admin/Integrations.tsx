import { useEffect, useState } from 'react'
import { Copy, KeyRound, Plug } from 'lucide-react'
import { get, post, put, validationMessage } from '../../api/client'
import { ErrorState, Field, PageHeader, Pill, Spinner } from '../../components/ui'
import { fmtDateTime } from '../../lib/dates'
import { useToast } from '../../lib/toast'
import { useAsync } from '../../lib/useAsync'
import { HackieSettings } from '../../components/HackieSettings'

interface Call { at: string; call?: 'status'; result: 'saved' | 'duplicate' | 'rejected' | 'completed' | 'already_completed'; status: number; ip?: string; code?: string; booking_id?: string; report_name?: string; report_type?: string }
interface SparkCfg {
  enabled: boolean; complete_enabled: boolean; status_endpoint: string; has_key: boolean; key_prefix: string | null; key_created_at: string | null; key_last_used_at: string | null
  base_url: string | null; allowed_ips: string[]; allowed_hosts: string[]; endpoint: string; recent_calls: Call[]
}

const RESULT: Record<string, { label: string; cls: string }> = {
  saved: { label: 'Saved', cls: 'bg-green-100 text-green-800' },
  duplicate: { label: 'Repeat, ignored', cls: 'bg-slate-100 text-slate-600' },
  rejected: { label: 'Refused', cls: 'bg-red-100 text-red-800' },
  completed: { label: 'Completed', cls: 'bg-violet-100 text-violet-800' },
  already_completed: { label: 'Already completed, no change', cls: 'bg-slate-100 text-slate-600' },
}

export default function IntegrationsPage() {
  const toast = useToast()
  const cfg = useAsync<SparkCfg>(() => get('/api/admin/integrations/spark'))
  const [base, setBase] = useState('')
  const [ips, setIps] = useState('')
  const [hosts, setHosts] = useState('')
  const [newKey, setNewKey] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const c = cfg.data

  useEffect(() => {
    if (!c) return
    setBase(c.base_url ?? ''); setIps(c.allowed_ips.join('\n')); setHosts(c.allowed_hosts.join('\n'))
  }, [c?.base_url, c?.allowed_ips.join(), c?.allowed_hosts.join()])  // eslint-disable-line react-hooks/exhaustive-deps

  const list = (s: string) => s.split(/[\n,]+/).map((x) => x.trim()).filter(Boolean)
  const run = async (fn: () => Promise<SparkCfg & { api_key?: string }>, ok?: string) => {
    setBusy(true)
    try { const r = await fn(); cfg.setData(r); if (r.api_key) setNewKey(r.api_key); if (ok) toast('success', ok) }
    catch (e) { toast('error', validationMessage(e)) } finally { setBusy(false) }
  }

  if (cfg.loading && !c) return <Spinner />
  if (cfg.error || !c) return <ErrorState message={cfg.error ?? 'Could not load'} onRetry={cfg.reload} />

  return (
    <div className="space-y-4">
      <PageHeader title="Integrations" subtitle="Let other internal systems send data to Hackeduler, and set up the Hackie chat assistant." />
      <section className="card space-y-4 p-4">
        <div className="flex items-center justify-between">
          <h2 className="flex items-center gap-2 text-sm font-semibold"><Plug className="h-4 w-4" />Spark – report feed {c.enabled ? <Pill className="bg-green-100 text-green-800">On</Pill> : <Pill>Off</Pill>}</h2>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={c.enabled} disabled={busy} onChange={(e) => run(() => put('/api/admin/integrations/spark', { enabled: e.target.checked }), e.target.checked ? 'Spark feed is on' : 'Spark feed is off')} />
            Accept reports from Spark
          </label>
        </div>
        <p className="text-sm text-slate-600">When a report is approved in Spark, Spark sends the booking id, report name and SharePoint link here. Hackeduler saves it, keeps earlier reports in the booking history, and emails the POC and requester. Calling again with the same report changes nothing.</p>

        <div className="grid gap-3 md:grid-cols-2">
          <div className="space-y-3">
            <Field label="Address Spark calls" htmlFor="sp-base" hint="Use the internal address if Spark is on the same server or network, for example http://hackeduler.internal:8080. Leave empty to use the application's public URL.">
              <input id="sp-base" className="input" placeholder="http://hackeduler.internal:8080" value={base} onChange={(e) => setBase(e.target.value)} />
            </Field>
            <div><div className="label">Endpoint</div>
              <div className="flex items-center gap-2"><code className="input flex-1 truncate font-mono text-xs" title={c.endpoint}>POST {c.endpoint}</code>
                <button className="btn-secondary" aria-label="Copy endpoint" onClick={() => { navigator.clipboard?.writeText(c.endpoint).catch(() => undefined); toast('success', 'Copied') }}><Copy className="h-4 w-4" /></button></div>
              <p className="mt-1 text-xs text-slate-500">Header <code>X-API-Key</code>. Body: <code>booking_id</code>, <code>report_name</code> ("Met Report" or "Not Met Report"), <code>report_url</code>, optional <code>comments</code>.</p></div>
            <div><div className="label">API key</div>
              <div className="flex flex-wrap items-center gap-2">
                <code className="input flex-1 font-mono text-xs">{c.has_key ? `${c.key_prefix}••••••••••••` : 'No key yet'}</code>
                <button className="btn-secondary" disabled={busy} onClick={() => run(() => post('/api/admin/integrations/spark/key'), 'New key generated – copy it now')}><KeyRound className="h-4 w-4" />{c.has_key ? 'Generate new key' : 'Generate key'}</button>
              </div>
              <p className="mt-1 text-xs text-slate-500">{c.has_key ? `Created ${fmtDateTime(c.key_created_at)} · last used ${fmtDateTime(c.key_last_used_at)}.` : 'Generate a key, give it to the Spark team, then switch the feed on.'} A new key is shown once and stops the old one working at once.</p></div>
          </div>
          <div className="space-y-3">
            <Field label="Allowed SharePoint addresses" htmlFor="sp-hosts" hint="One per line. A report link must be on one of these (sub-domains included). Empty = any https link.">
              <textarea id="sp-hosts" className="input font-mono text-xs" rows={2} value={hosts} onChange={(e) => setHosts(e.target.value)} />
            </Field>
            <Field label="Where Spark calls from (allowed IP addresses)" htmlFor="sp-ips" hint="One per line, e.g. 10.20.0.15 or 10.20.0.0/24. Only these addresses may call, and they still need the API key. Empty = any address that has the key. Not sure of Spark's address? Switch the feed on, let Spark call once, then use Allow next to it in Recent calls.">
              <textarea id="sp-ips" className="input font-mono text-xs" rows={3} value={ips} onChange={(e) => setIps(e.target.value)} />
            </Field>
          </div>
        </div>
        <div className="flex justify-end"><button className="btn-primary" disabled={busy} onClick={() => run(() => put('/api/admin/integrations/spark', { base_url: base, allowed_ips: list(ips), allowed_hosts: list(hosts) }), 'Saved')}>Save</button></div>
      </section>

      {newKey && (
        <div className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm" role="alert">
          <div className="font-semibold">Copy the API key now. It will not be shown again.</div>
          <div className="mt-2 flex items-center gap-2"><code className="input flex-1 font-mono text-xs break-all">{newKey}</code>
            <button className="btn-secondary" onClick={() => { navigator.clipboard?.writeText(newKey).catch(() => undefined); toast('success', 'Copied') }}><Copy className="h-4 w-4" />Copy</button>
            <button className="btn-ghost" onClick={() => setNewKey(null)}>Done</button></div>
        </div>
      )}

      <section className="card space-y-3 p-4">
        <div className="flex items-center justify-between">
          <h2 className="flex items-center gap-2 text-sm font-semibold"><Plug className="h-4 w-4" />Spark – mark bookings completed {c.complete_enabled ? <Pill className="bg-green-100 text-green-800">On</Pill> : <Pill>Off</Pill>}</h2>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={c.complete_enabled} disabled={busy} onChange={(e) => run(() => put('/api/admin/integrations/spark', { complete_enabled: e.target.checked }), e.target.checked ? 'Marking completed from Spark is on' : 'Marking completed from Spark is off')} />
            Accept “Completed” from Spark
          </label>
        </div>
        <p className="text-sm text-slate-600">When a resource moves a job to <b>Ready for Review</b> in Spark, Spark tells Hackeduler and the booking becomes <b>Completed</b>. Only approved bookings are completed (the end date does not matter), a repeat call changes nothing, and nobody is emailed. It uses the same API key and “Where Spark calls from” list as the report feed. The report link follows later, from the report feed, once the report is approved.</p>
        <div><div className="label">Endpoint</div>
          <div className="flex items-center gap-2"><code className="input flex-1 truncate font-mono text-xs" title={c.status_endpoint}>POST {c.status_endpoint}</code>
            <button className="btn-secondary" aria-label="Copy status endpoint" onClick={() => { navigator.clipboard?.writeText(c.status_endpoint).catch(() => undefined); toast('success', 'Endpoint copied') }}><Copy className="h-4 w-4" /></button></div></div>
        <pre className="overflow-x-auto rounded-md bg-slate-100 p-3 text-xs">{`X-API-Key: <the key from above>\nContent-Type: application/json\n\n{ "booking_id": "<booking id>", "status": "Completed", "comments": "Ready for Review in Spark" }`}</pre>
      </section>

      <section className="card p-4">
        <h2 className="mb-2 text-sm font-semibold">Recent calls from Spark</h2>
        {c.recent_calls.length === 0 ? <p className="text-sm text-slate-500">No calls yet.</p> : (
          <div className="overflow-x-auto"><table className="w-full text-sm">
            <thead><tr className="text-left text-xs text-slate-500"><th className="py-1 pr-3">When</th><th className="pr-3">Result</th><th className="pr-3">Call</th><th className="pr-3">Report</th><th className="pr-3">Booking</th><th>Called from</th></tr></thead>
            <tbody>{c.recent_calls.map((r, i) => (
              <tr key={i} className="border-t border-slate-100">
                <td className="py-1 pr-3 whitespace-nowrap">{fmtDateTime(r.at)}</td>
                <td className="pr-3"><Pill className={RESULT[r.result]?.cls}>{RESULT[r.result]?.label ?? r.result}</Pill>{r.result === 'rejected' && <span className="ml-1 text-xs text-slate-500">{r.status} {r.code}</span>}</td>
                <td className="pr-3">{r.call === 'status' ? 'Mark completed' : 'Report'}</td>
                <td className="pr-3">{r.call === 'status' ? '—' : r.report_type ?? r.report_name ?? '—'}</td>
                <td className="pr-3 font-mono text-xs">{r.booking_id ? r.booking_id.slice(0, 8) + '…' : '—'}</td>
                <td className="font-mono text-xs">{r.ip ?? '—'}{r.ip && !list(ips).includes(r.ip) && <button className="btn-ghost ml-2 px-1.5 py-0 text-[11px] underline" onClick={() => setIps((v) => [...list(v), r.ip!].join('\n'))}>Allow</button>}</td>
              </tr>))}</tbody></table></div>
        )}
      </section>

      <HackieSettings />
    </div>
  )
}
