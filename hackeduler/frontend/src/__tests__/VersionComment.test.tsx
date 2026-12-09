import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { vi } from 'vitest'
import VersionCell from '../components/VersionCell'

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }))
vi.mock('../api/client', async (orig) => ({ ...(await orig<typeof import('../api/client')>()), ...api, validationMessage: (e: any) => String(e?.message ?? e) }))
vi.mock('../lib/toast', () => ({ useToast: () => vi.fn() }))
vi.mock('../lib/auth', () => ({ useAuth: () => ({ user: { id: 'u1', name: 'Me', role: 'requester', product_name: 'Pay', products: [{}] } }) }))

import MyBookings from '../pages/requester/MyBookings'

describe('Booking comment under the version', () => {
  it('VersionCell shows the version and a gray comment, or just the version when there is none', () => {
    const { rerender } = render(<table><tbody><tr><VersionCell version="4.2" comment="Test the UPI flow first" /></tr></tbody></table>)
    expect(screen.getByText('4.2')).toBeTruthy()
    const c = screen.getByTestId('booking-comment')
    expect(c.textContent).toBe('Test the UPI flow first')
    expect(c.className).toContain('text-slate-400')
    expect(c.getAttribute('title')).toBe('Test the UPI flow first')
    rerender(<table><tbody><tr><VersionCell version="4.2" comment="   " /></tr></tbody></table>)
    expect(screen.queryByTestId('booking-comment')).toBeNull()
  })
  it('requester My Bookings shows the comment in the version cell', async () => {
    api.get.mockReset()
    api.get.mockImplementation((u: string) => Promise.resolve(u.startsWith('/api/bookings/mine') ? [
      { id: 'a1', application_name: 'MineApp', application_version: '7.1', additional_comments: 'Freeze on 28 Jan', status: 'approved', requires_resource: true, is_mine: true, is_poc: false, requester_name: 'Me', submitted_at: '2026-11-20T06:41:00Z', start_date: '2026-11-24', end_date: '2026-11-28', activity_name: 'Web PT', implementation_name: 'Web' },
    ] : {}))
    render(<MemoryRouter><MyBookings /></MemoryRouter>)
    const c = await screen.findByTestId('booking-comment')
    expect(c.textContent).toBe('Freeze on 28 Jan')
    expect(c.parentElement!.textContent).toContain('7.1')
  })
})
