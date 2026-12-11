import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { vi } from 'vitest'

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn() }))
vi.mock('../api/client', async (orig) => ({ ...(await orig<typeof import('../api/client')>()), ...api, validationMessage: (e: any) => String(e?.message ?? e) }))
const toast = vi.hoisted(() => vi.fn())
vi.mock('../lib/toast', () => ({ useToast: () => toast }))

import { Hackie } from '../components/Hackie'
import { HackieSettings } from '../components/HackieSettings'

const status = { name: 'Hackie', enabled: true, mode: 'rules', role: 'requester', suggestions: ['My pending bookings', 'Upcoming holidays'], greeting: 'Hi Vinil! I can look up your bookings. I can’t change anything.' }
const reply = { text: 'You have 1 booking:', table: { columns: ['Application', 'Status'], rows: [['Payments Gateway v4.2', 'Approved']] }, sources: ['Bookings'], mode: 'rules', note: null, suggestions: [], context: { intent: 'search_bookings', params: {} } }

describe('Hackie chat', () => {
  beforeEach(() => { Object.values(api).forEach((f) => f.mockReset()); toast.mockReset() })

  it('is hidden until an admin switches it on', async () => {
    api.get.mockResolvedValue({ ...status, enabled: false })
    const { container } = render(<Hackie />)
    await waitFor(() => expect(api.get).toHaveBeenCalledWith('/api/assistant/status'))
    expect(container.textContent).toBe('')
  })

  it('opens, answers with a table and sources, sends history and follow-up context, and offers chips', async () => {
    api.get.mockResolvedValue(status)
    api.post.mockResolvedValue(reply)
    render(<Hackie />)
    fireEvent.click(await screen.findByRole('button', { name: 'Ask Hackie' }))
    expect(screen.getByRole('dialog', { name: 'Hackie assistant' })).toBeTruthy()
    expect(screen.getByText('Read-only')).toBeTruthy()
    expect(screen.getByText(/can’t change anything/)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'My pending bookings' }))              // a suggestion chip asks the question
    expect(await screen.findByText('Payments Gateway v4.2')).toBeTruthy()
    expect(api.post).toHaveBeenCalledWith('/api/assistant/ask', { message: 'My pending bookings', history: [], context: null })
    expect(screen.getByText('Bookings')).toBeTruthy()
    fireEvent.change(screen.getByLabelText('Your question'), { target: { value: 'and approved?' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send' }))
    await waitFor(() => expect(api.post).toHaveBeenCalledTimes(2))
    expect(api.post.mock.calls[1][1]).toEqual({ message: 'and approved?', context: reply.context,
      history: [{ role: 'user', text: 'My pending bookings' }, { role: 'assistant', text: 'You have 1 booking:' }] })
  })

  it('shows the fallback note, an AI badge when AI answered, and a plain error message', async () => {
    api.get.mockResolvedValue({ ...status, mode: 'ai' })
    api.post.mockResolvedValueOnce({ ...reply, mode: 'rules', note: 'The AI model is unavailable right now, so I answered in basic mode.' }).mockRejectedValueOnce(new Error('Fields cannot contain the < or > characters.'))
    render(<Hackie />)
    fireEvent.click(await screen.findByRole('button', { name: 'Ask Hackie' }))
    expect(screen.getByText('AI')).toBeTruthy()
    fireEvent.change(screen.getByLabelText('Your question'), { target: { value: 'hello' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send' }))
    expect(await screen.findByText(/answered in basic mode/)).toBeTruthy()
    fireEvent.change(screen.getByLabelText('Your question'), { target: { value: 'again' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send' }))
    expect(await screen.findByText('Fields cannot contain the < or > characters.')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'New chat' }))
    expect(screen.queryByText('hello')).toBeNull()
  })
})

const hk = { chat_enabled: false, ai_enabled: false, provider: 'anthropic', base_url: null, model: null, has_key: false, key_hint: null, daily_limit: 50, timeout_seconds: 30, ai_ready: false, mode: 'rules',
  default_urls: { anthropic: 'https://api.anthropic.com', openai: '' }, last_test_at: null, last_test_ok: null, last_test_message: null }

describe('Hackie settings (admin)', () => {
  beforeEach(() => { Object.values(api).forEach((f) => f.mockReset()); toast.mockReset() })

  it('switches the chat on, and saves, then tests the AI model without ever showing the key', async () => {
    api.get.mockResolvedValue(hk)
    api.put.mockResolvedValueOnce({ ...hk, chat_enabled: true }).mockResolvedValueOnce({ ...hk, chat_enabled: true, ai_enabled: true, ai_ready: true, mode: 'ai', has_key: true, key_hint: '1234', model: 'claude-sonnet-4-5' })
    api.post.mockResolvedValue({ ...hk, ok: true, message: "Connected: model 'claude-sonnet-4-5' answered.", has_key: true, key_hint: '1234', last_test_ok: true, last_test_at: '2026-12-11T08:00:00Z', last_test_message: "Connected: model 'claude-sonnet-4-5' answered." })
    render(<HackieSettings />)
    fireEvent.click(await screen.findByLabelText('Show Hackie to everyone'))
    await waitFor(() => expect(api.put).toHaveBeenCalledWith('/api/admin/assistant', { chat_enabled: true }))
    fireEvent.click(screen.getByLabelText('Use an AI model to understand questions'))
    fireEvent.change(screen.getByLabelText('Model name *'), { target: { value: 'claude-sonnet-4-5' } })
    fireEvent.change(screen.getByLabelText('API key'), { target: { value: 'sk-secret-1234' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save AI settings' }))
    await waitFor(() => expect(api.put).toHaveBeenCalledTimes(2))
    expect(api.put.mock.calls[1][1]).toMatchObject({ ai_enabled: true, provider: 'anthropic', model: 'claude-sonnet-4-5', api_key: 'sk-secret-1234', daily_limit: 50, timeout_seconds: 30 })
    expect(await screen.findByText(/A key is saved \(ends 1234\)/)).toBeTruthy()
    expect(document.body.innerHTML).not.toContain('sk-secret-1234')
    expect((screen.getByLabelText('API key') as HTMLInputElement).value).toBe('')
    fireEvent.click(screen.getByRole('button', { name: 'Test connection' }))
    expect(await screen.findByText('Test passed')).toBeTruthy()
    expect(api.post).toHaveBeenCalledWith('/api/admin/assistant/test')
  })

  it('asks for a server address for an OpenAI-compatible server and can remove the key', async () => {
    api.get.mockResolvedValue({ ...hk, provider: 'openai', has_key: true, key_hint: 'abcd' })
    api.put.mockResolvedValue({ ...hk })
    render(<HackieSettings />)
    expect(await screen.findByLabelText('Server address *')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Remove key' }))
    await waitFor(() => expect(api.put).toHaveBeenCalledWith('/api/admin/assistant', { clear_key: true }))
  })
})
