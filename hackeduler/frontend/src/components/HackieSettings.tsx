import { useEffect, useState } from 'react'
import { Bot, Sparkles } from 'lucide-react'
import { get, post, put, validationMessage } from '../api/client'
import { ErrorState, Field, Pill, Spinner } from './ui'
import { fmtDateTime } from '../lib/dates'
import { useToast } from '../lib/toast'
import { useAsync } from '../lib/useAsync'

interface Cfg {
  chat_enabled: boolean; ai_enabled: boolean; provider: 'anthropic' | 'openai'; base_url: string | null; model: string | null; has_key: boolean; key_hint: string | null
  daily_limit: number; timeout_seconds: number; ai_ready: boolean; mode: 'ai' | 'rules'; default_urls: Record<string, string>
  last_test_at: string | null; last_test_ok: boolean | null; last_test_message: string | null
}

/** Admin: Hackie (chat assistant) on/off, and the optional AI model behind it. */
export function HackieSettings() {
  const toast = useToast()
  const cfg = useAsync<Cfg>(() => get('/api/admin/assistant'))
  const c = cfg.data
  const [f, setF] = useState({ ai_enabled: false, provider: 'anthropic' as 'anthropic' | 'openai', base_url: '', model: '', api_key: '', daily_limit: 50, timeout_seconds: 30 })
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (c) setF({ ai_enabled: c.ai_enabled, provider: c.provider, base_url: c.base_url ?? '', model: c.model ?? '', api_key: '', daily_limit: c.daily_limit, timeout_seconds: c.timeout_seconds })
  }, [c?.ai_enabled, c?.provider, c?.base_url, c?.model, c?.daily_limit, c?.timeout_seconds, c?.has_key])   // eslint-disable-line react-hooks/exhaustive-deps

  const run = async (fn: () => Promise<Cfg>, ok?: string) => {
    setBusy(true)
    try { const r = await fn(); setF((x) => ({ ...x, api_key: '' })); cfg.setData(r); if (ok) toast('success', ok) } catch (e) { toast('error', validationMessage(e)) } finally { setBusy(false) }
  }
  if (cfg.loading && !c) return <Spinner />
  if (cfg.error || !c) return <ErrorState message={cfg.error ?? 'Could not load'} onRetry={cfg.reload} />

  const save = () => run(() => put('/api/admin/assistant', { ai_enabled: f.ai_enabled, provider: f.provider, base_url: f.base_url, model: f.model, daily_limit: Number(f.daily_limit), timeout_seconds: Number(f.timeout_seconds), ...(f.api_key ? { api_key: f.api_key } : {}) }), 'AI settings saved')
  const test = async () => {
    setBusy(true)
    try { const r = await post<Cfg & { ok: boolean; message: string }>('/api/admin/assistant/test'); cfg.setData(r); toast(r.ok ? 'success' : 'error', r.message) } catch (e) { toast('error', validationMessage(e)) } finally { setBusy(false) }
  }
  const openai = f.provider === 'openai'

  return (
    <>
      <section className="card space-y-3 p-4">
        <div className="flex items-center justify-between">
          <h2 className="flex items-center gap-2 text-sm font-semibold"><Bot className="h-4 w-4" />Hackie – chat assistant {c.chat_enabled ? <Pill className="bg-green-100 text-green-800">On</Pill> : <Pill>Off</Pill>}</h2>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={c.chat_enabled} disabled={busy} onChange={(e) => run(() => put('/api/admin/assistant', { chat_enabled: e.target.checked }), e.target.checked ? 'Hackie is on' : 'Hackie is off')} />
            Show Hackie to everyone
          </label>
        </div>
        <p className="text-sm text-slate-600">A chat button for requesters, engineers and admins. Hackie answers questions about bookings, reports, pending work, holidays and leave using only what the person's own screens show. It can only read: it never creates, changes or deletes anything. Every question is recorded in the audit log. {c.mode === 'ai' ? 'It currently uses the AI model below.' : 'It currently answers from built-in rules (no AI).'}</p>
      </section>

      <section className="card space-y-3 p-4">
        <div className="flex items-center justify-between">
          <h2 className="flex items-center gap-2 text-sm font-semibold"><Sparkles className="h-4 w-4" />Hackie – AI model {c.ai_ready ? <Pill className="bg-green-100 text-green-800">On</Pill> : <Pill>Off</Pill>}</h2>
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.ai_enabled} onChange={(e) => setF({ ...f, ai_enabled: e.target.checked })} />Use an AI model to understand questions</label>
        </div>
        <p className="text-sm text-slate-600">Off: Hackie answers from built-in rules. On: an AI model understands free-form questions and picks the same read-only lookups, so it still cannot see more than the person can or change anything. If the AI service is unreachable, Hackie falls back to the rules automatically.</p>
        <p className="rounded-md border border-amber-300 bg-amber-50 p-2 text-xs text-amber-900" role="note">With a cloud service, each question and the booking details it looks up are sent to that service. Use an OpenAI-compatible server inside your network if that is not allowed. The server running Hackeduler must be able to reach the address.</p>
        <div className="grid gap-3 md:grid-cols-2">
          <Field label="Provider" htmlFor="ai-prov"><select id="ai-prov" className="input" value={f.provider} onChange={(e) => setF({ ...f, provider: e.target.value as 'anthropic' | 'openai' })}>
            <option value="anthropic">Claude (Anthropic API)</option><option value="openai">OpenAI-compatible server (for example one inside your network)</option></select></Field>
          <Field label={openai ? 'Server address *' : 'Server address'} htmlFor="ai-url" hint={openai ? 'Including the version path, for example http://llm.internal:8000/v1' : `Leave empty to use ${c.default_urls.anthropic}`}>
            <input id="ai-url" className="input" placeholder={openai ? 'http://llm.internal:8000/v1' : c.default_urls.anthropic} value={f.base_url} onChange={(e) => setF({ ...f, base_url: e.target.value })} /></Field>
          <Field label="Model name *" htmlFor="ai-model" hint="As the provider names it, for example claude-sonnet-4-5"><input id="ai-model" className="input" value={f.model} onChange={(e) => setF({ ...f, model: e.target.value })} /></Field>
          <Field label="API key" htmlFor="ai-key" hint={c.has_key ? `A key is saved (ends ${c.key_hint}). Type a new one to replace it. It is stored encrypted and never shown.` : 'Stored encrypted. It is never shown again.'}>
            <input id="ai-key" className="input" type="password" autoComplete="new-password" placeholder={c.has_key ? '•••••••• saved' : ''} value={f.api_key} onChange={(e) => setF({ ...f, api_key: e.target.value })} /></Field>
          <Field label="AI questions per person per day" htmlFor="ai-lim" hint="0 = no limit. Beyond it Hackie answers from the rules."><input id="ai-lim" type="number" min={0} max={1000} className="input" value={f.daily_limit} onChange={(e) => setF({ ...f, daily_limit: Number(e.target.value) })} /></Field>
          <Field label="Wait for the AI service (seconds)" htmlFor="ai-to"><input id="ai-to" type="number" min={5} max={120} className="input" value={f.timeout_seconds} onChange={(e) => setF({ ...f, timeout_seconds: Number(e.target.value) })} /></Field>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="text-xs text-slate-600" aria-live="polite">
            {c.last_test_at ? <><Pill className={c.last_test_ok ? 'bg-green-100 text-green-800' : 'bg-red-100 text-red-800'}>{c.last_test_ok ? 'Test passed' : 'Test failed'}</Pill> {fmtDateTime(c.last_test_at)} · {c.last_test_message}</> : 'Save, then press Test connection.'}
          </div>
          <div className="flex gap-2">
            {c.has_key && <button className="btn-ghost" disabled={busy} onClick={() => run(() => put('/api/admin/assistant', { clear_key: true }), 'API key removed; AI switched off')}>Remove key</button>}
            <button className="btn-secondary" disabled={busy} onClick={test}>Test connection</button>
            <button className="btn-primary" disabled={busy} onClick={save}>Save AI settings</button>
          </div>
        </div>
      </section>
    </>
  )
}
