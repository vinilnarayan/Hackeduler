import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { vi } from 'vitest'

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }))
vi.mock('../api/client', () => ({ ...api, validationMessage: (e: any) => String(e?.message ?? e) }))
vi.mock('../lib/toast', () => ({ useToast: () => vi.fn() }))

import { TodayReminder, TODAY_KEY } from '../components/TodayReminder'

const today = { date: '2026-12-01', on_leave: null, items: [{ id: 'b1', application_name: 'Portal', application_version: '1.0', activity_name: 'Web PT', start_date: '2026-11-30', end_date: '2026-12-04', poc_name: 'Jane', poc_email: 'jane@x.com' }] }

describe('Today reminder', () => {
  beforeEach(() => { Object.values(api).forEach((m) => m.mockReset()); sessionStorage.clear() })

  it("shows today's activity once per login and then lets the next popup open", async () => {
    api.get.mockResolvedValue(today)
    const onDone = vi.fn()
    render(<TodayReminder onDone={onDone} />)
    expect(await screen.findByText(/Portal 1.0/)).toBeTruthy()
    expect(screen.getByText('You have 1 activity today.')).toBeTruthy()
    expect(onDone).not.toHaveBeenCalled()
    fireEvent.click(screen.getByText('Got it'))
    expect(onDone).toHaveBeenCalled()
    expect(sessionStorage.getItem(TODAY_KEY)).toBe('1')
  })

  it('does nothing (and does not block the next popup) when there is no activity or it was shown already', async () => {
    api.get.mockResolvedValue({ date: '2026-12-01', items: [], on_leave: null })
    const a = vi.fn()
    render(<TodayReminder onDone={a} />)
    await waitFor(() => expect(a).toHaveBeenCalled())
    expect(screen.queryByText(/Today –/)).toBeNull()
    sessionStorage.setItem(TODAY_KEY, '1')
    const b = vi.fn()
    render(<TodayReminder onDone={b} />)
    expect(b).toHaveBeenCalled()
  })
})
