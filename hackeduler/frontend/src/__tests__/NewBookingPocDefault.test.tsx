import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { vi } from 'vitest'

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }))
const auth = vi.hoisted(() => ({ user: { id: 'u1', full_name: 'Vinil Narayan', email: 'vinil.narayan@ibsplc.com', role: 'requester' } as any }))
vi.mock('../api/client', () => ({ ...api, ApiError: class extends Error {}, validationMessage: (e: any) => String(e?.message ?? e) }))
vi.mock('../lib/toast', () => ({ useToast: () => vi.fn() }))
vi.mock('../lib/auth', () => ({ useAuth: () => ({ user: auth.user }) }))

import NewBooking from '../pages/requester/NewBooking'

const setup = () => { api.get.mockImplementation(() => Promise.resolve([])); return render(<MemoryRouter><NewBooking /></MemoryRouter>) }
const pn = () => screen.findByLabelText(/^POC name/) as Promise<HTMLInputElement>
const pe = () => screen.findByLabelText(/^POC email/) as Promise<HTMLInputElement>

describe('New booking: POC defaults to the logged-in user', () => {
  beforeEach(() => { api.get.mockReset(); auth.user = { id: 'u1', full_name: 'Vinil Narayan', email: 'vinil.narayan@ibsplc.com', role: 'requester' } })

  it('fills POC name and email from the account, and they stay editable', async () => {
    setup()
    expect((await pn()).value).toBe('Vinil Narayan')
    expect((await pe()).value).toBe('vinil.narayan@ibsplc.com')
    fireEvent.change(await pe(), { target: { value: 'vinil.narayan@ibsplc.com, ops@ibsplc.com' } })
    expect((await pe()).value).toBe('vinil.narayan@ibsplc.com, ops@ibsplc.com')
    fireEvent.change(await pn(), { target: { value: 'Ops Team' } })
    expect((await pn()).value).toBe('Ops Team')
    expect(screen.getByText(/Filled from your account/)).toBeTruthy()
  })

  it('does not refill a field the requester cleared', async () => {
    setup()
    fireEvent.change(await pn(), { target: { value: '' } })
    await waitFor(() => expect(screen.getByLabelText<HTMLInputElement>(/^POC name/).value).toBe(''))
    fireEvent.change(await pe(), { target: { value: 'x@y.com' } })
    expect(screen.getByLabelText<HTMLInputElement>(/^POC name/).value).toBe('')
  })

  it('fills only the email when the account has no full name', async () => {
    auth.user = { id: 'u2', full_name: '', email: 'a@b.com', role: 'requester' }
    setup()
    expect((await pe()).value).toBe('a@b.com')
    expect((await pn()).value).toBe('')
  })
})
