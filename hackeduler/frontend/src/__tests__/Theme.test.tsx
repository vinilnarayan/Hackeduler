import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { vi } from 'vitest'

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), patch: vi.fn(), put: vi.fn(), del: vi.fn() }))
const auth = vi.hoisted(() => ({ user: null as any }))
vi.mock('../api/client', async (orig) => ({ ...(await orig<typeof import('../api/client')>()), ...api, validationMessage: (e: any) => String(e?.message ?? e) }))
vi.mock('../lib/toast', () => ({ useToast: () => vi.fn() }))
vi.mock('../lib/auth', () => ({ useAuth: () => ({ user: auth.user, logout: vi.fn(), login: vi.fn() }) }))

import { Layout } from '../components/Layout'
import { ThemeMenu } from '../components/ThemeMenu'
import { THEME_DEFAULTS_KEY, THEME_KEY, ThemeProvider } from '../lib/theme'
import Login from '../pages/Login'

const html = () => document.documentElement
const stored = () => JSON.parse(localStorage.getItem(THEME_KEY) || '{}')
const ADMIN = { id: 'a1', full_name: 'Ada Admin', email: 'ada@x.com', role: 'admin' }

function mount(ui = <ThemeMenu />) {
  return render(<MemoryRouter><ThemeProvider>{ui}</ThemeProvider></MemoryRouter>)
}

describe('Theme: style A/B and light/dark/system', () => {
  beforeEach(() => {
    Object.values(api).forEach((f) => f.mockReset())
    api.get.mockImplementation((u: string) => Promise.resolve(u === '/api/auth/ui-defaults' ? { style: 'A', mode: 'light' } : u.includes('sso/providers') ? { providers: [], local_login_mode: 'all', auto_redirect: false } : []))
    api.patch.mockResolvedValue({})
    localStorage.clear()
    html().removeAttribute('data-style'); html().removeAttribute('data-mode')
    auth.user = null
  })

  it('uses the organisation default when nobody has chosen', async () => {
    api.get.mockImplementation((u: string) => Promise.resolve(u === '/api/auth/ui-defaults' ? { style: 'B', mode: 'dark' } : []))
    mount()
    await waitFor(() => expect(html()).toHaveAttribute('data-style', 'b'))
    expect(html()).toHaveAttribute('data-mode', 'dark')
    expect(JSON.parse(localStorage.getItem(THEME_DEFAULTS_KEY) || '{}')).toEqual({ style: 'B', mode: 'dark' })
  })

  it('before sign-in a choice is kept in this browser only (no account call)', async () => {
    mount()
    fireEvent.click(screen.getByRole('button', { name: 'Appearance' }))
    fireEvent.click(screen.getByRole('radio', { name: /Style B/ }))
    fireEvent.click(screen.getByRole('radio', { name: /Dark/ }))
    await waitFor(() => expect(html()).toHaveAttribute('data-mode', 'dark'))
    expect(html()).toHaveAttribute('data-style', 'b')
    expect(stored()).toEqual({ style: 'B', mode: 'dark' })
    expect(api.patch).not.toHaveBeenCalled()
  })

  it('when signed in the choice is saved to the account as well', async () => {
    auth.user = ADMIN
    mount()
    fireEvent.click(screen.getByRole('button', { name: 'Appearance' }))
    fireEvent.click(screen.getByRole('radio', { name: /Style B/ }))
    await waitFor(() => expect(api.patch).toHaveBeenCalledWith('/api/auth/preferences', { ui_style: 'B' }))
    fireEvent.click(screen.getByRole('radio', { name: /System/ }))
    await waitFor(() => expect(api.patch).toHaveBeenCalledWith('/api/auth/preferences', { ui_mode: 'system' }))
  })

  it("a signed-in person's saved choice wins over this browser's", async () => {
    localStorage.setItem(THEME_KEY, JSON.stringify({ style: 'A', mode: 'light' }))
    auth.user = { ...ADMIN, ui_style: 'B', ui_mode: 'dark' }
    mount()
    await waitFor(() => expect(html()).toHaveAttribute('data-style', 'b'))
    expect(html()).toHaveAttribute('data-mode', 'dark')
    expect(stored()).toEqual({ style: 'B', mode: 'dark' })        // remembered for the next sign-in page
  })

  it('"system" follows the device setting', async () => {
    let listener: (() => void) | null = null
    const mq = { matches: true, addEventListener: (_: string, f: () => void) => { listener = f }, removeEventListener: vi.fn() }
    Object.defineProperty(window, 'matchMedia', { configurable: true, writable: true, value: () => mq })
    localStorage.setItem(THEME_KEY, JSON.stringify({ style: 'A', mode: 'system' }))
    mount()
    await waitFor(() => expect(html()).toHaveAttribute('data-mode', 'dark'))
    mq.matches = false
    act(() => listener?.())
    await waitFor(() => expect(html()).toHaveAttribute('data-mode', 'light'))
    delete (window as any).matchMedia
  })

  it('"Use default" clears the personal choice here and on the account', async () => {
    auth.user = ADMIN
    localStorage.setItem(THEME_KEY, JSON.stringify({ style: 'B', mode: 'dark' }))
    mount()
    fireEvent.click(screen.getByRole('button', { name: 'Appearance' }))
    fireEvent.click(screen.getByRole('button', { name: /Use default/ }))
    await waitFor(() => expect(api.patch).toHaveBeenCalledWith('/api/auth/preferences', { ui_style: null, ui_mode: null }))
    expect(localStorage.getItem(THEME_KEY)).toBeNull()
    await waitFor(() => expect(html()).toHaveAttribute('data-style', 'a'))     // back to the organisation default
  })

  it('the sign-in page offers both choices before anyone is signed in', async () => {
    mount(<Login />)
    fireEvent.click(await screen.findByRole('radio', { name: /Style B/ }))
    await waitFor(() => expect(html()).toHaveAttribute('data-style', 'b'))
    fireEvent.click(screen.getByRole('radio', { name: /Dark/ }))
    await waitFor(() => expect(html()).toHaveAttribute('data-mode', 'dark'))
    expect(screen.getByRole('button', { name: /Sign in with password/ })).toBeInTheDocument()
    expect(api.patch).not.toHaveBeenCalled()
  })

  it('style A has the sidebar; style B moves the menu to the top bar with drop-downs', async () => {
    auth.user = ADMIN
    localStorage.setItem(THEME_KEY, JSON.stringify({ style: 'A', mode: 'light' }))
    const a = mount(<Layout />)
    expect(screen.getAllByRole('link', { name: 'Audit Log' }).length).toBeGreaterThan(0)       // every page is listed in the sidebar
    a.unmount()
    localStorage.setItem(THEME_KEY, JSON.stringify({ style: 'B', mode: 'light' }))
    mount(<Layout />)
    await waitFor(() => expect(html()).toHaveAttribute('data-style', 'b'))
    expect(screen.queryByRole('link', { name: 'Audit Log' })).toBeNull()                       // inside the closed "Administration" menu
    fireEvent.click(screen.getByRole('button', { name: /Administration/ }))
    expect(screen.getByRole('menu', { name: 'Administration' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Audit Log' })).toHaveAttribute('href', '/admin/audit')
    fireEvent.keyDown(document, { key: 'Escape' })
    expect(screen.queryByRole('menu')).toBeNull()
    expect(screen.getByRole('link', { name: 'Anonymous Calendar' })).toBeInTheDocument()       // single pages are plain links
  })
})
