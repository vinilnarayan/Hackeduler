import { fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { vi } from 'vitest'

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }))
vi.mock('../api/client', async (orig) => ({ ...(await orig<typeof import('../api/client')>()), ...api, validationMessage: (e: any) => String(e?.message ?? e) }))
vi.mock('../lib/toast', () => ({ useToast: () => vi.fn() }))
vi.mock('../lib/auth', () => ({ useAuth: () => ({ user: { id: 'u1', name: 'Admin', role: 'admin' } }) }))

import AdminBookings from '../pages/admin/Bookings'

const item = (o: any = {}) => ({ id: 'b1', application_name: 'App', application_version: '1', status: 'approved', requires_resource: true, extra_resources: [], pci_dss_scope: false,
  activity_name: 'PT', start_date: '2027-03-01', end_date: '2027-03-02', poc_name: 'P', poc_email: 'p@x.com', requester_name: 'R', submitted_at: '2027-02-01T00:00:00Z',
  report_shared: false, concluded_at: null, concluded_note: null, ...o })
const reply = (items: any[]) => ({ total: items.length, items, summary: { total: items.length, pci: 0, non_pci: items.length, report_shared: 0, report_not_shared: items.length }, tab_counts: { open: 5, completed: 12, closed: 3 } })
const lastUrl = () => api.get.mock.calls.map((c) => c[0] as string).filter((u) => u.startsWith('/api/admin/bookings')).pop()!

describe('Admin bookings: tabs, default sort, concluded', () => {
  beforeEach(() => { api.get.mockReset(); api.get.mockImplementation((u: string) => Promise.resolve(u.startsWith('/api/admin/bookings') ? reply([item({ concluded_at: '2027-03-03T00:00:00Z', concluded_note: 'Waiting' })]) : [])) })

  it('opens on Upcoming / In progress sorted by dates ascending, with counts on three tabs', async () => {
    render(<MemoryRouter><AdminBookings /></MemoryRouter>)
    await screen.findByText('Concluded – not completed')
    expect(lastUrl()).toMatch(/tab=open/); expect(lastUrl()).toMatch(/sort_by=dates/); expect(lastUrl()).toMatch(/sort_dir=asc/)
    expect(screen.getByRole('tab', { name: /Upcoming \/ In progress\s*\(5\)/ })).toBeTruthy()
    expect(screen.getByRole('tab', { name: /Completed\s*\(12\)/ })).toBeTruthy()
    expect(screen.getByRole('tab', { name: /Cancelled \/ Rejected \/ Expired\s*\(3\)/ })).toBeTruthy()
  })

  it('the tabs ask for their own tab; the Status filter lists every status and jumps to its tab', async () => {
    render(<MemoryRouter><AdminBookings /></MemoryRouter>)
    await screen.findByText('Concluded – not completed')
    const statusOpts = () => Array.from((screen.getByLabelText('Status') as HTMLSelectElement).options).map((o) => o.value).sort()
    expect(statusOpts()).toEqual(['', 'approved', 'cancelled', 'completed', 'expired', 'pending_approval', 'rejected'])
    fireEvent.click(screen.getByRole('tab', { name: /Cancelled/ }))
    await vi.waitFor(() => expect(lastUrl()).toMatch(/tab=closed/))
    fireEvent.click(screen.getByRole('tab', { name: /^Completed/ }))
    await vi.waitFor(() => expect(lastUrl()).toMatch(/tab=completed/))
    fireEvent.change(screen.getByLabelText('Status'), { target: { value: 'cancelled' } })
    await vi.waitFor(() => expect(lastUrl()).toMatch(/tab=closed/))
    expect(lastUrl()).toMatch(/status=cancelled/)
  })

  it('shows the tabs after the search criteria and before the table', async () => {
    render(<MemoryRouter><AdminBookings /></MemoryRouter>)
    await screen.findByText('Concluded – not completed')
    const pos = (n: Node, m: Node) => n.compareDocumentPosition(m) & Node.DOCUMENT_POSITION_FOLLOWING
    expect(pos(screen.getByLabelText('Status'), screen.getByRole('tablist', { name: 'Booking tabs' }))).toBeTruthy()
    expect(pos(screen.getByRole('tablist', { name: 'Booking tabs' }), screen.getByRole('table'))).toBeTruthy()
  })

  it('a link with ?status=completed opens the Completed tab', async () => {
    render(<MemoryRouter initialEntries={['/admin/bookings?status=completed']}><AdminBookings /></MemoryRouter>)
    await screen.findByText('Concluded – not completed')
    expect(lastUrl()).toMatch(/tab=completed/)
  })
})
