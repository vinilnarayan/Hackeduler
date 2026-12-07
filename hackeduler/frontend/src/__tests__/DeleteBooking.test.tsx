import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { vi } from 'vitest'

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }))
vi.mock('../api/client', async (orig) => ({ ...(await orig<typeof import('../api/client')>()), ...api, validationMessage: (e: any) => String(e?.message ?? e) }))
vi.mock('../lib/toast', () => ({ useToast: () => vi.fn() }))
vi.mock('../lib/auth', () => ({ useAuth: () => ({ user: { id: 'u1', name: 'Admin', role: 'admin' } }) }))

import AdminBookings from '../pages/admin/Bookings'
import { ConfirmDialog } from '../components/ConfirmDialog'

const row = (id: string, extra = {}) => ({ id, application_name: 'App ' + id, application_version: '1', status: 'approved', activity_name: 'Web PT', start_date: '2026-11-24', end_date: '2026-11-28', requester_name: 'Vinil', requester_email: 'v@x.com', resource_code: 'R01', engineer_name: 'Asha', extra_resources: [], submitted_at: '2026-11-20T06:41:00Z', ...extra })

describe('Admin bookings: deleted bookings', () => {
  it('asks the API for deleted bookings only when ticked, and greys them with a Deleted badge', async () => {
    api.get.mockReset()
    api.get.mockImplementation((u: string) => Promise.resolve(u.startsWith('/api/admin/bookings') ? { total: 2, items: [row('live-0001'), row('gone-0002', { deleted_at: '2026-12-07T15:00:00Z', deleted_by_name: 'Admin', deleted_reason: 'test' })] } : []))
    render(<MemoryRouter><AdminBookings /></MemoryRouter>)
    await screen.findByText('App live-0001')
    expect(api.get.mock.calls.some((c) => String(c[0]).includes('include_deleted'))).toBe(false)
    expect(screen.getByText('Deleted')).toBeTruthy()
    fireEvent.click(screen.getByLabelText('Show deleted bookings'))
    await waitFor(() => expect(api.get.mock.calls.some((c) => String(c[0]).includes('include_deleted=true'))).toBe(true))
  })
})

describe('ConfirmDialog typeToConfirm', () => {
  it('keeps the button disabled until the word is typed and a reason is given', () => {
    const onConfirm = vi.fn()
    render(<ConfirmDialog open title="Delete booking?" message="m" confirmLabel="Delete it" requireReason typeToConfirm="DELETE" onConfirm={onConfirm} onClose={() => undefined} />)
    const btn = screen.getByRole('button', { name: 'Delete it' }) as HTMLButtonElement
    fireEvent.change(document.getElementById('confirm-reason')!, { target: { value: 'oops' } })
    expect(btn.disabled).toBe(true)
    fireEvent.change(document.getElementById('confirm-typed')!, { target: { value: 'delete' } })
    expect(btn.disabled).toBe(true)
    fireEvent.change(document.getElementById('confirm-typed')!, { target: { value: 'DELETE' } })
    expect(btn.disabled).toBe(false)
    fireEvent.click(btn)
    expect(onConfirm).toHaveBeenCalledWith('oops')
  })
})
