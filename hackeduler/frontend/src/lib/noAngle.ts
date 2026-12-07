/** Text fields (textareas and text-like inputs, not passwords) do not accept the < and > characters: typing or pasting
 *  them is blocked. The server rejects them too. Put data-allow-angle on a field that really needs them. */
const BAD = /[<>]/g
let note: HTMLDivElement | null = null
let timer: number | undefined

function hint() {
  if (!note) {
    note = document.createElement('div')
    note.setAttribute('role', 'status')
    note.className = 'fixed bottom-4 left-1/2 z-[70] -translate-x-1/2 rounded-md bg-red-600 px-3 py-1.5 text-xs font-medium text-white shadow-lg'
    note.textContent = 'The < and > characters are not allowed.'
    document.body.appendChild(note)
  }
  note.hidden = false
  window.clearTimeout(timer)
  timer = window.setTimeout(() => { if (note) note.hidden = true }, 2500)
}

const TEXT_TYPES = new Set(['text', 'search', 'email', 'url', 'tel', ''])
const target = (e: Event) => {
  const t = e.target
  if (t instanceof HTMLTextAreaElement) return t.hasAttribute('data-allow-angle') ? null : t
  if (t instanceof HTMLInputElement && TEXT_TYPES.has((t.getAttribute('type') ?? '').toLowerCase()) && !t.hasAttribute('data-allow-angle')) return t
  return null
}

export function installNoAngle(): () => void {
  const onBefore = (e: Event) => {
    const ev = e as InputEvent
    if (target(ev) && typeof ev.data === 'string' && /[<>]/.test(ev.data)) { ev.preventDefault(); hint() }
  }
  const onPaste = (e: Event) => {
    const t = target(e)
    const text = (e as ClipboardEvent).clipboardData?.getData('text') ?? ''
    if (!t || !/[<>]/.test(text)) return
    e.preventDefault()
    t.focus()
    document.execCommand('insertText', false, text.replace(BAD, ''))
    hint()
  }
  document.addEventListener('beforeinput', onBefore, true)
  document.addEventListener('paste', onPaste, true)
  return () => { document.removeEventListener('beforeinput', onBefore, true); document.removeEventListener('paste', onPaste, true) }
}
