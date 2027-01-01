import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { vi } from 'vitest'

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }))
vi.mock('../api/client', async (orig) => ({ ...(await orig<typeof import('../api/client')>()), ...api, validationMessage: (e: any) => String(e?.message ?? e) }))
vi.mock('../lib/toast', () => ({ useToast: () => vi.fn() }))
vi.mock('../lib/auth', () => ({ useAuth: () => ({ user: { id: 'u1', name: 'Admin', role: 'admin' } }) }))

import AdminBookings from '../pages/admin/Bookings'

const item = (o: any = {}) => ({ id: 'b1', application_name: 'App One', application_version: '1', status: 'approved', requires_resource: true, extra_resources: [], pci_dss_scope: false,
  activity_name: 'PT', start_date: '2027-03-01', end_date: '2027-03-02', poc_name: 'Pat', poc_email: 'pat@x.com', requester_name: 'R', submitted_at: '2027-02-01T00:00:00Z', report_shared: false, ...o })
const rows = [item(), item({ id: 'b2', application_name: 'App Two' })]
const reply = { total: 2, items: rows, summary: { total: 2, pci: 0, non_pci: 2, report_shared: 0, report_not_shared: 2 }, tab_counts: { open: 2, completed: 1, closed: 0 } }

describe('Admin bookings: Send email', () => {
  beforeEach(() => {
    api.get.mockReset(); api.post.mockReset()
    api.get.mockImplementation((u: string) => Promise.resolve(u.startsWith('/api/admin/bookings') ? reply : u.startsWith('/api/admin/settings') ? { values: { admin_notification_recipients: ['boss@x.com'] } } : []))
    api.post.mockResolvedValue({ queued: 2, skipped: [] })
  })

  it('is disabled until rows are ticked, keeps the selection across tabs, and sends one request for the selected bookings', async () => {
    render(<MemoryRouter><AdminBookings /></MemoryRouter>)
    await screen.findByText('App One')
    const btn = screen.getByRole('button', { name: /Send email/ }) as HTMLButtonElement
    expect(btn.disabled).toBe(true)
    fireEvent.click(screen.getByLabelText('Select all bookings on this page'))
    expect(btn.disabled).toBe(false)
    expect(screen.getByText('2 selected')).toBeTruthy()
    fireEvent.click(screen.getByRole('tab', { name: /Completed/ }))                       // selection survives a tab change
    await waitFor(() => expect(screen.getByText('2 selected')).toBeTruthy())
    fireEvent.click(screen.getByRole('button', { name: /Send email \(2\)/ }))
    await screen.findByText('Send email to POCs')
    expect(screen.getByTestId('send-email-cc').textContent).toContain('boss@x.com')
    expect(screen.getByTestId('send-email-to').textContent).toContain('pat@x.com')
    const send = screen.getByRole('button', { name: 'Send 2 emails' }) as HTMLButtonElement
    expect(send.disabled).toBe(true)                                                       // subject and message required
    fireEvent.change(screen.getByLabelText('Subject *'), { target: { value: 'Need info for {{Application Name}}' } })
    fireEvent.change(screen.getByLabelText('Message *'), { target: { value: 'Please reply.' } })
    fireEvent.click(screen.getByLabelText('High'))
    fireEvent.click(send)
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/api/admin/bookings/send-email',
      { booking_ids: ['b1', 'b2'], subject: 'Need info for {{Application Name}}', message: 'Please reply.', importance: 'high' }))
    await waitFor(() => expect(screen.queryByText('2 selected')).toBeNull())                // selection cleared after sending
  })

  it('Clear selection empties the selection', async () => {
    render(<MemoryRouter><AdminBookings /></MemoryRouter>)
    await screen.findByText('App One')
    fireEvent.click(screen.getByLabelText('Select booking App One'))
    expect(screen.getByText('1 selected')).toBeTruthy()
    fireEvent.click(screen.getByText('Clear selection'))
    expect(screen.queryByText('1 selected')).toBeNull()
  })
})
