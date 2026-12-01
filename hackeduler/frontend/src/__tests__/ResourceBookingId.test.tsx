import { fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { vi } from 'vitest'

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn(), patch: vi.fn() }))
vi.mock('../api/client', () => ({ ...api, qs: (o: any) => '', ApiError: class extends Error {}, validationMessage: (e: any) => String(e?.message ?? e) }))
vi.mock('../lib/toast', () => ({ useToast: () => vi.fn() }))
vi.mock('../lib/auth', () => ({ useAuth: () => ({ user: { id: 'u1', full_name: 'Eng', role: 'resource' } }) }))

import Assignments from '../pages/resource/Assignments'
import { TodayReminder } from '../components/TodayReminder'

const ID = '550e8400-e29b-41d4-a716-446655440000'
const b = {
  id: ID, status: 'approved', application_name: 'Portal', application_version: '1', pci_dss_scope: false, activity_type_id: 'a1', activity_name: 'Web PT',
  duration_days: 2, requires_resource: true, resource_id: 'r1', extra_resources: [] as string[], start_date: '2027-03-01', end_date: '2027-03-02',
  poc_name: 'P', poc_email: 'p@x.com', requester_name: 'R', requester_email: 'r@x.com', report_shared: false, report_type: null, report_url: null, report_comments: null, submitted_at: '2027-02-01T10:00:00Z',
}

describe('Booking ID is shown for engineers', () => {
  beforeEach(() => Object.values(api).forEach((m) => m.mockReset()))

  it('My assignments: a column in the table and a row in the details dialog', async () => {
    api.get.mockResolvedValue({ total: 1, items: [b] })
    render(<MemoryRouter><Assignments /></MemoryRouter>)
    expect(await screen.findByText('Booking ID')).toBeTruthy()          // table header
    const cell = screen.getByText(ID)
    expect(cell).toBeTruthy()
    fireEvent.click(cell)
    expect((await screen.findAllByText(ID)).length).toBe(2)            // table + dialog
    expect(screen.getAllByText('Booking ID').length).toBe(2)
  })

  it("Today's activity popup shows it", async () => {
    api.get.mockResolvedValue({ date: '2027-03-01', on_leave: null, items: [{ ...b }] })
    render(<TodayReminder onDone={() => {}} />)
    expect(await screen.findByText(`Booking ID: ${ID}`)).toBeTruthy()
  })
})
