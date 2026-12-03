import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { vi } from 'vitest'

const api = vi.hoisted(() => ({ get: vi.fn() }))
vi.mock('../api/client', async (orig) => ({ ...(await orig<typeof import('../api/client')>()), ...api, validationMessage: (e: any) => String(e?.message ?? e) }))
vi.mock('../lib/auth', () => ({ useAuth: () => ({ login: vi.fn() }) }))
vi.mock('../lib/theme', () => ({ useTheme: () => ({ style: 'A' }) }))
vi.mock('../components/ThemeMenu', () => ({ ThemeControls: () => <div>theme controls</div> }))

import Login from '../pages/Login'

const sso = (extra = {}) => ({ providers: [{ slug: 'ms', display_name: 'Sign in with Microsoft', provider_type: 'entra' }], local_login_mode: 'all', auto_redirect: false, ...extra })

describe('Login: password is the hidden backup', () => {
  beforeEach(() => { window.history.replaceState({}, '', '/login') })

  it('shows only SSO at first, the form after the small link, and back again', async () => {
    api.get.mockResolvedValue(sso())
    render(<Login />)
    expect(await screen.findByText('Sign in with Microsoft')).toBeTruthy()
    expect(screen.queryByLabelText('Email')).toBeNull()
    fireEvent.click(screen.getByText(/Use email & password/))
    expect(screen.getByLabelText('Email')).toBeTruthy()
    expect(screen.queryByText('Sign in with Microsoft', { selector: 'a *, a' })).toBeNull()
    fireEvent.click(screen.getByText(/Back to Sign in with Microsoft/))
    await waitFor(() => expect(screen.queryByLabelText('Email')).toBeNull())
  })

  it('?local=1 opens the form directly', async () => {
    window.history.replaceState({}, '', '/login?local=1')
    api.get.mockResolvedValue(sso())
    render(<Login />)
    expect(await screen.findByLabelText('Email')).toBeTruthy()
  })

  it('shows the form straight away when there is no SSO provider', async () => {
    api.get.mockResolvedValue(sso({ providers: [] }))
    render(<Login />)
    expect(await screen.findByLabelText('Email')).toBeTruthy()
  })
})
