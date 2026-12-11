import { useEffect, useRef, useState } from 'react'
import { Bot, MessageCircle, RotateCcw, Send, Sparkles, X } from 'lucide-react'
import { get, post, validationMessage } from '../api/client'

interface Status { name: string; enabled: boolean; mode: 'ai' | 'rules'; role: string; suggestions: string[]; greeting: string }
interface Table { columns: string[]; rows: (string | number)[][] }
interface Reply { text: string; table: Table | null; sources: string[]; mode: 'ai' | 'rules'; note: string | null; suggestions: string[]; context: Record<string, unknown> | null }
interface Msg { id: number; from: 'user' | 'bot'; text: string; table?: Table | null; sources?: string[]; note?: string | null; chips?: string[]; ai?: boolean }

let seq = 0

/** Hackie: the read-only chat assistant. Shown to every signed-in user once an administrator has switched it on. */
export function Hackie() {
  const [st, setSt] = useState<Status | null>(null)
  const [open, setOpen] = useState(false)
  const [msgs, setMsgs] = useState<Msg[]>([])
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const ctx = useRef<Record<string, unknown> | null>(null)
  const end = useRef<HTMLDivElement>(null)
  const input = useRef<HTMLInputElement>(null)

  useEffect(() => { Promise.resolve(get<Status>('/api/assistant/status')).then((s) => setSt(s && typeof s === 'object' ? s : null)).catch(() => undefined) }, [])
  useEffect(() => { end.current?.scrollIntoView?.({ block: 'end' }) }, [msgs, busy, open])
  useEffect(() => { if (open) input.current?.focus() }, [open])
  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false) }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [open])

  if (!st?.enabled) return null

  const reset = () => { setMsgs([]); ctx.current = null; setText('') }
  const send = async (q: string) => {
    const message = q.trim()
    if (!message || busy) return
    const history = msgs.slice(-6).map((m) => ({ role: m.from === 'user' ? 'user' : 'assistant', text: m.text.slice(0, 800) }))
    setMsgs((m) => [...m, { id: ++seq, from: 'user', text: message }])
    setText(''); setBusy(true)
    try {
      const r = await post<Reply>('/api/assistant/ask', { message, history, context: ctx.current })
      ctx.current = r.context
      setSt((s) => (s ? { ...s, mode: r.mode } : s))
      setMsgs((m) => [...m, { id: ++seq, from: 'bot', text: r.text, table: r.table, sources: r.sources, note: r.note, chips: r.suggestions, ai: r.mode === 'ai' }])
    } catch (e) {
      setMsgs((m) => [...m, { id: ++seq, from: 'bot', text: validationMessage(e) || 'Sorry, something went wrong. Please try again.' }])
    } finally { setBusy(false) }
  }

  return (
    <>
      {!open && (
        <button type="button" onClick={() => setOpen(true)} aria-label={`Ask ${st.name}`} title={`Ask ${st.name}`}
          className="fixed right-4 bottom-4 z-[70] flex items-center gap-2 rounded-full bg-accent px-4 py-3 text-sm font-semibold text-accent-on shadow-lg hover:bg-accent-hover focus:outline-none focus-visible:ring-2 focus-visible:ring-offset-2">
          <MessageCircle className="h-5 w-5" aria-hidden /><span className="hidden sm:inline">Ask {st.name}</span>
        </button>
      )}
      {open && (
        <div role="dialog" aria-label={`${st.name} assistant`} className="fixed right-0 bottom-0 z-[70] flex h-[min(40rem,100dvh)] w-full flex-col overflow-hidden border border-slate-300 bg-surface shadow-2xl sm:right-4 sm:bottom-4 sm:w-[30rem] sm:rounded-xl">
          <div className="flex items-center gap-2 bg-slate-900 px-3 py-2.5 text-white">
            <span className="grid h-8 w-8 place-items-center rounded-full bg-accent font-bold text-accent-on" aria-hidden>H</span>
            <div className="min-w-0 flex-1"><div className="text-sm font-semibold">{st.name}</div><div className="truncate text-[11px] opacity-80">Ask about your bookings, reports and holidays</div></div>
            <span className="rounded-full bg-white/15 px-2 py-0.5 text-[10.5px]" title="Hackie only reads data. It cannot create, change or delete anything.">Read-only</span>
            {st.mode === 'ai' && <span className="flex items-center gap-1 rounded-full bg-violet-500/40 px-2 py-0.5 text-[10.5px]" title="Questions are understood by an AI model."><Sparkles className="h-3 w-3" aria-hidden />AI</span>}
            <button type="button" className="rounded p-1 hover:bg-white/15" aria-label="New chat" title="New chat" onClick={reset}><RotateCcw className="h-4 w-4" /></button>
            <button type="button" className="rounded p-1 hover:bg-white/15" aria-label="Close chat" onClick={() => setOpen(false)}><X className="h-4 w-4" /></button>
          </div>
          <div className="flex-1 space-y-3 overflow-y-auto bg-slate-50 p-3 text-sm" aria-live="polite">
            <div className="max-w-[92%] rounded-xl rounded-bl-sm border border-slate-200 bg-surface px-3 py-2"><Bot className="mr-1 inline h-4 w-4 text-accent-700" aria-hidden />{st.greeting}</div>
            {!msgs.length && <Chips items={st.suggestions} onPick={send} />}
            {msgs.map((m) => m.from === 'user'
              ? <div key={m.id} className="ml-auto w-fit max-w-[80%] rounded-xl rounded-br-sm bg-slate-900 px-3 py-2 break-words text-white">{m.text}</div>
              : (
                <div key={m.id} className="max-w-[94%]">
                  <div className="rounded-xl rounded-bl-sm border border-slate-200 bg-surface px-3 py-2">
                    <div className="whitespace-pre-line break-words">{m.text}</div>
                    {m.table && m.table.rows.length > 0 && (
                      <div className="mt-2 overflow-x-auto"><table className="min-w-full text-[11.5px]"><thead><tr>{m.table.columns.map((c) => <th key={c} className="bg-slate-100 px-1.5 py-1 text-left text-[10.5px] font-semibold text-slate-600 uppercase">{c}</th>)}</tr></thead>
                        <tbody>{m.table.rows.map((r, i) => <tr key={i} className="border-t border-slate-100">{r.map((v, j) => <td key={j} className={`px-1.5 py-1 align-top ${j > 1 ? 'whitespace-nowrap' : ''}`}>{v}</td>)}</tr>)}</tbody></table></div>
                    )}
                    {m.sources && m.sources.length > 0 && <div className="mt-1.5 flex flex-wrap items-center gap-1 text-[10.5px] text-slate-500">From:{m.sources.map((s) => <span key={s} className="rounded bg-indigo-50 px-1.5 py-0.5 text-indigo-800">{s}</span>)}</div>}
                    {m.note && <div className="mt-1.5 text-[11px] text-amber-700">{m.note}</div>}
                  </div>
                  {m.chips && m.chips.length > 0 && <div className="mt-2"><Chips items={m.chips} onPick={send} /></div>}
                </div>
              ))}
            {busy && <div className="w-fit rounded-xl border border-slate-200 bg-surface px-3 py-2 text-slate-500" role="status">{st.name} is looking that up…</div>}
            <div ref={end} />
          </div>
          {msgs.length > 0 && <div className="border-t border-slate-200 bg-slate-50 px-3 pt-2"><Chips items={st.suggestions.slice(0, 3)} onPick={send} small /></div>}
          <form className="flex gap-2 border-t border-slate-200 bg-surface p-2.5" onSubmit={(e) => { e.preventDefault(); send(text) }}>
            <label className="sr-only" htmlFor="hackie-input">Your question</label>
            <input id="hackie-input" ref={input} className="input flex-1" placeholder="Ask about your bookings…" value={text} maxLength={500} autoComplete="off" onChange={(e) => setText(e.target.value)} />
            <button type="submit" className="btn-primary" disabled={busy || !text.trim()} aria-label="Send"><Send className="h-4 w-4" /></button>
          </form>
          <div className="bg-surface px-3 pb-2 text-center text-[10.5px] text-slate-500">Answers come from Hackeduler data. Check important details in the booking.</div>
        </div>
      )}
    </>
  )
}

function Chips({ items, onPick, small }: { items: string[]; onPick: (q: string) => void; small?: boolean }) {
  return <div className="flex flex-wrap gap-1.5">{items.map((s) => <button key={s} type="button" onClick={() => onPick(s)} className={`rounded-full border border-slate-300 bg-surface text-slate-700 hover:bg-slate-100 ${small ? 'px-2 py-0.5 text-[11px]' : 'px-2.5 py-1 text-xs'}`}>{s}</button>)}</div>
}
