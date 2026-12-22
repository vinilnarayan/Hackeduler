import { fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { vi } from 'vitest'

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }))
vi.mock('../api/client', async (orig) => ({ ...(await orig<typeof import('../api/client')>()), ...api, validationMessage: (e: any) => String(e?.message ?? e) }))
vi.mock('../lib/toast', () => ({ useToast: () => vi.fn() }))
vi.mock('../lib/auth', () => ({ useAuth: () => ({ user: { id: 'u1', name: 'Me', role: 'requester', product_name: 'Pay', products: [{}] } }) }))

import MyBookings from '../pages/requester/MyBookings'

describe('My bookings: report comment', () => {
  it('shows the report comment under the report in the table', async () => {
    api.get.mockReset()
    api.get.mockImplementation((u: string) => Promise.resolve(u.startsWith('/api/bookings/mine') ? [
      { id: 'a1', application_name: 'MineApp', application_version: '1', status: 'completed', requires_resource: true, report_shared: true, report_type: 'Met', report_url: 'https://x.sharepoint.com/r', report_comments: 'Retest passed on 3 Dec', is_mine: true, is_poc: false, requester_name: 'Me', submitted_at: '2026-11-20T06:41:00Z', start_date: '2026-11-24', end_date: '2026-11-28', activity_name: 'Web PT', implementation_name: 'Web' },
    ] : {}))
    render(<MemoryRouter><MyBookings /></MemoryRouter>)
    fireEvent.click(await screen.findByRole('tab', { name: /^Completed/ }))
    expect(await screen.findByText('Retest passed on 3 Dec')).toBeTruthy()
  })
})
