import { useEffect, useRef } from 'react'

/**
 * Shows an email's HTML inside the page, in an isolated shadow root, without any inline-style allowance in the
 * Content-Security-Policy. The HTML is parsed inertly, rebuilt element by element from an allow-list (no scripts, no
 * event handlers, no forms/frames), and every style="..." is applied through the style object model (el.style.cssText),
 * which CSP permits. The email's own <style> rules are adopted as a constructed stylesheet (also allowed).
 */
const ALLOWED_TAGS = new Set(['a', 'b', 'strong', 'i', 'em', 'u', 'br', 'hr', 'p', 'div', 'span', 'ul', 'ol', 'li', 'h1', 'h2', 'h3', 'h4',
  'table', 'thead', 'tbody', 'tfoot', 'tr', 'td', 'th', 'img', 'pre', 'code', 'blockquote', 'small', 'sup', 'sub', 'center', 'font'])
const ALLOWED_ATTRS = new Set(['class', 'href', 'src', 'alt', 'width', 'height', 'align', 'valign', 'colspan', 'rowspan', 'cellpadding', 'cellspacing',
  'border', 'bgcolor', 'role', 'title', 'color', 'face', 'size'])
const SAFE_URL = /^(https?:|mailto:|tel:|cid:|\/|#)/i

function copyNode(src: Node, into: Node) {
  src.childNodes.forEach((n) => {
    if (n.nodeType === Node.TEXT_NODE) { into.appendChild(document.createTextNode(n.textContent ?? '')); return }
    if (n.nodeType !== Node.ELEMENT_NODE) return
    const el = n as Element
    const tag = el.tagName.toLowerCase()
    if (!ALLOWED_TAGS.has(tag)) { copyNode(el, into); return }   // unknown wrapper: keep its text/children, drop the tag (scripts have no text children kept below)
    const out = document.createElement(tag)
    for (const a of Array.from(el.attributes)) {
      const name = a.name.toLowerCase()
      if (name === 'data-pv-style') { try { (out as HTMLElement).style.cssText = a.value } catch { /* ignore */ } continue }
      if (name === 'style') { try { (out as HTMLElement).style.cssText = a.value } catch { /* ignore */ } continue }
      if (!ALLOWED_ATTRS.has(name)) continue
      if ((name === 'href' || name === 'src') && !SAFE_URL.test(a.value.trim())) continue
      out.setAttribute(name, a.value)
    }
    if (tag === 'a') { out.setAttribute('target', '_blank'); out.setAttribute('rel', 'noopener noreferrer') }
    copyNode(el, out)
    into.appendChild(out)
  })
}

/** Phone mode: the real device applies @media (max-width) rules, a desktop browser does not, so apply them directly. */
function forPhone(css: string) {
  return css.replace(/@media[^{]*\{((?:[^{}]*\{[^{}]*\})*)\s*\}/g, '$1')
}

export function renderEmailInto(root: ShadowRoot | HTMLElement, html: string, phone: boolean) {
  // Parsing markup that contains style="..." makes the browser log a CSP violation for the inert copy, so the attribute
  // is renamed first and applied below through the style object model.
  // <style> blocks are lifted out for the same reason and adopted as a constructed stylesheet further down.
  const blocks: string[] = []
  const noStyleBlocks = html.replace(/<style[^>]*>([\s\S]*?)<\/style\s*>/gi, (_m, c: string) => { blocks.push(c); return '' })
  const doc = new DOMParser().parseFromString(noStyleBlocks.replace(/(<[a-z][^>]*?\s)style(\s*=)/gi, '$1data-pv-style$2'), 'text/html')
  const wrap = document.createElement('div')
  wrap.className = 'pv-root'
  const bodyStyle = doc.body.getAttribute('data-pv-style')
  if (bodyStyle) { try { wrap.style.cssText = bodyStyle } catch { /* ignore */ } }
  copyNode(doc.body, wrap)
  let css = blocks.join('\n')
  if (phone) css = forPhone(css)
  css = css.replace(/(^|[\s,}{])body\b/g, '$1.pv-root')
  root.replaceChildren(wrap)
  try {
    const sheet = new CSSStyleSheet()
    sheet.replaceSync(`.pv-root{display:block;font-family:Segoe UI,Arial,Helvetica,sans-serif}.pv-root img{max-width:100%}${css}`)
    ;(root as ShadowRoot).adoptedStyleSheets = [sheet]
  } catch { /* constructed stylesheets not supported: the inline styles above still apply */ }
}

export default function EmailPreview({ html, phone = false, className = '', title = 'Email preview' }: { html: string; phone?: boolean; className?: string; title?: string }) {
  const host = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const h = host.current
    if (!h) return
    const root = h.shadowRoot ?? h.attachShadow({ mode: 'open' })
    renderEmailInto(root, html, phone)
    const stop = (e: Event) => { if ((e.target as Element | null)?.closest?.('a')) e.preventDefault() }   // preview links never navigate away
    root.addEventListener('click', stop)
    return () => root.removeEventListener('click', stop)
  }, [html, phone])
  return <div ref={host} role="document" aria-label={title} data-testid="email-preview-frame" className={`overflow-auto ${className}`} style={{ width: phone ? 360 : '100%', maxWidth: '100%' }} />
}
