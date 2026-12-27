import { useQueryClient } from '@tanstack/react-query'
import { lazy, Suspense, useEffect, useReducer, useRef, useState, type ReactNode } from 'react'

import { api, ApiError, describeError } from '../api/client'
import { agentKeys, useChat, useChats, useDeleteChat, useProviders, useRouters, useSession } from '../api/hooks'
import type { ChatDetail, ChatSummary } from '../api/types'
import { chatReducer, initialChatState, itemsFromStored, surfaceIdOf, toolTitle, type ChatItem, type ToolItem } from '../lib/chat'
import { CHAT_DEFAULT_WIDTH, CHAT_MIN_WIDTH, clampChatWidth } from '../lib/chatWidth'
import { helpText, matchCommands, usageText, type SlashCommand } from '../lib/commands'
import { href } from '../lib/route'
import { formatWhen, fullWhen } from '../lib/when'
import { ApprovalCard } from './ApprovalCard'
import { Dialog } from './Dialog'
import { Icon } from './Icon'
import { LazyMarkdown } from './LazyMarkdown'
import { ModelBar } from './ModelBar'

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

type Said = Extract<ChatItem, { kind: 'user' | 'assistant' }>

type MessageHandlers = {
  onMenu: (x: number, y: number, item: Said) => void
  onCopy: (item: Said) => void
  onRewind: (item: Said, edit: boolean) => void
  busy: boolean
}

/** A message of the person or of the assistant. On hover it shows when it was written, and offers copy and rewind. */
function Message({ item, handlers }: { item: Said; handlers: MessageHandlers }) {
  const canRewind = item.messageId !== undefined && !handlers.busy
  return (
    <div
      className={`msg-wrap ${item.kind}`}
      onContextMenu={(event) => {
        event.preventDefault()
        handlers.onMenu(event.clientX, event.clientY, item)
      }}
    >
      {item.kind === 'user' ? (
        <div className="msg user">{item.text}</div>
      ) : item.text ? (
        <div className="msg assistant">
          <LazyMarkdown text={item.text} />
        </div>
      ) : null}
      {item.at ? (
        <div className="msg-meta">
          <time dateTime={item.at} title={fullWhen(item.at)}>
            {formatWhen(item.at)}
          </time>
          <button type="button" className="icon-button" aria-label="Copy" title="Copy" onClick={() => handlers.onCopy(item)}>
            <Icon name="copy" size={14} />
          </button>
          <button
            type="button"
            className="icon-button"
            aria-label="Rewind from here"
            title="Rewind from here: remove everything after this message"
            disabled={!canRewind}
            onClick={() => handlers.onRewind(item, false)}
          >
            <Icon name="rewind" size={14} />
          </button>
        </div>
      ) : null}
    </div>
  )
}

function ItemView({ item, chatId, handlers, live }: { item: ChatItem; chatId: string | null; handlers: MessageHandlers; live: boolean }) {
  switch (item.kind) {
    case 'user':
    case 'assistant':
      return <Message item={item} handlers={handlers} />
    case 'note':
      return <pre className="msg note">{item.text}</pre>
    case 'tool':
      return <ToolView item={item} />
    case 'change':
      return <ApprovalCard changeId={item.changeId} />
    case 'ui':
      return (
        <Suspense fallback={<p className="muted">Drawing the view...</p>}>
          <GenUiView title={item.title} messages={item.messages} chatId={chatId} live={live} />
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
  welcome,
  onCreated,
  onNew,
}: {
  chatId: string | null
  initial: ChatItem[]
  routerId: string | null
  ready: boolean
  /** Before the first message: a greeting with the input box under it, instead of an empty log. */
  welcome: ReactNode
  onCreated: (id: string) => void
  onNew: () => void
}) {
  const client = useQueryClient()
  const providers = useProviders()
  const [state, dispatch] = useReducer(chatReducer, initial, initialChatState)
  const [draft, setDraft] = useState('')
  const [pick, setPick] = useState(0)
  const [menu, setMenu] = useState<{ x: number; y: number; item: Said } | null>(null)
  const socket = useRef<{ id: string; ws: WebSocket } | null>(null)
  const sent = useRef(0)
  const log = useRef<HTMLDivElement>(null)
  const stick = useRef(true)
  const input = useRef<HTMLTextAreaElement>(null)
  const running = useRef(false)
  // The views the chat already had when it was opened. Any other view was made in this window, so a modal it asks to open may open.
  const [openedWith] = useState(() => new Set(initial.filter((item) => item.kind === 'ui').map((item) => surfaceIdOf(item.messages))))
  useEffect(() => {
    running.current = state.running
  }, [state.running])
  const commands = matchCommands(draft)
  const active = providers.data?.providers.find((p) => p.id === providers.data?.active)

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
    const observer =
      typeof ResizeObserver === 'undefined' || !content
        ? null
        : new ResizeObserver(() => {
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

  useEffect(() => {
    if (!menu) return
    const close = () => setMenu(null)
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') close()
    }
    window.addEventListener('click', close)
    window.addEventListener('resize', close)
    window.addEventListener('keydown', onKey)
    return () => {
      window.removeEventListener('click', close)
      window.removeEventListener('resize', close)
      window.removeEventListener('keydown', onKey)
    }
  }, [menu])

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
        if (event.type === 'RUN_FINISHED') {
          // The stored messages carry the time and the id that the time on hover, copy and rewind need.
          void api
            .get<ChatDetail>(`/api/chats/${encodeURIComponent(id)}`)
            .then((detail) => {
              if (!running.current) dispatch({ type: 'replace', items: itemsFromStored(detail.messages) })
            })
            .catch(() => undefined)
        }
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
    dispatch({ type: 'user', id: `u-${sent.current}`, text, at: new Date().toISOString() })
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

  /** A line that only this window shows (the answer to a command). It is not stored and not sent to the model. */
  function note(text: string) {
    sent.current += 1
    dispatch({ type: 'note', id: `n-${sent.current}`, text })
  }

  function choose(command: SlashCommand) {
    setPick(0)
    if (command.prompt) {
      setDraft(command.prompt)
      return
    }
    setDraft('')
    if (command.name === 'help') note(helpText())
    else if (command.name === 'usage') note(usageText(state.items, active?.model || active?.default_model || '', active?.effort ?? ''))
    else if (command.name === 'new') onNew()
  }

  async function copy(item: Said) {
    try {
      await navigator.clipboard.writeText(item.text)
    } catch {
      note('Could not copy to the clipboard.')
    }
  }

  /** Cut the chat back to a message. Editing removes the message too and puts its words back in the box. */
  async function rewind(item: Said, edit: boolean) {
    if (!chatId || item.messageId === undefined || running.current) return
    try {
      const detail = await api.post<ChatDetail>(`/api/chats/${encodeURIComponent(chatId)}/rewind`, {
        message_id: item.messageId,
        inclusive: edit,
      })
      dispatch({ type: 'replace', items: itemsFromStored(detail.messages) })
      if (edit) {
        setDraft(item.text)
        window.setTimeout(() => input.current?.focus(), 0) // ready to change the words and send again
      }
      void client.invalidateQueries({ queryKey: agentKeys.chats })
    } catch (error) {
      note(describeError(error))
    }
  }

  const handlers: MessageHandlers = {
    onMenu: (x, y, item) => setMenu({ x, y, item }),
    onCopy: (item) => void copy(item),
    onRewind: (item, edit) => void rewind(item, edit),
    busy: state.running,
  }

  const greeting = welcome !== null && state.items.length === 0

  return (
    <div className={greeting ? 'convo welcome' : 'convo'}>
      <div className="chat-log" ref={log}>
        <div className="chat-log-inner" aria-live="polite">
          {greeting ? (
            <>
              <img className="welcome-logo" src="/icon.svg" alt="" width={72} height={72} />
              <h1 className="welcome-title">Welcome!</h1>
            </>
          ) : state.items.length === 0 ? (
            <div className="chat-empty">
              <p>Ask about your routers. The assistant reads them with read-only tools and the RouterOS knowledge bundled with SageBox. Type / for commands.</p>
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
            <ItemView key={item.kind === 'ui' ? `ui-${surfaceIdOf(item.messages) || item.id}` : `${item.kind}-${item.id}`} item={item} chatId={chatId} handlers={handlers} live={item.kind === 'ui' && !openedWith.has(surfaceIdOf(item.messages))} />
          ))}
          {state.status || state.running ? (
            <div className="chat-status" role="status">
              <span className="spinner" aria-hidden="true" />
              <span>{state.status || 'Working...'}</span>
              {state.status ? <span className="loading-bar" role="progressbar" aria-label={state.status} /> : null}
            </div>
          ) : null}
        </div>
      </div>
      <form
        className="chat-composer"
        onSubmit={(event) => {
          event.preventDefault()
          void send(draft)
        }}
      >
        <div className="composer-main">
          {commands.length > 0 ? (
            <ul className="cmd-menu" role="listbox" aria-label="Commands">
              {commands.map((command, index) => (
                <li key={command.name} role="option" aria-selected={index === pick}>
                  <button
                    type="button"
                    className={index === pick ? 'active' : undefined}
                    onMouseDown={(event) => event.preventDefault()}
                    onClick={() => choose(command)}
                  >
                    <span className="mono">/{command.name}</span> <span className="muted">{command.description}</span>
                  </button>
                </li>
              ))}
            </ul>
          ) : null}
          <div className="composer-box">
          <textarea
            ref={input}
            value={draft}
            rows={greeting ? 3 : 2}
            autoFocus={welcome !== null}
            aria-label="Message"
            placeholder={ready ? 'Ask about your routers, or type / for commands' : 'Set up a provider first'}
            disabled={!ready}
            onChange={(event) => {
              setDraft(event.target.value)
              setPick(0)
            }}
            onKeyDown={(event) => {
              if (commands.length > 0 && !event.nativeEvent.isComposing) {
                if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
                  event.preventDefault()
                  setPick((current) => (current + (event.key === 'ArrowDown' ? 1 : commands.length - 1)) % commands.length)
                  return
                }
                if (event.key === 'Enter' || event.key === 'Tab') {
                  event.preventDefault()
                  const chosen = commands[Math.min(pick, commands.length - 1)]
                  if (chosen) choose(chosen)
                  return
                }
                if (event.key === 'Escape') {
                  setDraft('')
                  return
                }
              }
              if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
                event.preventDefault()
                void send(draft)
              }
            }}
          />
          <div className="composer-bar">
            <ModelBar />
            {state.running ? (
              <button type="button" className="composer-send" aria-label="Stop" title="Stop" onClick={stop}>
                <span className="stop-square" aria-hidden="true" />
              </button>
            ) : (
              <button type="submit" className="composer-send primary" aria-label="Send" title="Send (Enter)" disabled={!ready || draft.trim() === ''}>
                <Icon name="send" size={16} />
              </button>
            )}
          </div>
          </div>
        </div>
      </form>
      {menu ? (
        <div className="ctx-menu" role="menu" style={{ left: Math.min(menu.x, window.innerWidth - 190), top: Math.min(menu.y, window.innerHeight - 130) }}>
          {menu.item.kind === 'user' ? (
            <button type="button" role="menuitem" disabled={state.running || menu.item.messageId === undefined} onClick={() => void rewind(menu.item, true)}>
              <Icon name="edit" size={14} /> Edit
            </button>
          ) : null}
          <button type="button" role="menuitem" onClick={() => void copy(menu.item)}>
            <Icon name="copy" size={14} /> Copy
          </button>
          <button type="button" role="menuitem" disabled={state.running || menu.item.messageId === undefined} onClick={() => void rewind(menu.item, false)}>
            <Icon name="rewind" size={14} /> Rewind from here
          </button>
        </div>
      ) : null}
      {greeting ? welcome : null}
    </div>
  )
}

function ChatLoader({
  chatId,
  fresh,
  routerId,
  ready,
  welcome,
  onCreated,
  onNew,
}: {
  chatId: string | null
  fresh: boolean
  routerId: string | null
  ready: boolean
  welcome: ReactNode
  onCreated: (id: string) => void
  onNew: () => void
}) {
  const history = useChat(fresh ? null : chatId)
  // The chat this window remembered may be gone (deleted elsewhere, another database): start a new one instead of an error.
  const gone = history.error instanceof ApiError && history.error.status === 404
  useEffect(() => {
    if (gone) onNew()
  }, [gone, onNew])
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
      welcome={welcome}
      onCreated={onCreated}
      onNew={onNew}
    />
  )
}

/** Which chat is open, the list of chats and the provider problem, shared by the side panel and the assistant page. */
function useChatWorkspace(initial: () => string | null = readLastChat) {
  const providers = useProviders()
  const session = useSession()
  const chats = useChats()
  const remove = useDeleteChat()
  const [view, setView] = useState(() => ({ chatId: initial(), epoch: 0, fresh: false }))
  const [confirming, setConfirming] = useState(false)

  const active = providers.data?.providers.find((p) => p.id === providers.data?.active)
  const problem = active && !active.ready && !session.data?.demo ? active.problem : null
  const known = chats.data?.some((c) => c.id === view.chatId) ?? false

  /** Draw another chat, or a new one for null. */
  function show(chatId: string | null) {
    setView((current) => ({ chatId, epoch: current.epoch + 1, fresh: false }))
  }

  function select(chatId: string | null) {
    rememberChat(chatId)
    show(chatId)
  }

  function created(chatId: string) {
    rememberChat(chatId)
    setView((current) => ({ ...current, chatId, fresh: true }))
  }

  return { chats: chats.data ?? [], view, known, problem, confirming, setConfirming, remove, show, select, created }
}

type Workspace = ReturnType<typeof useChatWorkspace>

function Conversation({
  workspace,
  routerId,
  welcome = null,
  onNew,
  onCreated,
}: {
  workspace: Workspace
  routerId: string | null
  welcome?: ReactNode
  onNew: () => void
  onCreated: (id: string) => void
}) {
  const { chats, view, problem, confirming, setConfirming, remove } = workspace
  const outdated = chats.some((chat) => chat.id === view.chatId && chat.instructions_changed)
  return (
    <>
      {problem && welcome === null ? (
        <div className="chat-banner">
          {problem} <a href={href.settings()}>Open settings</a>
        </div>
      ) : null}
      {outdated ? (
        <div className="chat-banner" role="status">
          This chat still uses the instructions it started with.
          <span className="banner-actions">
            <a href={href.settings('instructions')}>See the instructions</a>
            <button type="button" className="link-button" onClick={onNew}>
              Start a new chat with today's
            </button>
          </span>
        </div>
      ) : null}
      <ChatLoader key={view.epoch} chatId={view.chatId} fresh={view.fresh} routerId={routerId} ready={!problem} welcome={welcome} onCreated={onCreated} onNew={onNew} />
      {confirming && view.chatId ? (
        <Dialog title="Delete this chat?" onClose={() => setConfirming(false)}>
          <p>The messages of this chat are removed. Changes that were applied to routers stay in the history.</p>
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
                if (id) remove.mutate(id, { onSuccess: onNew })
              }}
            >
              Delete
            </button>
          </div>
        </Dialog>
      ) : null}
    </>
  )
}

/** The grip on the left edge of the panel: drag it, or use the arrow keys, to change the width. A double click restores the default. */
function Resizer({ width, onResize }: { width: number; onResize: (width: number) => void }) {
  function drag(event: React.PointerEvent<HTMLDivElement>) {
    event.preventDefault()
    const grip = event.currentTarget
    grip.setPointerCapture(event.pointerId)
    const move = (moved: PointerEvent) => onResize(clampChatWidth(window.innerWidth - moved.clientX, window.innerWidth))
    const stop = () => {
      grip.removeEventListener('pointermove', move)
      grip.removeEventListener('pointerup', stop)
      grip.removeEventListener('pointercancel', stop)
    }
    grip.addEventListener('pointermove', move)
    grip.addEventListener('pointerup', stop)
    grip.addEventListener('pointercancel', stop)
  }
  return (
    <div
      className="chat-resizer"
      role="separator"
      aria-orientation="vertical"
      aria-label="Resize the assistant"
      aria-valuemin={CHAT_MIN_WIDTH}
      aria-valuenow={width}
      tabIndex={0}
      title="Drag to resize. Double click to reset."
      onPointerDown={drag}
      onDoubleClick={() => onResize(CHAT_DEFAULT_WIDTH)}
      onKeyDown={(event) => {
        if (event.key === 'ArrowLeft') onResize(clampChatWidth(width + 24, window.innerWidth))
        else if (event.key === 'ArrowRight') onResize(clampChatWidth(width - 24, window.innerWidth))
      }}
    />
  )
}

export function ChatPanel({
  routerId,
  width,
  onResize,
  onClose,
}: {
  routerId: string | null
  width: number
  onResize: (width: number) => void
  onClose: () => void
}) {
  const workspace = useChatWorkspace()
  const { chats, view, known, select, created, setConfirming } = workspace
  return (
    <aside className="chat" aria-label="Assistant">
      <Resizer width={width} onResize={onResize} />
      <header className="chat-head">
        <h2>Assistant</h2>
        <span className="spacer" />
        <select aria-label="Chat history" value={view.chatId ?? ''} onChange={(event) => select(event.target.value || null)}>
          <option value="">New chat</option>
          {view.chatId && !known ? <option value={view.chatId}>This chat</option> : null}
          {chats.map((chat) => (
            <option key={chat.id} value={chat.id} title={fullWhen(chat.updated_at)}>
              {chat.title} · {formatWhen(chat.updated_at)}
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
      <Conversation workspace={workspace} routerId={routerId} onNew={() => select(null)} onCreated={created} />
    </aside>
  )
}

/** What the welcome screen says under the input box when the assistant cannot work yet. */
function WelcomeNotes({ problem, noRouters }: { problem: string | null; noRouters: boolean }) {
  return (
    <div className="welcome-notes">
      {problem ? (
        <p className="notice" role="status">
          {problem} <a href={href.settings('assistant')}>Set up the assistant</a>
        </p>
      ) : null}
      {noRouters ? (
        <p className="notice" role="status">
          No router is saved yet. <a href={href.routers()}>Add a router</a>
        </p>
      ) : null}
    </div>
  )
}

/**
 * The assistant on a page of its own. On the welcome screen (`home`) it is a greeting with one input box; once a chat exists it is
 * the chats on the left and the conversation as wide as the window allows. The address says which chat: the page follows it.
 */
export function AssistantPage({ routerId, home, chatId }: { routerId: string | null; home: boolean; chatId?: string }) {
  const address = home ? 'home' : (chatId ?? 'last')
  const wanted = () => (home ? null : (chatId ?? readLastChat()))
  const workspace = useChatWorkspace(wanted)
  const routers = useRouters()
  const { chats, view, problem, show, created, setConfirming } = workspace

  // Adjusted while rendering, as React advises for state that follows a prop. A chat just created here is already shown.
  const [followed, setFollowed] = useState(address)
  if (followed !== address) {
    setFollowed(address)
    const target = wanted()
    if (target !== view.chatId) show(target)
  }
  useEffect(() => {
    if (chatId) rememberChat(chatId)
  }, [chatId])

  function newChat() {
    rememberChat(null)
    if (home) show(null)
    else window.location.assign(href.home())
  }

  function onCreated(id: string) {
    created(id)
    window.location.replace(href.assistant(id)) // the welcome screen becomes the chat it started
  }

  return (
    <section className={home ? 'assistant-page home' : 'assistant-page'} aria-label="Assistant">
      {home ? null : (
        <nav className="chat-list" aria-label="Chats">
          <div className="nav-sub">Chats</div>
          <ul>
            {chats.map((chat) => (
              <li key={chat.id}>
                <a className={chat.id === view.chatId ? 'active' : undefined} href={href.assistant(chat.id)} title={fullWhen(chat.updated_at)}>
                  <span className="chat-list-title">{chat.title}</span>
                  <span className="muted">{formatWhen(chat.updated_at)}</span>
                </a>
              </li>
            ))}
          </ul>
          {chats.length === 0 ? <p className="muted">Your chats show up here.</p> : null}
        </nav>
      )}
      <div className="assistant-main">
        {home ? null : (
          <header className="chat-head">
            <h2>{chats.find((chat) => chat.id === view.chatId)?.title ?? 'New chat'}</h2>
            <span className="spacer" />
            <button type="button" className="icon-button" aria-label="Delete this chat" title="Delete this chat" disabled={view.chatId === null} onClick={() => setConfirming(true)}>
              <Icon name="trash" />
            </button>
          </header>
        )}
        <Conversation
          workspace={workspace}
          routerId={routerId}
          welcome={home ? <WelcomeNotes problem={problem} noRouters={routers.data?.length === 0} /> : null}
          onNew={newChat}
          onCreated={onCreated}
        />
      </div>
    </section>
  )
}
