import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { vi } from 'vitest'

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }))
vi.mock('../api/client', () => ({ ...api, validationMessage: (e: any) => String(e?.message ?? e) }))
vi.mock('../lib/toast', () => ({ useToast: () => vi.fn() }))

import { PendingActions } from '../components/PendingActions'
import { STATUS_ROW } from '../lib/status'

const it_ = (kind: string, id: string, status: string, days: number) => ({ kind, booking_id: id + '-0000-0000', application_name: 'Portal', application_version: '2.1', activity_name: 'Web PT', start_date: '2026-11-24', end_date: '2026-11-28', days_since_end: days, status })
const data = {
  as_of: '2026-12-07',
  counts: { total: 2, complete: 1, report: 1, engineers_with_items: 2, engineers_without_items: 3 },
  engineers: [
    { resource_id: 'r1', code: 'R01', name: 'Asha', items: [it_('complete', 'aaaa1111', 'approved', 9)] },
    { resource_id: 'r2', code: 'R02', name: 'Ravi', items: [it_('report', 'bbbb2222', 'completed', 4)] },
  ],
}

describe('Admin pending actions', () => {
  beforeEach(() => { api.get.mockReset(); api.get.mockResolvedValue(data) })

  it('shows a count badge and a grouped popup that can be filtered', async () => {
    render(<MemoryRouter><PendingActions /></MemoryRouter>)
    const btn = await screen.findByRole('button', { name: /Engineer pending actions, 2 pending/ })
    fireEvent.click(btn)
    expect(await screen.findByText(/3 have nothing pending/)).toBeTruthy()
    expect(screen.getByText('Asha')).toBeTruthy()
    expect(screen.getByText(/9 days overdue/)).toBeTruthy()
    expect(screen.getByText(/Finished 4 days ago/)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: /Reports to share/ }))
    await waitFor(() => expect(screen.queryByText('Asha')).toBeNull())
    expect(screen.getByText('Ravi')).toBeTruthy()
    expect(screen.getAllByText('Open booking')[0].getAttribute('href')).toBe('/admin/bookings?booking=bbbb2222-0000-0000')
  })

  it('hides the badge when nothing is pending', async () => {
    api.get.mockResolvedValue({ as_of: '2026-12-07', counts: { total: 0, complete: 0, report: 0, engineers_with_items: 0, engineers_without_items: 5 }, engineers: [] })
    render(<MemoryRouter><PendingActions /></MemoryRouter>)
    expect(await screen.findByRole('button', { name: 'Engineer pending actions' })).toBeTruthy()
  })
})

describe('Admin pending actions: remove from the list', () => {
  it('removes an item (not the booking) after confirming, then reloads', async () => {
    api.get.mockReset(); api.post.mockReset()
    api.get.mockResolvedValueOnce(data).mockResolvedValueOnce(data).mockResolvedValue({ ...data, counts: { ...data.counts, total: 1, complete: 0 }, engineers: [data.engineers[1]] })
    api.post.mockResolvedValue({})
    render(<MemoryRouter><PendingActions /></MemoryRouter>)
    fireEvent.click(await screen.findByRole('button', { name: /Engineer pending actions, 2 pending/ }))
    await screen.findAllByRole('button', { name: /Remove Portal from the pending list/ })
    fireEvent.click(screen.getAllByRole('button', { name: /Remove Portal from the pending list/ })[0])
    expect(await screen.findByText(/The booking itself is not deleted or changed/)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Remove' }))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/api/admin/bookings/aaaa1111-0000-0000/dismiss-pending', { note: null }))
    await waitFor(() => expect(screen.queryByText('Asha')).toBeNull())
  })
})

describe('Status row tints', () => {
  it('has a light tint for every status', () => {
    for (const s of ['pending_approval', 'approved', 'completed', 'rejected', 'cancelled', 'expired'] as const) expect(STATUS_ROW[s]).toMatch(/-50|-100/)
  })
})

describe('Engineer: my pending actions', () => {
  it('uses the engineer endpoint, shows only own items and has no Remove button', async () => {
    api.get.mockReset(); api.get.mockResolvedValue({ ...data, counts: { ...data.counts, total: 1, complete: 1, report: 0 }, engineers: [data.engineers[0]] })
    render(<MemoryRouter><PendingActions mine /></MemoryRouter>)
    fireEvent.click(await screen.findByRole('button', { name: /My pending actions, 1 pending/ }))
    expect(await screen.findByText(/9 days overdue/)).toBeTruthy()
    expect(api.get).toHaveBeenCalledWith('/api/resource/pending-actions')
    expect(screen.queryByText(/Remove/)).toBeNull()
    expect(screen.queryByText(/nothing pending/)).toBeNull()
    expect(screen.getByText('Open booking').getAttribute('href')).toBe('/assignments?booking=aaaa1111-0000-0000')
  })
})
