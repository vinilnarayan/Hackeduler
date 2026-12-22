import { fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { vi } from 'vitest'

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), patch: vi.fn(), put: vi.fn() }))
const toast = vi.hoisted(() => vi.fn())
vi.mock('../api/client', async (orig) => ({ ...(await orig<typeof import('../api/client')>()), ...api, validationMessage: (e: any) => String(e?.message ?? e) }))
vi.mock('../lib/toast', () => ({ useToast: () => toast }))
vi.mock('../lib/auth', () => ({ useAuth: () => ({ user: { id: 'u1', name: 'Me', role: 'requester', product_name: 'Pay', products: [{}] } }) }))

import Assignments from '../pages/resource/Assignments'
import MyBookings from '../pages/requester/MyBookings'

const row = (o: any = {}) => ({ id: 'x', status: 'approved', application_name: 'App', application_version: '1', activity_name: 'PT', duration_days: 2, requires_resource: true,
  start_date: '2027-03-01', end_date: '2027-03-02', pci_dss_scope: false, poc_name: 'P', poc_email: 'p@x.com', additional_comments: null, requester_name: 'R',
  submitted_at: '2027-02-01T00:00:00Z', report_shared: false, report_type: null, report_comments: null, report_url: null, extra_resources: [], concluded_at: null, concluded_note: null, is_mine: true, ...o })
const names = () => screen.getAllByRole('row').slice(1).map((r) => within(r).getAllByRole('cell')[1]?.textContent ?? '')

describe('Engineer: My assignments tabs, sorting, concluded', () => {
  beforeEach(() => { Object.values(api).forEach((m) => m.mockReset()); toast.mockReset(); api.post.mockResolvedValue({}) })
  const items = [
    row({ id: 'c', application_name: 'Later', start_date: '2027-05-01', end_date: '2027-05-02' }),
    row({ id: 'a', application_name: 'Sooner', start_date: '2027-03-01' }),
    row({ id: 'd', application_name: 'Done', status: 'completed', start_date: '2027-01-01' }),
    row({ id: 'k', application_name: 'Open', start_date: '2027-04-01', concluded_at: '2027-04-02T00:00:00Z', concluded_note: 'Waiting for client' }),
  ]

  it('has two tabs with counts, opens on Upcoming / In progress sorted by dates ascending', async () => {
    api.get.mockResolvedValue({ total: 4, items })
    render(<MemoryRouter><Assignments /></MemoryRouter>)
    await screen.findByText('Sooner')
    expect(screen.getByRole('tab', { name: /Upcoming \/ In progress\s*\(3\)/ })).toBeTruthy()
    expect(screen.getByRole('tab', { name: /Completed\s*\(1\)/ })).toBeTruthy()
    expect(names()).toEqual(['Sooner', 'Open', 'Later'])                     // earliest start first; completed hidden here
    expect(screen.getByText('Concluded – not completed')).toBeTruthy()
    fireEvent.click(screen.getByRole('tab', { name: /^Completed/ }))
    expect(names()).toEqual(['Done'])
    expect(screen.queryByRole('combobox', { name: 'Status filter' })).toBeNull()
  })

  it('Concluded, not completed needs a comment, is sent to the server and does not complete the booking', async () => {
    api.get.mockResolvedValue({ total: 1, items: [row({ id: 'a', application_name: 'Sooner' })] })
    render(<MemoryRouter><Assignments /></MemoryRouter>)
    fireEvent.click(await screen.findByText('Sooner'))
    fireEvent.click(await screen.findByRole('button', { name: 'Concluded, not completed' }))
    const go = await screen.findByRole('button', { name: 'Save as concluded' }) as HTMLButtonElement
    expect(go.disabled).toBe(true)
    fireEvent.change(screen.getByLabelText(/What is still pending/), { target: { value: '   ' } })
    expect(go.disabled).toBe(true)
    fireEvent.change(screen.getByLabelText(/What is still pending/), { target: { value: 'Report waiting for client' } })
    fireEvent.click(go)
    await vi.waitFor(() => expect(api.post).toHaveBeenCalledWith('/api/resource/bookings/a/conclude', { note: 'Report waiting for client' }))
    await vi.waitFor(() => expect(toast).toHaveBeenCalledWith('success', expect.stringMatching(/concluded/)))
  })

  it('a concluded booking shows its comment, no conclude button, and completing needs no early comment', async () => {
    api.get.mockResolvedValue({ total: 1, items: [row({ id: 'k', application_name: 'Open', start_date: '2999-01-01', end_date: '2999-01-02', concluded_at: '2027-04-02T00:00:00Z', concluded_note: 'Waiting for client' })] })
    render(<MemoryRouter><Assignments /></MemoryRouter>)
    fireEvent.click(await screen.findByText('Open'))
    expect(await screen.findByTestId('concluded-note')).toHaveTextContent('Waiting for client')
    expect(screen.queryByRole('button', { name: 'Concluded, not completed' })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Mark completed' }))
    const go = screen.getAllByRole('button', { name: 'Mark completed' }).pop() as HTMLButtonElement
    expect(go.disabled).toBe(false)
  })
})

describe('Requester: My bookings tabs', () => {
  it('Upcoming / In progress (incl. pending and concluded), Completed, Cancelled / Rejected / Expired; sorted by dates; comment visible', async () => {
    Object.values(api).forEach((m) => m.mockReset())
    api.get.mockImplementation((u: string) => Promise.resolve(u.startsWith('/api/bookings/mine') ? [
      row({ id: '1', application_name: 'LaterApp', start_date: '2027-06-01' }),
      row({ id: '2', application_name: 'PendingApp', status: 'pending_approval', start_date: '2027-04-01' }),
      row({ id: '3', application_name: 'ConcApp', start_date: '2027-05-01', concluded_at: '2027-05-02T00:00:00Z', concluded_note: 'Retest pending' }),
      row({ id: '4', application_name: 'DoneApp', status: 'completed' }),
      row({ id: '5', application_name: 'GoneApp', status: 'cancelled' }),
      row({ id: '6', application_name: 'NoApp', status: 'rejected' }),
    ] : { events: [] }))
    render(<MemoryRouter><MyBookings /></MemoryRouter>)
    await screen.findByText('PendingApp')
    expect(screen.getByRole('tab', { name: /Upcoming \/ In progress\s*\(3\)/ })).toBeTruthy()
    expect(screen.getByRole('tab', { name: /Completed\s*\(1\)/ })).toBeTruthy()
    expect(screen.getByRole('tab', { name: /Cancelled \/ Rejected \/ Expired\s*\(2\)/ })).toBeTruthy()
    const apps = screen.getAllByRole('row').slice(1).map((r) => within(r).getAllByRole('cell')[0]?.textContent)
    expect(apps.map((a) => a?.replace(/\d+$/, ''))).toEqual(['PendingApp', 'ConcApp', 'LaterApp'])
    expect(screen.getByText('Concluded – not completed')).toBeTruthy()
    fireEvent.click(screen.getByText('ConcApp'))
    expect(await screen.findByText(/Retest pending/)).toBeTruthy()
  })
})
