/** What a chat shows, built from the AG-UI events the server streams. Pure, so it can be tested without a socket. */

import type { StoredMessage } from '../api/types'

export type ToolState = 'running' | 'ok' | 'failed'

export type ToolItem = { kind: 'tool'; id: string; name: string; args: string; result: string | null; state: ToolState }

export type ChatItem =
  | { kind: 'user'; id: string; text: string }
  | { kind: 'assistant'; id: string; text: string }
  | ToolItem
  | { kind: 'error'; id: string; text: string }

export type ChatState = { items: ChatItem[]; running: boolean; status: string | null }

export type WireEvent = { type: string } & Record<string, unknown>

export type ChatAction = { type: 'user'; id: string; text: string } | { type: 'event'; event: WireEvent } | { type: 'closed' }

export function initialChatState(items: ChatItem[] = []): ChatState {
  return { items, running: false, status: null }
}

function text(value: unknown): string {
  return typeof value === 'string' ? value : ''
}

function patch(items: ChatItem[], id: string, kind: ChatItem['kind'], change: (item: ChatItem) => ChatItem): ChatItem[] {
  return items.map((item) => (item.id === id && item.kind === kind ? change(item) : item))
}

function withError(state: ChatState, message: string): ChatState {
  return { items: [...state.items, { kind: 'error', id: `e-${state.items.length}`, text: message }], running: false, status: null }
}

function applyEvent(state: ChatState, event: WireEvent): ChatState {
  switch (event.type) {
    case 'RUN_STARTED':
      return { ...state, running: true, status: null }
    case 'RUN_FINISHED':
      return { ...state, running: false, status: null }
    case 'RUN_ERROR':
      return withError(state, text(event.message) || 'The run failed.')
    case 'TEXT_MESSAGE_START':
      return { ...state, status: null, items: [...state.items, { kind: 'assistant', id: text(event.messageId), text: '' }] }
    case 'TEXT_MESSAGE_CONTENT':
      return {
        ...state,
        items: patch(state.items, text(event.messageId), 'assistant', (item) =>
          item.kind === 'assistant' ? { ...item, text: item.text + text(event.delta) } : item,
        ),
      }
    case 'TOOL_CALL_START':
      return {
        ...state,
        status: null,
        items: [
          ...state.items,
          { kind: 'tool', id: text(event.toolCallId), name: text(event.toolCallName), args: '', result: null, state: 'running' },
        ],
      }
    case 'TOOL_CALL_ARGS':
      return {
        ...state,
        items: patch(state.items, text(event.toolCallId), 'tool', (item) =>
          item.kind === 'tool' ? { ...item, args: item.args + text(event.delta) } : item,
        ),
      }
    case 'TOOL_CALL_RESULT': {
      const result = text(event.content)
      return {
        ...state,
        items: patch(state.items, text(event.toolCallId), 'tool', (item) =>
          item.kind === 'tool' ? { ...item, result, state: result.startsWith('Error: ') ? 'failed' : 'ok' } : item,
        ),
      }
    }
    case 'CUSTOM':
      return event.name === 'sagebox.status'
        ? { ...state, status: text((event.value as { text?: unknown } | null)?.text) || null }
        : state
    default:
      return state
  }
}

export function chatReducer(state: ChatState, action: ChatAction): ChatState {
  switch (action.type) {
    case 'user':
      return { ...state, running: true, items: [...state.items, { kind: 'user', id: action.id, text: action.text }] }
    case 'event':
      return applyEvent(state, action.event)
    case 'closed':
      return state.running ? withError(state, 'The connection to SageBox was lost.') : state
  }
}

export function itemsFromStored(messages: StoredMessage[]): ChatItem[] {
  const items: ChatItem[] = []
  for (const message of messages) {
    const id = `s-${message.id}`
    if (message.role === 'user') items.push({ kind: 'user', id, text: message.content })
    else if (message.role === 'assistant') items.push({ kind: 'assistant', id, text: message.content })
    else if (message.role === 'error') items.push({ kind: 'error', id, text: message.content })
    else if (message.role === 'tool') {
      const payload = message.payload ?? {}
      items.push({
        kind: 'tool',
        id,
        name: message.tool_name ?? 'tool',
        args: JSON.stringify(payload.arguments ?? {}),
        result: message.content,
        state: payload.ok === false ? 'failed' : 'ok',
      })
    }
  }
  return items
}

/** One line for a tool call: its name and the most telling argument. */
export function toolTitle(item: ToolItem): string {
  let args: Record<string, unknown> = {}
  try {
    const parsed: unknown = JSON.parse(item.args || '{}')
    if (parsed && typeof parsed === 'object') args = parsed as Record<string, unknown>
  } catch {
    // arguments still streaming: show the name only
  }
  const detail = [args.menu, args.skill, args.path, args.router, args.device].find((value) => typeof value === 'string' && value !== '')
  return typeof detail === 'string' ? `${item.name} ${detail}` : item.name
}
