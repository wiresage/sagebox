import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'

import type { Router } from '../api/types'
import { RouterGate } from './RouterGate'

const router: Router = {
  id: 'r1',
  title: 'Lab',
  host: '192.0.2.1',
  port: 22,
  username: 'admin',
  tags: [],
  region: null,
  notes: '',
  host_key_fingerprint: null,
  has_password: true,
  created_at: '',
  updated_at: '',
}

function respond(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

function renderGate() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <RouterGate router={router}>
        <p>router content</p>
      </RouterGate>
    </QueryClientProvider>,
  )
}

afterEach(() => vi.restoreAllMocks())

describe('RouterGate', () => {
  it('asks the user to trust an unknown host key, then shows the content', async () => {
    let trusted = false
    const calls: string[] = []
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input)
      calls.push(`${init?.method ?? 'GET'} ${url}`)
      if (url.endsWith('/trust')) {
        trusted = true
        return respond(200, { ...router, host_key_fingerprint: 'SHA256:abc' })
      }
      if (url.endsWith('/connect')) {
        return trusted
          ? respond(200, { connected: true, info: {} })
          : respond(409, { code: 'host_key_unknown', message: 'unknown', fingerprint: 'SHA256:abc', key_type: 'ssh-ed25519' })
      }
      return respond(404, {})
    })

    renderGate()
    expect(await screen.findByText('Trust this router?')).toBeInTheDocument()
    expect(screen.getByText('SHA256:abc')).toBeInTheDocument()
    expect(screen.queryByText('router content')).not.toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /trust and connect/i }))
    expect(await screen.findByText('router content')).toBeInTheDocument()
    expect(calls.filter((c) => c.endsWith('/trust'))).toEqual(['POST /api/routers/r1/trust'])
  })

  it('makes the user confirm a changed host key', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      if (String(input).endsWith('/connect')) {
        return respond(409, { code: 'host_key_mismatch', message: 'changed', expected: 'SHA256:old', actual: 'SHA256:new' })
      }
      return respond(200, router)
    })
    renderGate()
    expect(await screen.findByText('The SSH key of this router changed')).toBeInTheDocument()
    const trust = screen.getByRole('button', { name: /trust the new key/i })
    expect(trust).toBeDisabled()
    fireEvent.click(screen.getByLabelText(/I know why the key changed/i))
    await waitFor(() => expect(trust).toBeEnabled())
  })

  it('offers to edit the router when the login is rejected', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(respond(403, { code: 'router_auth_failed', message: 'rejected the user name or password' }))
    renderGate()
    expect(await screen.findByText('The router rejected the login')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /edit the router/i })).toBeInTheDocument()
  })

  it('shows other failures with a retry', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(respond(502, { code: 'router_unreachable', message: 'Could not connect to 192.0.2.1:22' }))
    renderGate()
    expect(await screen.findByText('Could not use Lab')).toBeInTheDocument()
    expect(screen.getByText('Could not connect to 192.0.2.1:22')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /try again/i })).toBeInTheDocument()
  })

  it('shows what happened step by step when a login fails, so the person can see where it stopped', async () => {
    const log = ['13:55:22.516  Opening a TCP connection to 192.0.2.1:8291', '13:55:32.595  No SSH handshake: Error reading SSH protocol banner']
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(respond(502, { code: 'router_unreachable', message: '8291 is the WinBox port.', log }))
    renderGate()
    expect(await screen.findByText('Connection log')).toBeInTheDocument()
    expect(screen.getByText(/Opening a TCP connection to 192.0.2.1:8291/)).toBeInTheDocument()
    expect(screen.getByText(/No SSH handshake/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /edit the router/i })).toBeInTheDocument()
  })

  it('shows no log section when the answer carries none', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(respond(502, { code: 'router_unreachable', message: 'Could not connect' }))
    renderGate()
    await screen.findByText('Could not use Lab')
    expect(screen.queryByText('Connection log')).not.toBeInTheDocument()
  })
})
