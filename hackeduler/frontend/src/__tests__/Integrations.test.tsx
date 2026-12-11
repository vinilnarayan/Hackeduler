import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { vi } from 'vitest'

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn() }))
vi.mock('../api/client', async (orig) => ({ ...(await orig<typeof import('../api/client')>()), ...api, validationMessage: (e: any) => String(e?.message ?? e) }))
vi.mock('../lib/toast', () => ({ useToast: () => vi.fn() }))

import Integrations from '../pages/admin/Integrations'
import { ReportHistory } from '../components/ui'

const cfg = { enabled: false, complete_enabled: false, status_endpoint: 'http://x/api/integrations/spark/bookings/status', has_key: false, key_prefix: null, key_created_at: null, key_last_used_at: null, base_url: null, allowed_ips: [], allowed_hosts: ['sharepoint.com'], endpoint: 'http://x/api/integrations/spark/reports',
  recent_calls: [{ at: '2026-12-04T10:00:00Z', result: 'duplicate', status: 200, ip: '10.0.0.5', booking_id: 'abcdef12-0000', report_type: 'Met Report' }] }

const hk = { chat_enabled: false, ai_enabled: false, provider: 'anthropic', base_url: null, model: null, has_key: false, key_hint: null, daily_limit: 50, timeout_seconds: 30, ai_ready: false, mode: 'rules', default_urls: { anthropic: 'https://api.anthropic.com', openai: '' }, last_test_at: null, last_test_ok: null, last_test_message: null }
const getBoth = (u: string) => Promise.resolve(u.includes('/assistant') ? hk : cfg)

describe('Integrations page', () => {
  it('shows the feed, generates a key once and lists recent calls', async () => {
    api.get.mockImplementation(getBoth)
    api.post.mockResolvedValue({ ...cfg, has_key: true, key_prefix: 'hk_spark_AbCd', api_key: 'hk_spark_AbCdSECRET' })
    render(<MemoryRouter><Integrations /></MemoryRouter>)
    expect(await screen.findByText(/Spark – report feed/)).toBeTruthy()
    expect(screen.getByText('Repeat, ignored')).toBeTruthy()
    fireEvent.click(screen.getByText('Generate key'))
    expect(await screen.findByText('hk_spark_AbCdSECRET')).toBeTruthy()
    expect(api.post).toHaveBeenCalledWith('/api/admin/integrations/spark/key')
  })

  it('saves the internal address and allow-lists', async () => {
    api.get.mockImplementation(getBoth)
    api.put.mockResolvedValue(cfg)
    render(<MemoryRouter><Integrations /></MemoryRouter>)
    await screen.findByText(/Spark – report feed/)
    fireEvent.change(screen.getByLabelText('Address Spark calls'), { target: { value: 'http://hackeduler.internal:8080' } })
    fireEvent.change(screen.getByLabelText('Where Spark calls from (allowed IP addresses)'), { target: { value: '10.20.0.15' } })
    fireEvent.click(screen.getByText('Save'))
    await waitFor(() => expect(api.put).toHaveBeenCalledWith('/api/admin/integrations/spark', { base_url: 'http://hackeduler.internal:8080', allowed_ips: ['10.20.0.15'], allowed_hosts: ['sharepoint.com'] }))
  })
})

describe('Spark: mark completed', () => {
  it('has its own switch and shows the endpoint', async () => {
    api.get.mockImplementation((u: string) => Promise.resolve(u.includes('/assistant') ? hk : { ...cfg, has_key: true, recent_calls: [{ at: '2026-12-07T11:00:00Z', call: 'status', result: 'completed', status: 200, ip: '10.0.0.5', booking_id: 'abcdef12-0000' }] }))
    api.put.mockResolvedValue(cfg)
    render(<MemoryRouter><Integrations /></MemoryRouter>)
    expect(await screen.findByText(/Spark – mark bookings completed/)).toBeTruthy()
    expect(screen.getByText(/bookings\/status/)).toBeTruthy()
    expect(screen.getByText('Mark completed')).toBeTruthy()
    fireEvent.click(screen.getByLabelText('Accept “Completed” from Spark'))
    await waitFor(() => expect(api.put).toHaveBeenCalledWith('/api/admin/integrations/spark', { complete_enabled: true }))
  })
})

describe('ReportHistory', () => {
  it('marks the latest as current and greys the earlier one', () => {
    render(<ReportHistory showSource reports={[
      { id: '1', report_type: 'Met', report_label: 'Met Report', report_url: 'https://a.sharepoint.com/2', source: 'spark', received_at: '2026-12-05T10:50:00Z', is_current: true },
      { id: '2', report_type: 'V1', report_label: 'Not Met Report', report_url: 'https://a.sharepoint.com/1', source: 'manual', received_at: '2026-12-02T05:35:00Z', is_current: false },
    ]} />)
    expect(screen.getByText('current')).toBeTruthy()
    expect(screen.getByText('Not Met Report').className).toContain('text-slate-500')
    expect(screen.getByText(/from Spark/)).toBeTruthy()
    expect(screen.getByText(/entered manually/)).toBeTruthy()
  })
})

describe('Where Spark calls from', () => {
  it('Allow next to a seen address adds it to the allowed list', async () => {
    api.get.mockImplementation(getBoth)
    api.put.mockResolvedValue(cfg)
    render(<MemoryRouter><Integrations /></MemoryRouter>)
    await screen.findByText(/Spark – report feed/)
    fireEvent.click(screen.getByText('Allow'))
    expect((screen.getByLabelText('Where Spark calls from (allowed IP addresses)') as HTMLTextAreaElement).value).toBe('10.0.0.5')
  })
})
