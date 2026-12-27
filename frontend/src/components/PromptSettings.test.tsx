import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { PromptSettings } from './PromptSettings'
import { ToastProvider } from './ToastProvider'

const DATA = {
  locked: [{ title: 'Changes need your approval', body: 'You cannot change a router.' }],
  prompts: [
    { id: 'show-on-screen', kind: 'system', title: 'Show things on screen', body: 'Use render_ui.', enabled: true, default: true, edited: false },
    { id: 'abc', kind: 'system', title: 'Metric', body: 'Use metric units.', enabled: true, default: false, edited: false },
  ],
}

function show() {
  const calls: { method: string; path: string; body: unknown }[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn((path: string, init?: RequestInit) => {
      const method = init?.method ?? 'GET'
      calls.push({ method, path, body: init?.body ? JSON.parse(String(init.body)) : undefined })
      return Promise.resolve(method === 'DELETE' || method === 'PUT' ? new Response(null, { status: 204 }) : new Response(JSON.stringify(DATA)))
    }),
  )
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <ToastProvider>
        <PromptSettings />
      </ToastProvider>
    </QueryClientProvider>,
  )
  return calls
}

describe('PromptSettings', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('shows the defaults as defaults and the built-in text read only', async () => {
    show()
    const system = await screen.findByRole('region', { name: 'System prompts' })
    expect(within(system).getByText('Default')).toBeInTheDocument()
    expect(within(system).getAllByRole('button', { name: 'Delete' })).toHaveLength(1) // only the owner's own
    const built = screen.getByRole('region', { name: 'Built into SageBox' })
    expect(within(built).getByText('You cannot change a router.')).toBeInTheDocument()
    expect(within(built).queryByRole('textbox')).toBeNull()
    expect(within(built).queryByRole('button')).toBeNull()
    expect(screen.getByText(/take effect in new chats/)).toBeInTheDocument()
  })

  it('switches a prompt off and moves it', async () => {
    const calls = show()
    fireEvent.click((await screen.findAllByRole('checkbox'))[0]!)
    await waitFor(() => expect(calls).toContainEqual({ method: 'PATCH', path: '/api/prompts/show-on-screen', body: { enabled: false } }))
    fireEvent.click(screen.getByRole('button', { name: 'Move Metric up' }))
    await waitFor(() => expect(calls).toContainEqual({ method: 'PUT', path: '/api/prompts/order', body: { kind: 'system', ids: ['abc', 'show-on-screen'] } }))
  })

  it('adds a pre-prompt', async () => {
    const calls = show()
    fireEvent.click(await screen.findByRole('button', { name: 'Add a pre-prompt' }))
    fireEvent.change(screen.getByLabelText('Title'), { target: { value: 'Greeting' } })
    fireEvent.change(screen.getByLabelText('Text the assistant reads'), { target: { value: 'Name the router.' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(calls).toContainEqual({ method: 'POST', path: '/api/prompts', body: { kind: 'pre', title: 'Greeting', body: 'Name the router.' } }))
  })
})
