/** What a chat shows, built from the AG-UI events the server streams. Pure, so it can be tested without a socket. */

import type { StoredMessage } from '../api/types'

export type ToolState = 'running' | 'ok' | 'failed'

export type ToolItem = { kind: 'tool'; id: string; name: string; args: string; result: string | null; state: ToolState }

export type ChatItem =
  | { kind: 'user'; id: string; text: string; at?: string; messageId?: number }
  | { kind: 'assistant'; id: string; text: string; at?: string; messageId?: number }
  | ToolItem
  | { kind: 'note'; id: string; text: string }
  | { kind: 'error'; id: string; text: string }
  | { kind: 'change'; id: string; changeId: string }
  | { kind: 'ui'; id: string; title: string; messages: unknown[] }

export type ChatState = { items: ChatItem[]; running: boolean; status: string | null }

export type WireEvent = { type: string } & Record<string, unknown>

export type ChatAction =
  | { type: 'user'; id: string; text: string; at?: string }
  | { type: 'event'; event: WireEvent }
  | { type: 'closed' }
  | { type: 'replace'; items: ChatItem[] }
  | { type: 'note'; id: string; text: string }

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
    case 'CUSTOM': {
      const value = (event.value ?? {}) as { text?: unknown; change_id?: unknown; title?: unknown; surface_id?: unknown; messages?: unknown }
      if (event.name === 'sagebox.status') return { ...state, status: text(value.text) || null }
      if (event.name === 'sagebox.change' && text(value.change_id)) {
        const changeId = text(value.change_id)
        if (state.items.some((item) => item.kind === 'change' && item.changeId === changeId)) return state
        return { ...state, status: null, items: [...state.items, { kind: 'change', id: `c-${changeId}`, changeId }] }
      }
      if (event.name === 'sagebox.ui' && Array.isArray(value.messages)) {
        const id = `ui-${text(value.surface_id) || state.items.length}`
        if (state.items.some((item) => item.id === id)) return state
        return { ...state, status: null, items: [...state.items, { kind: 'ui', id, title: text(value.title), messages: value.messages }] }
      }
      return state
    }
    default:
      return state
  }
}

export function chatReducer(state: ChatState, action: ChatAction): ChatState {
  switch (action.type) {
    case 'user':
      return {
        ...state,
        running: true,
        items: [...state.items, action.at ? { kind: 'user', id: action.id, text: action.text, at: action.at } : { kind: 'user', id: action.id, text: action.text }],
      }
    case 'replace':
      return { ...state, items: action.items }
    case 'note':
      return { ...state, items: [...state.items, { kind: 'note', id: action.id, text: action.text }] }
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
    if (message.role === 'user') items.push({ kind: 'user', id, text: message.content, at: message.created_at, messageId: message.id })
    else if (message.role === 'assistant') items.push({ kind: 'assistant', id, text: message.content, at: message.created_at, messageId: message.id })
    else if (message.role === 'error') items.push({ kind: 'error', id, text: message.content })
    else if (message.role === 'sagebox.change' && typeof message.payload?.change_id === 'string')
      items.push({ kind: 'change', id, changeId: message.payload.change_id })
    else if (message.role === 'sagebox.ui' && Array.isArray(message.payload?.messages))
      items.push({ kind: 'ui', id, title: String(message.payload.title ?? ''), messages: message.payload.messages })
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

/** The surface id of a generated view: the same for the streamed item and the stored one, so the view is not redrawn when the chat is reloaded. */
export function surfaceIdOf(messages: unknown[]): string {
  for (const message of messages) {
    const surface = (message as { createSurface?: { surfaceId?: unknown } })?.createSurface
    if (typeof surface?.surfaceId === 'string') return surface.surfaceId
  }
  return ''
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
