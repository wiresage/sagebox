import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'

import { CATALOG_ID } from './apis'
import { GenUiView } from './GenUiView'

type Call = { url: string; body?: Record<string, unknown> }

function respond(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

function renderView(components: unknown[], live = true) {
  const surfaceId = 'view-test'
  const messages = [
    { version: 'v0.9', createSurface: { surfaceId, catalogId: CATALOG_ID } },
    { version: 'v0.9', updateComponents: { surfaceId, components } },
  ]
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <GenUiView title="A view" messages={messages} chatId="chat1" live={live} />
    </QueryClientProvider>,
  )
}

const routerRow = {
  id: 'r1', title: 'demo-edge', host: 'h', port: 22, username: 'a', tags: [], region: null, notes: '',
  host_key_fingerprint: null, has_password: true, created_at: '', updated_at: '',
}

const addressTable = {
  spec: {
    name: 'ip-addresses', title: 'IP addresses', group: 'IP', menu: '/ip/address', description: '', limit: 2000, tail: false,
    columns: [
      { key: 'address', title: 'Address', kind: 'mono' },
      { key: 'interface', title: 'Interface', kind: 'text' },
      { key: 'comment', title: 'Comment', kind: 'text' },
    ],
    edit: {
      can_add: true,
      can_remove: true,
      can_toggle: true,
      fields: [
        { name: 'address', label: 'Address', kind: 'ipv4cidr', options: [], required: true },
        { name: 'interface', label: 'Interface', kind: 'name', options: [], required: true },
        { name: 'comment', label: 'Comment', kind: 'text', options: [], required: false },
      ],
    },
  },
  total: 2,
  truncated: false,
  fetched_at: 1,
  rows: [
    { '.id': '*1', address: '192.168.88.1/24', interface: 'ether1', comment: 'lan', disabled: false },
    { '.id': '*2', address: '10.0.0.2/30', interface: 'ether2', comment: '', disabled: true },
  ],
}

const editable = [{ id: 'root', component: 'DataTable', editable: true, source: { feed: 'table', router: 'demo-edge', table: 'ip-addresses' } }]

function serve(calls: Call[], actionAnswer: () => Response = () => respond(200, { change_id: 'c9' })) {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    const url = String(input)
    const body = typeof init?.body === 'string' ? (JSON.parse(init.body) as Record<string, unknown>) : undefined
    calls.push({ url, body })
    if (url.endsWith('/api/routers')) return respond(200, [routerRow])
    if (url.includes('/tables/ip-addresses')) return respond(200, addressTable)
    if (url.endsWith('/api/genui/actions')) return actionAnswer()
    return respond(404, {})
  })
}

const actionCalls = (calls: Call[]) => calls.filter((c) => c.url.endsWith('/api/genui/actions'))

afterEach(() => vi.restoreAllMocks())

describe('an editable table in a generated view', () => {
  it('names a row by its name alone when it has one', async () => {
    const calls: Call[] = []
    const spec = {
      ...addressTable.spec,
      columns: [{ key: 'name', title: 'Name', kind: 'text' }, { key: 'mtu', title: 'MTU', kind: 'number' }],
      edit: {
        ...addressTable.spec.edit,
        fields: [
          { name: 'name', label: 'Name', kind: 'name', options: [], required: false },
          { name: 'mtu', label: 'MTU', kind: 'int', options: [], required: false },
        ],
      },
    }
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      calls.push({ url: String(input), body: undefined })
      if (String(input).endsWith('/api/routers')) return respond(200, [routerRow])
      return respond(200, { ...addressTable, spec, rows: [{ '.id': '*1', name: 'ether1', mtu: 1500 }] })
    })
    renderView(editable)
    await screen.findByText('ether1')
    fireEvent.click(screen.getByRole('button', { name: 'Edit' }))
    expect(await screen.findByText('Change ether1')).toBeInTheDocument()
  })

  it('lets the person change a row, and sends only what they changed', async () => {
    const calls: Call[] = []
    serve(calls)
    renderView(editable)
    await screen.findByText('192.168.88.1/24')
    fireEvent.click(screen.getAllByRole('button', { name: 'Edit' })[0] as HTMLElement)
    const comment = (await screen.findByLabelText('Comment')) as HTMLInputElement
    expect(comment.value).toBe('lan')
    expect((screen.getByLabelText('Interface') as HTMLInputElement).value).toBe('ether1')
    fireEvent.change(comment, { target: { value: 'uplink' } })
    fireEvent.click(screen.getByRole('button', { name: 'Propose the change' }))
    await waitFor(() => expect(actionCalls(calls)).toHaveLength(1))
    expect(actionCalls(calls)[0]?.body).toEqual({
      name: 'routeros.edit_row',
      chat_id: 'chat1',
      context: { router: 'demo-edge', table: 'ip-addresses', op: 'set', id: '*1', values: { comment: 'uplink' }, label: '192.168.88.1/24 ether1' },
    })
  })

  it('adds, switches and removes rows through the same action', async () => {
    const calls: Call[] = []
    serve(calls)
    renderView(editable)
    await screen.findByText('10.0.0.2/30')
    fireEvent.click(screen.getByRole('button', { name: 'Enable' })) // the second row is disabled
    fireEvent.click(screen.getByRole('button', { name: 'Disable' })) // the first one is not
    fireEvent.click(screen.getAllByRole('button', { name: 'Remove' })[1] as HTMLElement)
    await waitFor(() => expect(actionCalls(calls)).toHaveLength(3))
    const ops = actionCalls(calls).map((c) => {
      const context = c.body?.context as Record<string, unknown>
      return [context.op, context.id]
    })
    expect(ops).toEqual([['enable', '*2'], ['disable', '*1'], ['remove', '*2']])

    fireEvent.click(screen.getByRole('button', { name: 'Add' }))
    fireEvent.change(await screen.findByLabelText(/^Address/), { target: { value: '10.9.9.1/24' } })
    fireEvent.change(screen.getByLabelText(/^Interface/), { target: { value: 'ether3' } })
    fireEvent.click(screen.getByRole('button', { name: 'Propose the change' }))
    await waitFor(() => expect(actionCalls(calls)).toHaveLength(4))
    expect(actionCalls(calls)[3]?.body?.context).toMatchObject({ op: 'add', values: { address: '10.9.9.1/24', interface: 'ether3' } })
  })

  it('keeps the form open and says why when the server refuses the values', async () => {
    serve([], () => respond(422, { code: 'invalid_action_inputs', message: 'x', problems: [{ field: 'inputs', message: 'Address must include the prefix length' }] }))
    renderView(editable)
    await screen.findByText('192.168.88.1/24')
    fireEvent.click(screen.getAllByRole('button', { name: 'Edit' })[0] as HTMLElement)
    fireEvent.change(await screen.findByLabelText('Comment'), { target: { value: 'x' } })
    fireEvent.click(screen.getByRole('button', { name: 'Propose the change' }))
    expect(await screen.findByText(/Address must include the prefix length/)).toBeInTheDocument()
    expect(screen.getByRole('dialog')).toBeInTheDocument()
  })

  it('shows no edit buttons unless the view asks for them', async () => {
    serve([])
    renderView([{ id: 'root', component: 'DataTable', source: { feed: 'table', router: 'demo-edge', table: 'ip-addresses' } }])
    await screen.findByText('192.168.88.1/24')
    expect(screen.queryByRole('button', { name: 'Edit' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Add' })).toBeNull()
  })
})

describe('a modal in a generated view', () => {
  it('opens its content from a button and closes when the content proposes a change', async () => {
    serve([])
    renderView([
      { id: 'root', component: 'Modal', label: 'Open the list', title: 'Addresses', child: 'table' },
      { id: 'table', component: 'DataTable', editable: true, source: { feed: 'table', router: 'demo-edge', table: 'ip-addresses' } },
    ])
    expect(screen.queryByRole('dialog')).toBeNull()
    fireEvent.click(await screen.findByRole('button', { name: 'Open the list' }))
    expect(await screen.findByRole('dialog', { name: 'Addresses' })).toBeInTheDocument()
    await screen.findByText('192.168.88.1/24')
    fireEvent.click(screen.getByRole('button', { name: 'Disable' }))
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Addresses' })).toBeNull()) // the approval card is in view now
  })

  it('does not open again when the chat is read back later', async () => {
    serve([])
    renderView([
      { id: 'root', component: 'Modal', label: 'Show it', open: true, child: 'note' },
      { id: 'note', component: 'Text', text: 'Shown at once' },
    ], false)
    const button = await screen.findByRole('button', { name: 'Show it' })
    expect(screen.queryByRole('dialog')).toBeNull() // closed until the person opens it
    fireEvent.click(button)
    expect(await screen.findByRole('dialog')).toBeInTheDocument()
  })

  it('opens at once when asked to', async () => {
    serve([])
    renderView([
      { id: 'root', component: 'Modal', label: 'Show it', open: true, child: 'note' },
      { id: 'note', component: 'Text', text: 'Shown at once' },
    ])
    expect(await screen.findByRole('dialog', { name: 'Show it' })).toHaveTextContent('Shown at once')
  })
})
