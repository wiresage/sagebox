import { useQueryClient } from '@tanstack/react-query'
import { lazy, Suspense, useEffect, useReducer, useRef, useState } from 'react'

import { api, describeError } from '../api/client'
import { agentKeys, useChat, useChats, useDeleteChat, useProviders, useSession } from '../api/hooks'
import type { ChatSummary } from '../api/types'
import { chatReducer, initialChatState, itemsFromStored, toolTitle, type ChatItem, type ToolItem } from '../lib/chat'
import { href } from '../lib/route'
import { ApprovalCard } from './ApprovalCard'
import { Dialog } from './Dialog'
import { Icon } from './Icon'
import { Markdown } from './Markdown'

// The A2UI renderer and the component catalog are large and only a generated view needs them.
const GenUiView = lazy(() => import('../genui/GenUiView').then((module) => ({ default: module.GenUiView })))

const LAST_CHAT = 'sagebox.chat'
const EXAMPLES = ['What is the state of this router?', 'Check the firewall input chain for gaps', 'Which interfaces have errors?']

function readLastChat(): string | null {
  try {
    return window.localStorage.getItem(LAST_CHAT)
  } catch {
    return null
  }
}

function rememberChat(id: string | null) {
  try {
    if (id) window.localStorage.setItem(LAST_CHAT, id)
    else window.localStorage.removeItem(LAST_CHAT)
  } catch {
    // remembering the last chat is a convenience only
  }
}

function socketUrl(chatId: string): string {
  return `${window.location.origin.replace(/^http/, 'ws')}/ws/chat/${encodeURIComponent(chatId)}`
}

function pretty(args: string): string {
  try {
    return JSON.stringify(JSON.parse(args || '{}'), null, 2)
  } catch {
    return args
  }
}

function clip(text: string, limit = 3000): string {
  return text.length > limit ? `${text.slice(0, limit)}\n... ${text.length - limit} more characters` : text
}

function ToolView({ item }: { item: ToolItem }) {
  return (
    <details className={`tool ${item.state}`}>
      <summary>
        <span className="tool-dot" aria-hidden="true" />
        <span className="mono">{toolTitle(item)}</span>
        <span className="muted">{item.state === 'running' ? 'running' : item.state === 'failed' ? 'failed' : 'done'}</span>
      </summary>
      <pre>{pretty(item.args)}</pre>
      {item.result !== null ? <pre>{clip(item.result)}</pre> : null}
    </details>
  )
}

function ItemView({ item, chatId }: { item: ChatItem; chatId: string | null }) {
  switch (item.kind) {
    case 'user':
      return <div className="msg user">{item.text}</div>
    case 'assistant':
      return item.text ? (
        <div className="msg assistant">
          <Markdown text={item.text} />
        </div>
      ) : null
    case 'tool':
      return <ToolView item={item} />
    case 'change':
      return <ApprovalCard changeId={item.changeId} />
    case 'ui':
      return (
        <Suspense fallback={<p className="muted">Drawing the view...</p>}>
          <GenUiView title={item.title} messages={item.messages} chatId={chatId} />
        </Suspense>
      )
    case 'error':
      return (
        <div className="msg error" role="alert">
          {item.text}
        </div>
      )
  }
}

function ChatSession({
  chatId,
  initial,
  routerId,
  ready,
  onCreated,
}: {
  chatId: string | null
  initial: ChatItem[]
  routerId: string | null
  ready: boolean
  onCreated: (id: string) => void
}) {
  const client = useQueryClient()
  const [state, dispatch] = useReducer(chatReducer, initial, initialChatState)
  const [draft, setDraft] = useState('')
  const socket = useRef<{ id: string; ws: WebSocket } | null>(null)
  const sent = useRef(0)
  const log = useRef<HTMLDivElement>(null)
  const stick = useRef(true)

  useEffect(() => () => socket.current?.ws.close(), [])

  // Keep the newest message in view while the person has not scrolled up. A view that loads late makes the log taller after
  // the message arrived, so the log is watched for growth as well as for new messages.
  useEffect(() => {
    const element = log.current
    if (!element) return
    const onScroll = () => {
      stick.current = element.scrollHeight - element.scrollTop - element.clientHeight < 80
    }
    element.addEventListener('scroll', onScroll)
    const content = element.firstElementChild
    const observer = typeof ResizeObserver === 'undefined' || !content ? null : new ResizeObserver(() => {
      if (stick.current) element.scrollTop = element.scrollHeight
    })
    if (content) observer?.observe(content)
    return () => {
      element.removeEventListener('scroll', onScroll)
      observer?.disconnect()
    }
  }, [])
  useEffect(() => {
    if (stick.current && log.current) log.current.scrollTop = log.current.scrollHeight
  }, [state.items, state.status])

  async function open(id: string): Promise<WebSocket> {
    const existing = socket.current
    if (existing && existing.id === id && existing.ws.readyState === WebSocket.OPEN) return existing.ws
    existing?.ws.close()
    const ws = new WebSocket(socketUrl(id))
    ws.onmessage = (message) => {
      try {
        const event = JSON.parse(String(message.data)) as { type: string }
        dispatch({ type: 'event', event })
        if (event.type === 'RUN_FINISHED' || event.type === 'RUN_ERROR') void client.invalidateQueries({ queryKey: agentKeys.chats })
      } catch {
        // a frame that is not JSON is not ours
      }
    }
    ws.onclose = () => {
      if (socket.current?.ws === ws) dispatch({ type: 'closed' })
    }
    socket.current = { id, ws }
    await new Promise<void>((resolve, reject) => {
      ws.onopen = () => resolve()
      ws.onerror = () => reject(new Error('Could not connect to SageBox.'))
    })
    return ws
  }

  async function send(raw: string) {
    const text = raw.trim()
    if (!text || state.running || !ready) return
    setDraft('')
    stick.current = true
    sent.current += 1
    dispatch({ type: 'user', id: `u-${sent.current}`, text })
    try {
      let id = chatId
      if (id === null) {
        id = (await api.post<ChatSummary>('/api/chats', {})).id
        onCreated(id)
      }
      const ws = await open(id)
      ws.send(JSON.stringify({ type: 'send', text, router_id: routerId }))
      void client.invalidateQueries({ queryKey: agentKeys.chats })
    } catch (error) {
      dispatch({ type: 'event', event: { type: 'RUN_ERROR', message: describeError(error) } })
    }
  }

  function stop() {
    socket.current?.ws.send(JSON.stringify({ type: 'cancel' }))
  }

  return (
    <>
      <div className="chat-log" ref={log}>
        <div className="chat-log-inner" aria-live="polite">
        {state.items.length === 0 ? (
          <div className="chat-empty">
            <p>Ask about your routers. The assistant reads them with read-only tools and the RouterOS knowledge bundled with SageBox.</p>
            <div className="chips">
              {EXAMPLES.map((example) => (
                <button key={example} type="button" className="chip-button" disabled={!ready} onClick={() => void send(example)}>
                  {example}
                </button>
              ))}
            </div>
          </div>
        ) : null}
        {state.items.map((item) => (
          <ItemView key={`${item.kind}-${item.id}`} item={item} chatId={chatId} />
        ))}
        {state.status ? <div className="chat-status">{state.status}</div> : null}
        {state.running && !state.status ? <div className="chat-status">Working...</div> : null}
        </div>
      </div>
      <form
        className="chat-composer"
        onSubmit={(event) => {
          event.preventDefault()
          void send(draft)
        }}
      >
        <textarea
          value={draft}
          rows={2}
          aria-label="Message"
          placeholder={ready ? 'Ask about your routers...' : 'Set up a provider first'}
          disabled={!ready}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
              event.preventDefault()
              void send(draft)
            }
          }}
        />
        {state.running ? (
          <button type="button" onClick={stop}>
            Stop
          </button>
        ) : (
          <button type="submit" className="primary" disabled={!ready || draft.trim() === ''}>
            Send
          </button>
        )}
      </form>
    </>
  )
}

function ChatLoader({
  chatId,
  fresh,
  routerId,
  ready,
  onCreated,
  onNew,
}: {
  chatId: string | null
  fresh: boolean
  routerId: string | null
  ready: boolean
  onCreated: (id: string) => void
  onNew: () => void
}) {
  const history = useChat(fresh ? null : chatId)
  if (chatId !== null && !fresh) {
    if (history.isError) {
      return (
        <div className="chat-empty">
          <p className="error-text">{describeError(history.error)}</p>
          <button type="button" onClick={onNew}>
            Start a new chat
          </button>
        </div>
      )
    }
    if (!history.data) return <p className="muted chat-empty">Loading...</p>
  }
  return (
    <ChatSession
      chatId={chatId}
      initial={history.data ? itemsFromStored(history.data.messages) : []}
      routerId={routerId}
      ready={ready}
      onCreated={onCreated}
    />
  )
}

export function ChatPanel({ routerId, onClose }: { routerId: string | null; onClose: () => void }) {
  const providers = useProviders()
  const session = useSession()
  const chats = useChats()
  const remove = useDeleteChat()
  const [view, setView] = useState({ chatId: readLastChat(), epoch: 0, fresh: false })
  const [confirming, setConfirming] = useState(false)

  const active = providers.data?.providers.find((p) => p.id === providers.data?.active)
  const problem = active && !active.ready && !session.data?.demo ? active.problem : null
  const known = chats.data?.some((c) => c.id === view.chatId) ?? false

  function select(chatId: string | null) {
    rememberChat(chatId)
    setView((current) => ({ chatId, epoch: current.epoch + 1, fresh: false }))
  }

  function created(chatId: string) {
    rememberChat(chatId)
    setView((current) => ({ ...current, chatId, fresh: true }))
  }

  return (
    <aside className="chat" aria-label="Assistant">
      <header className="chat-head">
        <h2>Assistant</h2>
        <span className="spacer" />
        <select aria-label="Chat history" value={view.chatId ?? ''} onChange={(event) => select(event.target.value || null)}>
          <option value="">New chat</option>
          {view.chatId && !known ? <option value={view.chatId}>This chat</option> : null}
          {(chats.data ?? []).map((chat) => (
            <option key={chat.id} value={chat.id}>
              {chat.title}
            </option>
          ))}
        </select>
        <button type="button" className="icon-button" aria-label="New chat" title="New chat" onClick={() => select(null)}>
          <Icon name="plus" />
        </button>
        <button
          type="button"
          className="icon-button"
          aria-label="Delete this chat"
          title="Delete this chat"
          disabled={view.chatId === null}
          onClick={() => setConfirming(true)}
        >
          <Icon name="trash" />
        </button>
        <button type="button" className="icon-button" aria-label="Close the assistant" title="Close" onClick={onClose}>
          <Icon name="x" />
        </button>
      </header>
      {problem ? (
        <div className="chat-banner">
          {problem} <a href={href.settings()}>Open settings</a>
        </div>
      ) : null}
      <ChatLoader
        key={view.epoch}
        chatId={view.chatId}
        fresh={view.fresh}
        routerId={routerId}
        ready={!problem}
        onCreated={created}
        onNew={() => select(null)}
      />
      {confirming && view.chatId ? (
        <Dialog title="Delete this chat?" onClose={() => setConfirming(false)}>
          <p>The messages of this chat are removed from this computer. Changes that were applied to routers stay in the history.</p>
          <div className="actions end">
            <button type="button" onClick={() => setConfirming(false)}>
              Cancel
            </button>
            <button
              type="button"
              className="danger"
              onClick={() => {
                const id = view.chatId
                setConfirming(false)
                if (id) remove.mutate(id, { onSuccess: () => select(null) })
              }}
            >
              Delete
            </button>
          </div>
        </Dialog>
      ) : null}
    </aside>
  )
}
