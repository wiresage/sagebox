import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

import { apis, CATALOG_ID } from './apis'
import { GenUiView } from './GenUiView'

type JsonSchema = { properties: Record<string, unknown>; required?: string[] }
const catalog = JSON.parse(readFileSync(resolve(process.cwd(), '../src/sagebox/genui/catalog.json'), 'utf-8')) as {
  catalogId: string
  components: Record<string, JsonSchema>
}

describe('the catalog agrees with the server', () => {
  it('has the same id and the same components', () => {
    expect(CATALOG_ID).toBe(catalog.catalogId)
    expect(Object.keys(apis).sort()).toEqual(Object.keys(catalog.components).sort())
  })

  it.each(Object.entries(apis))('%s has the same properties and required properties as catalog.json', (name, api) => {
    const schema = catalog.components[name]
    expect(schema).toBeDefined()
    const shape = api.schema.shape as Record<string, { isOptional: () => boolean }>
    const server = Object.keys(schema?.properties ?? {}).filter((key) => key !== 'id' && key !== 'component')
    expect(Object.keys(shape).sort()).toEqual(server.sort())
    const requiredHere = Object.entries(shape)
      .filter(([, type]) => !type.isOptional())
      .map(([key]) => key)
    const requiredThere = (schema?.required ?? []).filter((key) => key !== 'id' && key !== 'component')
    expect(requiredHere.sort()).toEqual(requiredThere.sort())
  })

  it('has no property that could carry markup, a style or a link', () => {
    const forbidden = new Set(['html', 'style', 'styles', 'script', 'url', 'href', 'src', 'image', 'icon', 'function', 'functionCall'])
    for (const api of Object.values(apis)) {
      for (const key of Object.keys(api.schema.shape)) expect(forbidden.has(key)).toBe(false)
    }
  })
})

function respond(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

function renderView(messages: unknown[], chatId: string | null = 'chat1') {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <GenUiView title="A view" messages={messages} chatId={chatId} />
    </QueryClientProvider>,
  )
}

function messages(components: unknown[], data?: unknown): unknown[] {
  const surfaceId = 'view-test'
  return [
    { version: 'v0.9', createSurface: { surfaceId, catalogId: CATALOG_ID } },
    { version: 'v0.9', updateComponents: { surfaceId, components } },
    ...(data ? [{ version: 'v0.9', updateDataModel: { surfaceId, path: '/', value: data } }] : []),
  ]
}

afterEach(() => vi.restoreAllMocks())

describe('GenUiView', () => {
  it('draws layout, text, stats and code from the catalog', async () => {
    renderView(
      messages(
        [
          { id: 'root', component: 'Card', title: 'Summary', child: 'body' },
          { id: 'body', component: 'Column', children: ['intro', 'stat', 'code'] },
          { id: 'intro', component: 'Text', text: 'Two **interfaces** are down.' },
          { id: 'stat', component: 'StatCard', label: 'Down', value: { path: '/down' }, hint: 'since boot' },
          { id: 'code', component: 'CodeBlock', code: '/interface print' },
        ],
        { down: '2' },
      ),
    )
    expect(await screen.findByText('Summary')).toBeInTheDocument()
    expect(screen.getByText('interfaces').tagName).toBe('STRONG')
    expect(screen.getByText('2')).toBeInTheDocument()
    expect(screen.getByText('since boot')).toBeInTheDocument()
    expect(screen.getByLabelText('Code')).toHaveTextContent('/interface print')
  })

  it('binds fields to the data model and sends their values with the action', async () => {
    const calls: { url: string; body?: Record<string, unknown> }[] = []
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input)
      const body = typeof init?.body === 'string' ? (JSON.parse(init.body) as Record<string, unknown>) : undefined
      calls.push({ url, body })
      if (url.endsWith('/api/genui/actions')) return respond(200, { change_id: 'c1' })
      if (url.endsWith('/api/changes/c1')) {
        return respond(200, {
          id: 'c1', router_id: 'r1', router_title: 'demo-edge', session_id: null, title: 'Add VLAN 30 on ether1', summary: '',
          commands: '/interface vlan add name=vlan30 vlan-id=30 interface=ether1\n', commands_sha256: 'a'.repeat(64),
          findings: { script: [], router: null, refused: [], unresolved: [] }, needs_confirmation: false, source: 'form',
          status: 'pending', safe_mode: true, output: '', created_at: '', updated_at: '', events: [], seconds_left: null,
        })
      }
      if (url.endsWith('/card')) return respond(200, { nonce: 'n', status: 'pending' })
      return respond(404, {})
    })
    renderView(
      messages(
        [
          { id: 'root', component: 'Column', children: ['name', 'vid', 'iface', 'go'] },
          { id: 'name', component: 'TextField', label: 'Name', value: { path: '/form/name' } },
          { id: 'vid', component: 'TextField', label: 'VLAN ID', value: { path: '/form/vid' }, variant: 'number' },
          { id: 'iface', component: 'SelectField', label: 'Interface', value: { path: '/form/iface' }, options: [{ label: 'ether1', value: 'ether1' }, { label: 'ether2', value: 'ether2' }] },
          { id: 'go-label', component: 'Text', text: 'Propose the change' },
          {
            id: 'go', component: 'Button', variant: 'primary', child: 'go-label',
            action: { event: { name: 'routeros.add_vlan', context: { router: 'demo-edge', name: { path: '/form/name' }, vlan_id: { path: '/form/vid' }, interface: { path: '/form/iface' } } } },
          },
        ],
        { form: { name: 'vlan30', vid: '30', iface: 'ether1' } },
      ),
    )
    const vid = (await screen.findByLabelText('VLAN ID')) as HTMLInputElement
    expect(vid.value).toBe('30')
    fireEvent.change(vid, { target: { value: '31' } })
    await waitFor(() => expect((screen.getByLabelText('VLAN ID') as HTMLInputElement).value).toBe('31'))
    fireEvent.change(screen.getByLabelText('Interface'), { target: { value: 'ether2' } })

    fireEvent.click(screen.getByRole('button', { name: 'Propose the change' }))
    await waitFor(() => expect(calls.some((c) => c.url.endsWith('/api/genui/actions'))).toBe(true))
    const sent = calls.find((c) => c.url.endsWith('/api/genui/actions'))
    expect(sent?.body).toEqual({
      name: 'routeros.add_vlan',
      chat_id: 'chat1',
      context: { router: 'demo-edge', name: 'vlan30', vlan_id: '31', interface: 'ether2' },
    })
    // the change comes back as an approval card under the view, not as something that was applied
    expect(await screen.findByText('Add VLAN 30 on ether1')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Approve and apply in Safe Mode' })).toBeInTheDocument()
  })

  it('shows what the server said when the inputs of an action are not valid', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async () =>
      respond(422, { code: 'invalid_action_inputs', message: 'vlan_id', problems: [{ field: 'vlan_id', message: 'Input should be less than or equal to 4094' }] }),
    )
    renderView(
      messages([
        { id: 'root', component: 'Button', child: 'label', action: { event: { name: 'routeros.set_identity', context: { router: 'demo-edge', name: 'x' } } } },
        { id: 'label', component: 'Text', text: 'Go' },
      ]),
    )
    fireEvent.click(await screen.findByRole('button', { name: 'Go' }))
    expect(await screen.findByText(/vlan_id: Input should be less than or equal to 4094/)).toBeInTheDocument()
  })

  it('draws a live chart from the traffic of an interface', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input)
      if (url.endsWith('/api/routers')) return respond(200, [{ id: 'r1', title: 'demo-edge', host: 'h', port: 22, username: 'a', tags: [], region: null, notes: '', host_key_fingerprint: null, has_password: true, created_at: '', updated_at: '' }])
      if (url.includes('/traffic')) return respond(200, { samples: { ether1: { 'rx-bits-per-second': 2_000_000, 'tx-bits-per-second': 500_000 } }, at: 1 })
      return respond(404, {})
    })
    renderView(
      messages([
        { id: 'root', component: 'LineChart', title: 'ether1 traffic', source: { feed: 'interface-traffic', router: 'demo-edge', interface: 'ether1' }, height: 200 },
      ]),
    )
    expect(await screen.findByText('ether1 traffic')).toBeInTheDocument()
    expect(await screen.findByText(/rx 2\.00 Mbit\/s/)).toBeInTheDocument()
    expect(screen.getByText(/tx 500\.0 kbit\/s/)).toBeInTheDocument()
  })

  it('refuses a component the catalog does not have instead of drawing it', async () => {
    renderView(messages([{ id: 'root', component: 'Image', url: 'http://evil.example/x.png' }]))
    expect(await screen.findByRole('alert')).toHaveTextContent('could not be drawn')
    expect(document.querySelector('img')).toBeNull()
  })

  it('refuses a child that does not exist and a function call', async () => {
    const { unmount } = renderView(messages([{ id: 'root', component: 'Column', children: ['ghost'] }]))
    expect(await screen.findByRole('alert')).toHaveTextContent("names the child 'ghost'")
    unmount()
    renderView(messages([{ id: 'root', component: 'Text', text: { call: 'openUrl', args: { url: 'http://evil.example' } } }]))
    expect(await screen.findByRole('alert')).toHaveTextContent('calls a function')
  })

  it('refuses a property the catalog does not declare', async () => {
    renderView(messages([{ id: 'root', component: 'Text', text: 'hi', style: 'color:red' }]))
    expect(await screen.findByRole('alert')).toHaveTextContent('could not be drawn')
  })
})

describe('Details, the properties of one object', () => {
  it('shows every pair, also a value bound to the data model', async () => {
    renderView(
      messages(
        [
          {
            id: 'root',
            component: 'Details',
            title: 'ether1',
            items: [
              { label: 'MTU', value: 1500 },
              { label: 'Running', value: true },
              { label: 'Comment', value: { path: '/c' } },
              { label: 'Note', value: '<img src=x onerror=alert(1)>' },
            ],
          },
        ],
        { c: 'uplink' },
      ),
    )
    expect(await screen.findByText('ether1')).toBeInTheDocument()
    const values = screen.getAllByRole('definition').map((node) => node.textContent)
    expect(values).toEqual(['1500', 'true', 'uplink', '<img src=x onerror=alert(1)>'])
    expect(document.querySelector('img')).toBeNull()
  })

  it('refuses a pair with anything else in it, a function call above all', () => {
    for (const item of [{ label: 'x', value: 'y', style: 'color:red' }, { label: 'x', value: { call: 'openUrl', args: {} } }, { value: 'y' }]) {
      const { unmount } = renderView(messages([{ id: 'root', component: 'Details', items: [item] }]))
      expect(screen.getByRole('alert')).toHaveTextContent('This view could not be drawn')
      unmount()
    }
  })
})
