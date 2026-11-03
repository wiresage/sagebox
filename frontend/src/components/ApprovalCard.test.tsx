import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'

import type { Change } from '../api/types'
import { ApprovalCard } from './ApprovalCard'

const SHA = 'a'.repeat(64)

function change(overrides: Partial<Change> = {}): Change {
  return {
    id: 'c1',
    router_id: 'r1',
    router_title: 'demo-edge',
    session_id: null,
    title: 'Add VLAN 30',
    summary: 'Guests',
    commands: '/interface vlan add name=vlan30 vlan-id=30 interface=ether1\n',
    commands_sha256: SHA,
    findings: { script: [], router: { ok: true, available: true, message: 'no problems', problems: [] }, refused: [], unresolved: [] },
    needs_confirmation: false,
    source: 'agent',
    status: 'pending',
    safe_mode: true,
    output: '',
    created_at: '2026-11-02T21:00:00+00:00',
    updated_at: '2026-11-02T21:00:00+00:00',
    events: [{ at: '2026-11-02T21:00:00+00:00', kind: 'proposed', detail: 'Checked; waiting for a decision.' }],
    seconds_left: null,
    ...overrides,
  }
}

function respond(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

type Handler = (method: string, url: string, body: Record<string, unknown> | undefined) => Response | undefined

function serve(handler: Handler) {
  const calls: { method: string; url: string; body?: Record<string, unknown> }[] = []
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    const method = init?.method ?? 'GET'
    const url = String(input)
    const body = typeof init?.body === 'string' ? (JSON.parse(init.body) as Record<string, unknown>) : undefined
    calls.push({ method, url, body })
    return handler(method, url, body) ?? respond(404, { code: 'nope', message: 'not found' })
  })
  return calls
}

function renderCard() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <ApprovalCard changeId="c1" />
    </QueryClientProvider>,
  )
}

afterEach(() => vi.restoreAllMocks())

describe('ApprovalCard', () => {
  it('shows the exact commands and the checks, and approves with the nonce and the hash', async () => {
    const calls = serve((method, url) => {
      if (method === 'GET' && url.endsWith('/api/changes/c1')) return respond(200, change())
      if (url.endsWith('/card')) return respond(200, { ...change(), nonce: 'nonce-1' })
      if (url.endsWith('/approve')) return respond(200, change({ status: 'applying' }))
      return undefined
    })
    renderCard()

    expect(await screen.findByText('Add VLAN 30')).toBeInTheDocument()
    expect(screen.getByLabelText('Commands, exactly as they will run')).toHaveTextContent('/interface vlan add name=vlan30 vlan-id=30 interface=ether1')
    expect(screen.getByText("The router's own check: no problems")).toBeInTheDocument()
    expect(screen.getByText(/bound to the hash of these exact commands: aaaaaaaaaaaa/)).toBeInTheDocument()

    const approve = screen.getByRole('button', { name: 'Approve and apply in Safe Mode' })
    await waitFor(() => expect(approve).toBeEnabled())
    fireEvent.click(approve)

    await waitFor(() => expect(calls.some((c) => c.url.endsWith('/approve'))).toBe(true))
    const sent = calls.find((c) => c.url.endsWith('/approve'))
    expect(sent?.body).toEqual({ nonce: 'nonce-1', sha256: SHA })
    expect(await screen.findByText(/Applying\.\.\./)).toBeInTheDocument()
  })

  it('needs the typed phrase before commands that could not be checked can be approved', async () => {
    const calls = serve((method, url) => {
      const unsure = change({ needs_confirmation: true, findings: { ...change().findings, unresolved: [1] } })
      if (method === 'GET' && url.endsWith('/api/changes/c1')) return respond(200, unsure)
      if (url.endsWith('/card')) return respond(200, { ...unsure, nonce: 'nonce-2' })
      if (url.endsWith('/approve')) return respond(200, change({ status: 'applying' }))
      return undefined
    })
    renderCard()

    const approve = await screen.findByRole('button', { name: 'Approve and apply in Safe Mode' })
    expect(approve).toBeDisabled()
    fireEvent.change(screen.getByRole('textbox'), { target: { value: 'i understand' } })
    await waitFor(() => expect(approve).toBeEnabled())
    fireEvent.click(approve)
    await waitFor(() => expect(calls.find((c) => c.url.endsWith('/approve'))?.body).toEqual({ nonce: 'nonce-2', sha256: SHA, confirmation: 'i understand' }))
  })

  it('shows the countdown of an applied change and keeps it on request', async () => {
    const calls = serve((method, url) => {
      if (method === 'GET' && url.endsWith('/api/changes/c1')) return respond(200, change({ status: 'applied', seconds_left: 95 }))
      if (url.endsWith('/keep')) return respond(200, change({ status: 'committed', events: [{ at: '2026-11-02T21:01:00+00:00', kind: 'committed', detail: 'Kept at this computer.' }] }))
      return undefined
    })
    renderCard()

    expect(await screen.findByText('1:35')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Keep' }))
    await waitFor(() => expect(calls.some((c) => c.url.endsWith('/keep'))).toBe(true))
    expect((await screen.findAllByText('Kept at this computer.')).length).toBeGreaterThan(0) // the result line and the history
    expect(screen.queryByRole('button', { name: 'Keep' })).not.toBeInTheDocument()
  })

  it('reports a stale card and asks for a fresh one', async () => {
    let cards = 0
    serve((method, url) => {
      if (method === 'GET' && url.endsWith('/api/changes/c1')) return respond(200, change())
      if (url.endsWith('/card')) {
        cards += 1
        return respond(200, { ...change(), nonce: `nonce-${cards}` })
      }
      if (url.endsWith('/approve')) return respond(409, { code: 'stale_card', message: 'This card is out of date. Reload it and read the commands again before approving.' })
      return undefined
    })
    renderCard()

    const approve = await screen.findByRole('button', { name: 'Approve and apply in Safe Mode' })
    await waitFor(() => expect(approve).toBeEnabled())
    fireEvent.click(approve)
    expect(await screen.findByText(/out of date/)).toBeInTheDocument()
    await waitFor(() => expect(cards).toBe(2)) // a new card was fetched
  })

  it('shows a refused or failed change without any button', async () => {
    serve(() =>
      respond(
        200,
        change({
          status: 'failed',
          events: [{ at: '2026-11-02T21:02:00+00:00', kind: 'failed', detail: 'A command was refused: line 2. Safe Mode reverted the earlier ones.' }],
          output: '#line 2\nScript Error: input does not match any value of interface',
        }),
      ),
    )
    renderCard()
    expect((await screen.findAllByText(/Safe Mode reverted the earlier ones/)).length).toBeGreaterThan(0)
    expect(screen.queryByRole('button', { name: /Approve|Keep|Reject/ })).not.toBeInTheDocument()
  })
})
