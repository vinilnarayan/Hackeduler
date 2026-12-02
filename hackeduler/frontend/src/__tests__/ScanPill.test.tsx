import { render, screen, fireEvent } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { vi } from 'vitest'

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }))
vi.mock('../api/client', async (orig) => ({ ...(await orig<typeof import('../api/client')>()), ...api, validationMessage: (e: any) => String(e?.message ?? e) }))
vi.mock('../lib/toast', () => ({ useToast: () => vi.fn() }))
vi.mock('../lib/auth', () => ({ useAuth: () => ({ user: { id: 'u1', name: 'Admin', role: 'admin' } }) }))

import { ScanPill } from '../components/ui'
import AdminBookings from '../pages/admin/Bookings'

describe('ScanPill', () => {
  it('shows the three states', () => {
    const { rerender } = render(<ScanPill value={true} />)
    expect(screen.getByText('Suitable to scan')).toBeTruthy()
    rerender(<ScanPill value={false} />)
    expect(screen.getByText('Not suitable')).toBeTruthy()
    rerender(<ScanPill value={null} />)
    expect(screen.getByText('Not decided')).toBeTruthy()
  })
})

describe('Admin bookings: scan filter', () => {
  it('sends the scan filter and shows the pill', async () => {
    api.get.mockReset()
    api.get.mockImplementation((u: string) => Promise.resolve(u.startsWith('/api/admin/bookings') ? { total: 1, items: [{ id: 'b1', application_name: 'App', application_version: '1', status: 'approved', activity_name: 'Web', suitable_to_scan: false, resources: [] }] } : []))
    render(<MemoryRouter><AdminBookings /></MemoryRouter>)
    expect(await screen.findByText('Not suitable')).toBeTruthy()
    fireEvent.change(screen.getByLabelText('Scan suitability'), { target: { value: 'yes' } })
    await vi.waitFor(() => expect(api.get.mock.calls.some((c) => String(c[0]).includes('scan=yes'))).toBe(true))
  })
})
