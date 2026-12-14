import { fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { vi } from 'vitest'

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), patch: vi.fn(), put: vi.fn() }))
const toast = vi.hoisted(() => vi.fn())
vi.mock('../api/client', () => ({ ...api, qs: () => '', ApiError: class extends Error {}, validationMessage: (e: any) => String(e?.message ?? e) }))
vi.mock('../lib/toast', () => ({ useToast: () => toast }))

import Assignments from '../pages/resource/Assignments'

const mk = (end: string) => ({
  id: 'b1', status: 'approved', application_name: 'Portal', application_version: '1', pci_dss_scope: false, activity_name: 'Others', duration_days: 2,
  start_date: '2020-01-01', end_date: end, poc_name: 'P', poc_email: 'p@x.com', requester_name: 'R', report_shared: false, additional_comments: null, extra_resources: [],
})

async function open(end: string) {
  api.get.mockResolvedValue({ total: 1, items: [mk(end)] })
  render(<MemoryRouter><Assignments /></MemoryRouter>)
  fireEvent.click(await screen.findByText('Portal'))
}

describe('Engineer: mark completed', () => {
  beforeEach(() => { Object.values(api).forEach((m) => m.mockReset()); toast.mockReset(); api.post.mockResolvedValue({}) })

  it('before the end date a comment is mandatory and is sent with the request', async () => {
    await open('2999-01-01')
    fireEvent.click(await screen.findByRole('button', { name: 'Mark completed early' }))
    expect(await screen.findByText('Mark this assessment completed early?')).toBeTruthy()
    const go = screen.getByRole('button', { name: 'Mark completed' }) as HTMLButtonElement
    expect(go.disabled).toBe(true)
    fireEvent.change(screen.getByLabelText(/Why are you completing it early/), { target: { value: '   ' } })
    expect(go.disabled).toBe(true)
    fireEvent.change(screen.getByLabelText(/Why are you completing it early/), { target: { value: 'Scope was smaller' } })
    expect(go.disabled).toBe(false)
    fireEvent.click(go)
    await vi.waitFor(() => expect(api.post).toHaveBeenCalledWith('/api/resource/bookings/b1/complete', { note: 'Scope was smaller' }))
    await vi.waitFor(() => expect(toast).toHaveBeenCalledWith('success', expect.stringMatching(/completed \(early\)/)))
  })

  it('after the end date no comment is needed', async () => {
    await open('2020-01-02')
    fireEvent.click(await screen.findByRole('button', { name: 'Mark completed' }))
    const go = screen.getAllByRole('button', { name: 'Mark completed' }).pop() as HTMLButtonElement
    expect(go.disabled).toBe(false)
    fireEvent.click(go)
    await vi.waitFor(() => expect(api.post).toHaveBeenCalledWith('/api/resource/bookings/b1/complete', { note: null }))
  })

  it('closing the question completes nothing', async () => {
    await open('2999-01-01')
    fireEvent.click(await screen.findByRole('button', { name: 'Mark completed early' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Back' }))
    expect(api.post).not.toHaveBeenCalled()
  })
})

describe('Open booking link while already on My assignments', () => {
  it('opens the booking when ?booking= changes', async () => {
    Object.values(api).forEach((m) => m.mockReset())
    api.get.mockResolvedValue({ total: 1, items: [mk('2999-01-01')] })
    const { MemoryRouter: MR, useNavigate } = await import('react-router-dom')
    function Go() { const n = useNavigate(); return <button onClick={() => n('/?booking=b1')}>go</button> }
    render(<MR><Go /><Assignments /></MR>)
    await screen.findByText('Portal')
    expect(screen.queryByRole('button', { name: 'Edit details' })).toBeNull()
    fireEvent.click(screen.getByText('go'))
    expect(await screen.findByRole('button', { name: 'Edit details' })).toBeTruthy()
  })
})
