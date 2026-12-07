import { render, waitFor } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import EmailPreview from '../components/EmailPreview'

const HTML = `<!doctype html><html><head><style>@media only screen and (max-width:480px){.bd{padding:16px!important}}</style></head>
<body style="margin:0;background:#f1f5f9"><table width="600"><tr><td class="bd" style="padding:24px;color:#1e293b" onclick="alert(1)">Hello <b>Vinil</b>
<script>alert(1)</script><a href="javascript:alert(1)" style="color:red">bad</a><a href="https://x.test/b">ok</a><img src="javascript:alert(1)" onerror="alert(1)"></td></tr></table>
<iframe src="https://evil.test"></iframe><form action="https://evil.test"><input name="x"></form></body></html>`

describe('EmailPreview', () => {
  it('renders the email in a shadow root with styles, and strips anything active', async () => {
    const { getByTestId, container } = render(<EmailPreview html={HTML} />)
    const root = getByTestId('email-preview-frame').shadowRoot!
    await waitFor(() => expect(root.querySelector('table')).not.toBeNull())
    expect(container.querySelector('iframe')).toBeNull()
    const td = root.querySelector('td')!
    expect(td.style.color).toBe('rgb(30, 41, 59)')                       // style="" applied through the style object model
    expect(td.hasAttribute('style')).toBe(true)                        // (CSSOM serialises it back; no markup was parsed from a string)
    expect(td.hasAttribute('onclick')).toBe(false)
    const html = root.innerHTML
    expect(html).not.toMatch(/<script|<iframe|<form|<input|onerror|javascript:/i)
    const links = Array.from(root.querySelectorAll('a'))
    expect(links.find((a) => a.getAttribute('href') === 'https://x.test/b')?.getAttribute('rel')).toContain('noopener')
    expect(links.some((a) => a.hasAttribute('href') && /javascript/i.test(a.getAttribute('href')!))).toBe(false)
  })
  it('uses a 360px frame in phone mode and re-renders when the html changes', async () => {
    const { getByTestId, rerender } = render(<EmailPreview html="<p>One</p>" phone />)
    expect(getByTestId('email-preview-frame').style.width).toBe('360px')
    rerender(<EmailPreview html="<p>Two</p>" phone />)
    await waitFor(() => expect(getByTestId('email-preview-frame').shadowRoot!.textContent).toContain('Two'))
  })
})
