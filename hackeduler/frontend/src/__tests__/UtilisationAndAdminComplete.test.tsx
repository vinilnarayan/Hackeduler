import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { vi } from 'vitest'

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), patch: vi.fn() }))
vi.mock('../api/client', async (orig) => ({ ...(await orig<typeof import('../api/client')>()), ...api, validationMessage: (e: any) => String(e?.message ?? e) }))
vi.mock('../lib/toast', () => ({ useToast: () => vi.fn() }))
vi.mock('../lib/auth', () => ({ useAuth: () => ({ user: { id: 'u1', name: 'Admin', role: 'admin' } }) }))

import Dashboard from '../pages/admin/Dashboard'
import { AdminBookingModal } from '../components/AdminBookingModal'

const kpis = Object.fromEntries(['total_resources', 'active_resources', 'available_today', 'occupied_today', 'reserved_today', 'on_leave_today', 'pending_requests', 'approved', 'rejected', 'cancelled', 'completed', 'expired', 'unresolved_conflicts', 'bookings_without_resource', 'bookings_in_range', 'pci_bookings', 'non_pci_bookings', 'reports_shared'].map((k) => [k, 0]))
const dash = {
  range: { start: '2026-10-01', end: '2026-11-30' }, today: '2026-11-20', kpis: { ...kpis, utilization_pct: 45.5 }, engineers_on_leave_today: [], upcoming_bookings: [], pending_bookings: [], upcoming_holidays: [],
  charts: { monthly_utilization: [
    { month: '2026-10', planned_days: 142, actual_days: 149, used_days: 149, capacity_days: 184, planned_pct: 77.2, utilization_pct: 81 },
    { month: '2026-11', planned_days: 160, actual_days: 151, used_days: 160, capacity_days: 168, planned_pct: 95.2, utilization_pct: 89.9 }],
    activity_distribution: [], status_distribution: [], resource_allocation: [], monthly_volume: [], product_distribution: [], product_month_matrix: { months: [], rows: [] }, implementation_distribution: [] },
}

describe('Dashboard: utilisation', () => {
  it('top card says Actual ÷ capacity and the chart card offers a table with planned, actual, capacity and utilisation', async () => {
    api.get.mockReset()
    api.get.mockImplementation((u: string) => Promise.resolve(u.startsWith('/api/admin/products') ? [] : dash))
    render(<MemoryRouter><Dashboard /></MemoryRouter>)
    expect(await screen.findByText('45.5%')).toBeTruthy()
    expect(screen.getByText('Actual days ÷ capacity')).toBeTruthy()
    const card = screen.getByText('Monthly resource utilisation: planned vs actual (working days)').closest('.card') as HTMLElement
    fireEvent.click(card.querySelector('button[aria-pressed]')!)
    for (const h of ['Month', 'Planned days', 'Actual days', 'Capacity days', 'Utilisation %']) expect(card.textContent).toContain(h)
    expect(card.textContent).toContain('2026-11')
    expect(card.textContent).toContain('151')
    expect(card.textContent).toContain('89.9%')
  })
})

const base = {
  id: 'b1', status: 'approved', application_name: 'Portal', application_version: '1', pci_dss_scope: false, activity_type_id: 'a1', activity_name: 'Others',
  duration_days: 2, requires_resource: true, resource_id: 'r1', resource_display_name: 'Resource 01', resource_code: 'R01', engineer_name: 'Eng One', extra_resources: [] as any[],
  start_date: '2027-03-01', end_date: '2027-03-02', poc_name: 'P', poc_email: 'p@x.com', requester_name: 'R', requester_email: 'r@x.com', additional_comments: null, report_shared: false,
}

describe('Admin can mark a resource booking completed', () => {
  it('shows Mark completed for an approved booking that has an engineer, and posts to the admin complete API', async () => {
    api.get.mockReset(); api.post.mockReset(); api.post.mockResolvedValue({})
    api.get.mockImplementation((u: string) => Promise.resolve(u.startsWith('/api/admin/bookings/') ? { booking: base, audit: [], conflicts: [], emails: [], status_history: [], locks: [] } : []))
    render(<AdminBookingModal bookingId="b1" onClose={() => {}} />)
    fireEvent.click(await screen.findByRole('button', { name: /Mark completed/ }))
    expect(await screen.findByText(/on behalf of the engineer/)).toBeTruthy()
    fireEvent.click(screen.getAllByRole('button', { name: 'Mark completed' }).at(-1)!)
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/api/admin/bookings/b1/complete', { note: null }))
  })
})
