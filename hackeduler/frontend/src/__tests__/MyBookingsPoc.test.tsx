import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { vi } from 'vitest'

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }))
vi.mock('../api/client', async (orig) => ({ ...(await orig<typeof import('../api/client')>()), ...api, validationMessage: (e: any) => String(e?.message ?? e) }))
vi.mock('../lib/toast', () => ({ useToast: () => vi.fn() }))
vi.mock('../lib/auth', () => ({ useAuth: () => ({ user: { id: 'u1', name: 'Me', role: 'requester', product_name: 'Pay', products: [{}] } }) }))

import MyBookings from '../pages/requester/MyBookings'

const base = { application_version: '1', status: 'approved', requires_resource: true, report_shared: false, report_type: null, submitted_at: '2026-11-20T06:41:00Z', implementation_name: 'Web', activity_name: 'VAPT', pci_dss_scope: false, start_date: null, end_date: null, poc_name: 'P', poc_email: 'me@x.com' }

describe('My bookings: POC', () => {
  it('shows my role and who requested', async () => {
    api.get.mockReset()
    api.get.mockImplementation((u: string) => Promise.resolve(u.startsWith('/api/bookings/mine') ? [
      { ...base, id: 'a1', application_name: 'MineApp', is_mine: true, is_poc: false, requester_name: 'Me' },
      { ...base, id: 'b2', application_name: 'PocApp', is_mine: false, is_poc: true, requester_name: 'Anita Rao' },
    ] : {}))
    render(<MemoryRouter><MyBookings /></MemoryRouter>)
    expect(await screen.findByText('PocApp')).toBeTruthy()
    expect(screen.getByText('Anita Rao')).toBeTruthy()
    expect(screen.getAllByText('POC').length).toBeGreaterThan(0)
    expect(screen.getAllByText('Requester').length).toBeGreaterThan(0)
  })
})
