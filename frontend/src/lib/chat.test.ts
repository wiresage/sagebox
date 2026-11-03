import { describe, expect, it } from 'vitest'

import { chatReducer, initialChatState, itemsFromStored, toolTitle, type ChatAction, type ToolItem } from './chat'

function run(...actions: ChatAction[]) {
  return actions.reduce(chatReducer, initialChatState())
}

const event = (e: Record<string, unknown> & { type: string }): ChatAction => ({ type: 'event', event: e })

describe('chatReducer', () => {
  it('builds an assistant message from streamed deltas', () => {
    const state = run(
      { type: 'user', id: 'u1', text: 'hi' },
      event({ type: 'RUN_STARTED' }),
      event({ type: 'TEXT_MESSAGE_START', messageId: 'm1' }),
      event({ type: 'TEXT_MESSAGE_CONTENT', messageId: 'm1', delta: 'Hel' }),
      event({ type: 'TEXT_MESSAGE_CONTENT', messageId: 'm1', delta: 'lo' }),
      event({ type: 'TEXT_MESSAGE_END', messageId: 'm1' }),
      event({ type: 'RUN_FINISHED' }),
    )
    expect(state.items).toEqual([
      { kind: 'user', id: 'u1', text: 'hi' },
      { kind: 'assistant', id: 'm1', text: 'Hello' },
    ])
    expect(state.running).toBe(false)
  })

  it('shows a tool call from start to result and marks errors', () => {
    const state = run(
      event({ type: 'TOOL_CALL_START', toolCallId: 'c1', toolCallName: 'read_menu' }),
      event({ type: 'TOOL_CALL_ARGS', toolCallId: 'c1', delta: '{"menu":"/ip/address"}' }),
      event({ type: 'TOOL_CALL_END', toolCallId: 'c1' }),
      event({ type: 'TOOL_CALL_RESULT', toolCallId: 'c1', content: '[]' }),
      event({ type: 'TOOL_CALL_START', toolCallId: 'c2', toolCallName: 'get_router_info' }),
      event({ type: 'TOOL_CALL_RESULT', toolCallId: 'c2', content: 'Error: unknown router' }),
    )
    const [first, second] = state.items as ToolItem[]
    expect(first).toMatchObject({ name: 'read_menu', state: 'ok', result: '[]' })
    expect(toolTitle(first as ToolItem)).toBe('read_menu /ip/address')
    expect(second).toMatchObject({ state: 'failed', result: 'Error: unknown router' })
  })

  it('keeps status text until the first output and drops it then', () => {
    let state = run(event({ type: 'CUSTOM', name: 'sagebox.status', value: { text: 'Starting the agent runtime.' } }))
    expect(state.status).toBe('Starting the agent runtime.')
    state = chatReducer(state, { type: 'event', event: { type: 'TEXT_MESSAGE_START', messageId: 'm1' } })
    expect(state.status).toBeNull()
  })

  it('turns a run error and a lost connection into error items and stops running', () => {
    const failed = run({ type: 'user', id: 'u', text: 'x' }, event({ type: 'RUN_ERROR', message: 'No key.', code: 'provider_not_ready' }))
    expect(failed.running).toBe(false)
    expect(failed.items.at(-1)).toMatchObject({ kind: 'error', text: 'No key.' })
    const lost = run({ type: 'user', id: 'u', text: 'x' }, { type: 'closed' })
    expect(lost.items.at(-1)).toMatchObject({ kind: 'error', text: 'The connection to SageBox was lost.' })
    expect(chatReducer(initialChatState(), { type: 'closed' }).items).toEqual([]) // closing an idle chat is not an error
  })

  it('ignores events it does not know', () => {
    expect(run(event({ type: 'STATE_SNAPSHOT' }), event({ type: 'CUSTOM', name: 'other', value: 1 })).items).toEqual([])
  })
})

describe('itemsFromStored', () => {
  it('rebuilds a conversation from stored messages', () => {
    const items = itemsFromStored([
      { id: 1, role: 'user', content: 'hi', tool_name: null, payload: null, created_at: '' },
      { id: 2, role: 'tool', content: '[]', tool_name: 'read_menu', payload: { ok: true, arguments: { menu: '/ip/address' } }, created_at: '' },
      { id: 3, role: 'tool', content: 'Error: x', tool_name: 'read_menu', payload: { ok: false, arguments: {} }, created_at: '' },
      { id: 4, role: 'assistant', content: 'Done.', tool_name: null, payload: null, created_at: '' },
      { id: 5, role: 'error', content: 'Boom', tool_name: null, payload: null, created_at: '' },
      { id: 6, role: 'unknown', content: 'skipped', tool_name: null, payload: null, created_at: '' },
    ])
    expect(items.map((i) => i.kind)).toEqual(['user', 'tool', 'tool', 'assistant', 'error'])
    expect(items[1]).toMatchObject({ state: 'ok', args: '{"menu":"/ip/address"}' })
    expect(items[2]).toMatchObject({ state: 'failed' })
  })
})

describe('change cards in a chat', () => {
  it('adds one card per proposed change, once', () => {
    const state = run(
      event({ type: 'CUSTOM', name: 'sagebox.change', value: { change_id: 'c1' } }),
      event({ type: 'CUSTOM', name: 'sagebox.change', value: { change_id: 'c1' } }),
      event({ type: 'CUSTOM', name: 'sagebox.change', value: { change_id: 'c2' } }),
    )
    expect(state.items).toEqual([
      { kind: 'change', id: 'c-c1', changeId: 'c1' },
      { kind: 'change', id: 'c-c2', changeId: 'c2' },
    ])
  })

  it('ignores a change event without an id and restores cards from the stored chat', () => {
    expect(run(event({ type: 'CUSTOM', name: 'sagebox.change', value: {} })).items).toEqual([])
    const items = itemsFromStored([
      { id: 7, role: 'sagebox.change', content: '', tool_name: null, payload: { change_id: 'c9' }, created_at: '' },
      { id: 8, role: 'sagebox.change', content: '', tool_name: null, payload: null, created_at: '' },
    ])
    expect(items).toEqual([{ kind: 'change', id: 's-7', changeId: 'c9' }])
  })
})
