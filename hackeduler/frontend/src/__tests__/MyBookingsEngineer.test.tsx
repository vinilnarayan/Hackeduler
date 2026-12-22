import { fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { vi } from 'vitest'

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }))
vi.mock('../api/client', async (orig) => ({ ...(await orig<typeof import('../api/client')>()), ...api, validationMessage: (e: any) => String(e?.message ?? e) }))
vi.mock('../lib/toast', () => ({ useToast: () => vi.fn() }))
vi.mock('../lib/auth', () => ({ useAuth: () => ({ user: { id: 'u1', name: 'Me', role: 'requester' } }) }))

import MyBookings from '../pages/requester/MyBookings'

const base = { application_version: '1', requires_resource: true, report_shared: false, report_type: null, submitted_at: '2026-11-20T06:41:00Z', implementation_name: 'Web', activity_name: 'VAPT', pci_dss_scope: false, poc_name: 'P', poc_email: 'p@x.com', is_mine: true, is_poc: false, requester_name: 'Me' }

describe('My bookings: engineer names', () => {
  it('shows the name unless pending, and greys a cancelled booking', async () => {
    api.get.mockReset()
    api.get.mockImplementation((u: string) => Promise.resolve(u.startsWith('/api/bookings/mine') ? [
      { ...base, id: 'a1', application_name: 'AppA', status: 'approved', resource_display_name: 'Resource 01', resource_names: ['Arjun Menon'], start_date: '2026-12-08', end_date: '2026-12-10' },
      { ...base, id: 'b2', application_name: 'AppB', status: 'pending_approval', resource_display_name: 'Resource 02', resource_names: [], start_date: '2026-12-11', end_date: '2026-12-12' },
      { ...base, id: 'c3', application_name: 'AppC', status: 'cancelled', resource_display_name: 'Resource 03', resource_names: ['Priya Nair'], start_date: '2026-12-01', end_date: '2026-12-02' },
    ] : {}))
    render(<MemoryRouter><MyBookings /></MemoryRouter>)
    expect(await screen.findByText('Arjun Menon')).toBeTruthy()
    expect(screen.getByText('Resource 02')).toBeTruthy()
    expect(screen.queryByText('Resource 01')).toBeNull()
    fireEvent.click(screen.getByRole('tab', { name: /Cancelled \/ Rejected \/ Expired/ }))
    expect(screen.getByText('Priya Nair').className).toContain('text-slate-400')
  })
})
