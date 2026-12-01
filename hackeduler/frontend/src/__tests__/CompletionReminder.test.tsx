import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { vi } from 'vitest'

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }))
vi.mock('../api/client', () => ({ ...api, validationMessage: (e: any) => String(e?.message ?? e) }))
vi.mock('../lib/toast', () => ({ useToast: () => vi.fn() }))

import { CompletionReminder, REMINDER_KEY } from '../components/CompletionReminder'

const item = (id: string, name: string, days: number) => ({ id, application_name: name, application_version: '1.0', activity_name: 'Web PT', start_date: '2026-11-24', end_date: '2026-11-28', days_ago: days })
const two = { count: 2, items: [item('b1', 'Portal', 3), item('b2', 'Gateway', 1)] }

describe('Completion reminder', () => {
  beforeEach(() => { Object.values(api).forEach((m) => m.mockReset()); sessionStorage.clear(); api.post.mockResolvedValue({}) })

  it('opens at login, lists the ended bookings and marks one completed', async () => {
    api.get.mockResolvedValue(two)
    render(<CompletionReminder />)
    expect(await screen.findByText('2 assignments need to be closed')).toBeTruthy()
    expect(screen.getByText(/Portal 1.0/)).toBeTruthy()
    expect(screen.getByText('3 days ago')).toBeTruthy()
    fireEvent.click(screen.getAllByText('Mark as completed')[0])
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/api/resource/bookings/b1/complete', {}))
    expect(await screen.findByText('1 assignment needs to be closed')).toBeTruthy()
    expect(screen.getByText('✔ Marked completed')).toBeTruthy()
  })

  it('Mark all as completed closes everything', async () => {
    api.get.mockResolvedValue(two)
    render(<CompletionReminder />)
    fireEvent.click(await screen.findByText('Mark all as completed'))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/api/resource/pending-completion/complete-all', {}))
    expect(await screen.findByText('All caught up')).toBeTruthy()
  })

  it('Remind me later hides the popup but keeps the banner, which reopens it', async () => {
    api.get.mockResolvedValue(two)
    render(<CompletionReminder />)
    fireEvent.click(await screen.findByText('Remind me later'))
    expect(sessionStorage.getItem(REMINDER_KEY)).toBe('1')
    await waitFor(() => expect(screen.queryByText('2 assignments need to be closed')).toBeNull())
    expect(screen.getByText(/2 of your bookings have ended/)).toBeTruthy()
    fireEvent.click(screen.getByText(/Review & complete/))
    expect(await screen.findByText('2 assignments need to be closed')).toBeTruthy()
  })

  it('does not pop up again in the same login, and shows nothing when nothing is pending', async () => {
    sessionStorage.setItem(REMINDER_KEY, '1')
    api.get.mockResolvedValue(two)
    const { unmount } = render(<CompletionReminder />)
    expect(await screen.findByText(/2 of your bookings have ended/)).toBeTruthy()
    expect(screen.queryByText('2 assignments need to be closed')).toBeNull()
    unmount()
    api.get.mockResolvedValue({ count: 0, items: [] })
    const { container } = render(<CompletionReminder />)
    await waitFor(() => expect(api.get).toHaveBeenCalledTimes(2))
    expect(container.textContent).toBe('')
  })
})
