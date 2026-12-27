import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { AssistantPage } from './ChatPanel'
import { ToastProvider } from './ToastProvider'

type Sent = { url: string; frame: unknown }
let sent: Sent[] = []

class FakeSocket {
  static OPEN = 1
  readyState = 1
  onopen: (() => void) | null = null
  onmessage: (() => void) | null = null
  onclose: (() => void) | null = null
  onerror: (() => void) | null = null
  url: string
  constructor(url: string) {
    this.url = url
    queueMicrotask(() => this.onopen?.())
  }
  send(data: string) {
    sent.push({ url: this.url, frame: JSON.parse(data) })
  }
  close() {}
}

function show({ ready = true, routers = [{ id: 'r1' }] }: { ready?: boolean; routers?: unknown[] } = {}) {
  const provider = { id: 'openai', label: 'OpenAI', ready, available: true, problem: ready ? null : 'Add an OpenAI API key in Settings.', model: 'm', effort: '', default_model: 'm' }
  vi.stubGlobal(
    'fetch',
    vi.fn((path: string, init?: RequestInit) => {
      const body = () => {
        if (path === '/api/providers') return { active: 'openai', providers: [provider] }
        if (path === '/api/routers') return routers
        if (path === '/api/session') return { demo: false, mode: 'local' }
        if (path === '/api/chats') return init?.method === 'POST' ? { id: 'new1' } : [{ id: 'old1', title: 'Earlier talk', updated_at: '2026-12-01T10:00:00Z' }]
        return { models: [], live: false, message: null }
      }
      return Promise.resolve(new Response(JSON.stringify(body()), { status: init?.method === 'POST' ? 201 : 200 }))
    }),
  )
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <AssistantPage routerId={null} home />
      </ToastProvider>
    </QueryClientProvider>,
  )
}

describe('the welcome screen', () => {
  beforeEach(() => {
    sent = []
    window.location.hash = '#/'
    vi.stubGlobal('WebSocket', FakeSocket)
  })
  afterEach(() => vi.unstubAllGlobals())

  it('greets with one input box and the model picker, and no list of chats beside it', async () => {
    show()
    expect(screen.getByRole('heading', { name: 'Welcome!' })).toBeInTheDocument()
    expect(screen.getAllByRole('textbox')).toHaveLength(1)
    expect(await screen.findByRole('button', { name: 'Model and effort' })).toBeInTheDocument()
    expect(screen.queryByRole('navigation', { name: 'Chats' })).toBeNull()
    expect(document.querySelector('.welcome-notes [role=status]')).toBeNull()
  })

  it('says what is missing and links to the settings that fix it', async () => {
    show({ ready: false, routers: [] })
    expect(await screen.findByRole('link', { name: 'Set up the assistant' })).toHaveAttribute('href', '#/settings/assistant')
    expect(screen.getByRole('link', { name: 'Add a router' })).toHaveAttribute('href', '#/routers')
    expect(screen.getByRole('textbox')).toBeDisabled()
  })

  it('starts a chat with the first message and moves to its address', async () => {
    show()
    await screen.findByRole('button', { name: 'Model and effort' })
    fireEvent.change(screen.getByRole('textbox'), { target: { value: 'show me the addresses' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send' }))
    await waitFor(() => expect(sent).toHaveLength(1))
    expect(sent[0]?.url).toContain('/ws/chat/new1')
    expect(sent[0]?.frame).toMatchObject({ type: 'send', text: 'show me the addresses' })
    expect(window.location.hash).toBe('#/assistant/new1')
    expect(screen.queryByRole('heading', { name: 'Welcome!' })).toBeNull()
    expect(screen.getByText('show me the addresses')).toBeInTheDocument()
  })
})
