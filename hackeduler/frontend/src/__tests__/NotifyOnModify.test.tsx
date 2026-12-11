import { fireEvent, render, screen } from '@testing-library/react'
import { vi } from 'vitest'

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), patch: vi.fn() }))
const toast = vi.hoisted(() => vi.fn())
vi.mock('../api/client', () => ({ ...api, ApiError: class extends Error {}, validationMessage: (e: any) => String(e?.message ?? e) }))
vi.mock('../lib/toast', () => ({ useToast: () => toast }))
vi.mock('../lib/auth', () => ({ useAuth: () => ({ user: { id: 'u1', name: 'Admin', role: 'admin' } }) }))

import { AdminBookingModal } from '../components/AdminBookingModal'

const booking = {
  id: 'b1', status: 'approved', application_name: 'Portal', application_version: '1', pci_dss_scope: false, activity_type_id: 'a1', activity_name: 'Others',
  duration_days: 2, duration_overridden: false, additional_days: 0, requires_resource: true, resource_id: 'r1', resource_display_name: 'Resource 01', resource_code: 'R01',
  engineer_name: 'Eng', extra_resources: [], start_date: '2027-03-01', end_date: '2027-03-02', poc_name: 'P', poc_email: 'p@x.com', requester_name: 'R', requester_email: 'r@x.com',
  product_id: null, implementation_id: null, additional_comments: null, report_shared: false, source: 'requester',
}
const act = { id: 'a1', name: 'Others', is_active: true, base_duration_days: 2, requires_resource: true, deleted_at: null, allow_additional_days: false }

async function openAndEdit() {
  render(<AdminBookingModal bookingId="b1" onClose={() => {}} />)
  fireEvent.click(await screen.findByRole('tab', { name: /Modify/ }))
  fireEvent.change(await screen.findByLabelText(/^Application/), { target: { value: 'Portal 2' } })
  fireEvent.change(screen.getByLabelText(/Reason for change/), { target: { value: 'rename' } })
  fireEvent.click(screen.getByRole('button', { name: 'Save changes' }))
  await screen.findByText('Notify about this change?')
}

describe('Modify booking: notify the POC and requester?', () => {
  beforeEach(() => {
    Object.values(api).forEach((m) => m.mockReset()); toast.mockReset()
    api.get.mockImplementation((u: string) => Promise.resolve(u.startsWith('/api/admin/bookings/') ? { booking, audit: [], conflicts: [], emails: [], status_history: [], locks: [] } : u.includes('activity-types') ? [act] : []))
    api.post.mockResolvedValue({}); api.patch.mockResolvedValue({})
  })

  it('Yes saves with notify=true', async () => {
    await openAndEdit()
    expect(screen.getByTestId('notify-who').textContent).toMatch(/R \(r@x.com\)/)
    fireEvent.click(screen.getByRole('button', { name: 'Yes, save and send email' }))
    await vi.waitFor(() => expect(api.patch).toHaveBeenCalled())
    expect(api.patch.mock.calls[0][1]).toMatchObject({ application_name: 'Portal 2', notify: true })
    await vi.waitFor(() => expect(toast).toHaveBeenCalledWith('success', 'Booking updated. Email sent to the POC and requester.'))
  })

  it('No saves with notify=false', async () => {
    await openAndEdit()
    fireEvent.click(screen.getByRole('button', { name: 'No, save without email' }))
    await vi.waitFor(() => expect(api.patch).toHaveBeenCalled())
    expect(api.patch.mock.calls[0][1]).toMatchObject({ notify: false })
    await vi.waitFor(() => expect(toast).toHaveBeenCalledWith('success', 'Booking updated. No email was sent.'))
  })

  it('Cancel update saves nothing and keeps the edits', async () => {
    await openAndEdit()
    fireEvent.click(screen.getByRole('button', { name: 'Cancel update' }))
    expect(screen.queryByText('Notify about this change?')).toBeNull()
    expect(api.patch).not.toHaveBeenCalled()
    expect((screen.getByLabelText(/^Application/) as HTMLInputElement).value).toBe('Portal 2')
  })

  it('the form Cancel button discards edits and returns to Overview', async () => {
    render(<AdminBookingModal bookingId="b1" onClose={() => {}} />)
    fireEvent.click(await screen.findByRole('tab', { name: /Modify/ }))
    await screen.findByLabelText(/Reason for change/)
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(api.patch).not.toHaveBeenCalled()
    await vi.waitFor(() => expect(screen.queryByLabelText(/Reason for change/)).toBeNull())
  })
})
