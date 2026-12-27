import { useQueryClient } from '@tanstack/react-query'
import { lazy, Suspense, useEffect, useState } from 'react'

import { api, ApiError } from './api/client'
import { useChanges, useChats, useRouters, useSession, useSettings, useTableSpecs } from './api/hooks'
import type { Router, Settings, TableSpec } from './api/types'
import { AssistantPage, ChatPanel } from './components/ChatPanel'
import { Icon, type IconName } from './components/Icon'
import { RouterGate } from './components/RouterGate'
import { SearchPalette, type PaletteAction } from './components/SearchPalette'
import { useSignOut } from './components/useSignOut'
import { clampChatWidth, readChatWidth, writeChatWidth } from './lib/chatWidth'
import { href, routerIdOf, type Route } from './lib/route'
import { needsDecision } from './lib/changes'
import { useRoute } from './lib/useRoute'
import { ChangesView } from './views/ChangesView'
import { DashboardView } from './views/DashboardView'
import { MenuView } from './views/MenuView'
import { RoutersView } from './views/RoutersView'
import { SettingsView } from './views/SettingsView'
import { TableView } from './views/TableView'

const REMEMBERED = 'sagebox.router'
const CHAT_OPEN = 'sagebox.chat.open'

function readFlag(key: string): boolean {
  try {
    return window.localStorage.getItem(key) === '1'
  } catch {
    return false
  }
}

function writeFlag(key: string, value: boolean) {
  try {
    window.localStorage.setItem(key, value ? '1' : '0')
  } catch {
    // a convenience only
  }
}

// xterm.js is large and only the terminal needs it.
const TerminalView = lazy(() => import('./views/TerminalView').then((module) => ({ default: module.TerminalView })))

/** How many earlier chats the sidebar lists; the assistant page has them all. */
const RECENT_CHATS = 8

const GROUP_ICONS: Record<string, IconName> = { Interfaces: 'network', IP: 'network', Firewall: 'shield', System: 'clock' }

function groupSpecs(specs: TableSpec[]): [string, TableSpec[]][] {
  const groups = new Map<string, TableSpec[]>()
  for (const spec of specs) groups.set(spec.group, [...(groups.get(spec.group) ?? []), spec])
  return [...groups.entries()]
}

function RecentChats({ route }: { route: Route }) {
  const chats = useChats().data ?? []
  // The assistant page lists every chat itself, so the sidebar does not repeat them there.
  if (chats.length === 0 || route.kind === 'assistant') return null
  return (
    <div className="nav-group" aria-label="Recent chats" role="group">
      <div className="nav-sub">Chats</div>
      {chats.slice(0, RECENT_CHATS).map((chat) => (
        <a key={chat.id} className="chat-link" href={href.assistant(chat.id)} title={chat.title}>
          <span>{chat.title}</span>
        </a>
      ))}
      {chats.length > RECENT_CHATS ? (
        <a className="chat-link" href={href.assistant()}>
          <span>All chats</span>
        </a>
      ) : null}
    </div>
  )
}

function Sidebar({
  route,
  selected,
  specs,
  waiting,
  open,
  onNavigate,
}: {
  route: Route
  selected: Router | null
  specs: TableSpec[]
  waiting: number
  /** Narrow screens keep the sidebar in a drawer. */
  open: boolean
  onNavigate: () => void
}) {
  const signOut = useSignOut()
  const active = (kind: Route['kind'], name?: string) =>
    route.kind === kind && (name === undefined || (route.kind === 'table' && route.name === name)) ? 'active' : undefined
  return (
    <nav
      className={open ? 'sidebar open' : 'sidebar'}
      aria-label="Main"
      onClick={(event) => {
        if ((event.target as HTMLElement).closest('a')) onNavigate()
      }}
    >
      <a className="brand" href={href.home()}>
        <img src="/icon.svg" alt="" width={24} height={24} /> SageBox
      </a>

      <a className={active('home')} href={href.home()}>
        <Icon name="plus" /> New chat
      </a>
      <a className={active('routers')} href={href.routers()}>
        <Icon name="router" /> Routers
      </a>

      {selected && !selected.connected ? (
        <div className="nav-label" title={`${selected.host}:${selected.port}`}>
          {selected.title}
          <span className="nav-note">Not logged in. Open it from Routers.</span>
        </div>
      ) : null}
      {selected?.connected ? (
        <>
          <div className="nav-label" title={`${selected.host}:${selected.port}`}>
            {selected.title}
          </div>
          <a className={active('dashboard')} href={href.dashboard(selected.id)}>
            <Icon name="dashboard" /> Dashboard
          </a>
          {groupSpecs(specs).map(([group, items]) => (
            <div key={group} className="nav-group">
              <div className="nav-sub">{group}</div>
              {items.map((spec) => (
                <a key={spec.name} className={active('table', spec.name)} href={href.table(selected.id, spec.name)}>
                  <Icon name={spec.name === 'logs' ? 'clock' : GROUP_ICONS[group] ?? 'table'} /> {spec.title}
                </a>
              ))}
            </div>
          ))}
          <div className="nav-group">
            <div className="nav-sub">Tools</div>
            <a className={active('menu')} href={href.menu(selected.id, '/ip/address')}>
              <Icon name="list" /> Menu browser
            </a>
            <a className={active('terminal')} href={href.terminal(selected.id)}>
              <Icon name="terminal" /> Terminal
            </a>
          </div>
        </>
      ) : null}

      <div className="nav-group">
        <a className={active('assistant')} href={href.assistant()}>
          <Icon name="chat" /> Assistant
        </a>
      </div>
      <RecentChats route={route} />

      <div className="nav-spacer" />
      <a className={active('changes')} href={href.changes()}>
        <Icon name="history" /> Changes
        {waiting > 0 ? (
          <span className="count" title="Changes waiting for your decision">
            {waiting}
          </span>
        ) : null}
      </a>
      <a className={active('settings')} href={href.settings()}>
        <Icon name="settings" /> Settings
      </a>
      {signOut ? (
        <button type="button" className="nav-button" onClick={() => void signOut()}>
          <Icon name="signout" /> Sign out
        </button>
      ) : null}
    </nav>
  )
}

function Content({ route, routers, assistantRouterId }: { route: Route; routers: Router[]; assistantRouterId: string | null }) {
  if (route.kind === 'routers') return <RoutersView />
  if (route.kind === 'changes') return <ChangesView />
  if (route.kind === 'settings') return <SettingsView section={route.section} />
  // One element for both, so that the welcome screen turns into the chat it starts without losing it.
  if (route.kind === 'home' || route.kind === 'assistant') {
    return <AssistantPage routerId={assistantRouterId} home={route.kind === 'home'} chatId={route.kind === 'assistant' ? route.chatId : undefined} />
  }

  const router = routers.find((r) => r.id === route.routerId)
  if (!router) {
    return (
      <section className="page">
        <p className="error-text">That router is not saved. Pick one from the list.</p>
        <a className="button" href={href.routers()}>
          Routers
        </a>
      </section>
    )
  }
  return (
    <RouterGate router={router} key={router.id}>
      {route.kind === 'dashboard' ? <DashboardView router={router} /> : null}
      {route.kind === 'table' ? <TableView router={router} name={route.name} /> : null}
      {route.kind === 'menu' ? <MenuView router={router} path={route.path} /> : null}
      {route.kind === 'terminal' ? (
        <Suspense fallback={<p className="muted">Loading the terminal...</p>}>
          <TerminalView router={router} />
        </Suspense>
      ) : null}
    </RouterGate>
  )
}

export default function App() {
  const route = useRoute()
  const session = useSession()
  const routers = useRouters()
  const specs = useTableSpecs()
  const settings = useSettings()
  const changes = useChanges()
  const [searching, setSearching] = useState(false)
  const [navOpen, setNavOpen] = useState(false)
  const [chatOpen, setChatOpen] = useState(() => readFlag(CHAT_OPEN))
  const [chatWidth, setChatWidth] = useState(readChatWidth)
  const [remembered] = useState(() => {
    try {
      return window.localStorage.getItem(REMEMBERED)
    } catch {
      return null
    }
  })

  const routerList = routers.data ?? []
  const client = useQueryClient()
  const routeRouterId = routerIdOf(route)
  const selectedId = routeRouterId ?? remembered ?? routerList[0]?.id ?? null
  const selected = routerList.find((r) => r.id === selectedId) ?? null

  useEffect(() => {
    if (!routeRouterId) return
    try {
      window.localStorage.setItem(REMEMBERED, routeRouterId)
    } catch {
      // storage can be blocked; remembering the router is a convenience only
    }
  }, [routeRouterId])

  const theme = settings.data?.theme ?? 'system'
  useEffect(() => {
    if (theme === 'system') delete document.documentElement.dataset.theme
    else document.documentElement.dataset.theme = theme
  }, [theme])

  function resizeChat(width: number) {
    const next = clampChatWidth(width, window.innerWidth)
    setChatWidth(next)
    writeChatWidth(next)
  }

  // A smaller window must not leave the panel wider than it may be.
  useEffect(() => {
    const onResize = () => setChatWidth((current) => clampChatWidth(current, window.innerWidth))
    window.addEventListener('resize', onResize)
    return () => window.removeEventListener('resize', onResize)
  }, [])

  function toggleChat(open?: boolean) {
    setChatOpen((current) => {
      const next = open ?? !current
      writeFlag(CHAT_OPEN, next)
      return next
    })
  }

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (!(event.ctrlKey || event.metaKey)) return
      const key = event.key.toLowerCase()
      if (key === 'k') {
        event.preventDefault()
        setSearching(true)
      } else if (key === 'j') {
        event.preventDefault()
        setChatOpen((current) => {
          writeFlag(CHAT_OPEN, !current)
          return !current
        })
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  function setTheme(next: Settings['theme']) {
    void api.put<Settings>('/api/settings', { theme: next }).then((saved) => client.setQueryData(['settings'], saved))
  }

  const actions: PaletteAction[] = [
    { title: 'New chat', run: () => window.location.assign(href.home()) },
    { title: 'Toggle the assistant panel', hint: 'Ctrl J', run: () => toggleChat() },
    { title: 'Theme: follow the system', run: () => setTheme('system') },
    { title: 'Theme: light', run: () => setTheme('light') },
    { title: 'Theme: dark', run: () => setTheme('dark') },
  ]

  const onAssistant = route.kind === 'home' || route.kind === 'assistant'
  const showPanel = chatOpen && !onAssistant // the assistant page is the same chat, in full

  if (routers.isError && routers.error instanceof ApiError && routers.error.status === 401) {
    return (
      <main className="blocked">
        <h1>SageBox</h1>
        <p>This page needs the one-time address that SageBox prints (or opens in its window) when it starts. Open SageBox from the app.</p>
      </main>
    )
  }

  return (
    <div className={showPanel ? 'app with-chat' : 'app'} style={{ '--chat-width': `${chatWidth}px` } as React.CSSProperties}>
      <Sidebar
        route={route}
        selected={selected}
        specs={specs.data ?? []}
        waiting={(changes.data ?? []).filter(needsDecision).length}
        open={navOpen}
        onNavigate={() => setNavOpen(false)}
      />
      {navOpen ? <div className="nav-backdrop" onClick={() => setNavOpen(false)} /> : null}
      <header className="topbar">
        <button type="button" className="icon-button nav-toggle" aria-label="Menu" aria-expanded={navOpen} onClick={() => setNavOpen((value) => !value)}>
          <Icon name="list" />
        </button>
        <span className="muted">{selected && routeRouterId ? selected.title : onAssistant ? '' : 'All routers'}</span>
        <span className="spacer" />
        <button type="button" className="search-button" onClick={() => setSearching(true)} aria-label="Search">
          <Icon name="search" size={15} /> Search <kbd>Ctrl K</kbd>
        </button>
        {onAssistant ? null : (
          <button type="button" className={chatOpen ? 'search-button active' : 'search-button'} onClick={() => toggleChat()} aria-pressed={chatOpen}>
            <Icon name="chat" size={15} /> Assistant <kbd>Ctrl J</kbd>
          </button>
        )}
        {session.data?.demo ? <span className="badge">demo mode: fake routers</span> : null}
        {session.data && !session.data.keychain ? <span className="badge bad">no OS keychain: passwords cannot be saved</span> : null}
      </header>
      <main className={onAssistant ? 'content flush' : 'content'}>
        <Content route={route} routers={routerList} assistantRouterId={selected?.connected ? selected.id : null} />
      </main>
      {showPanel ? (
        <ChatPanel routerId={routeRouterId ?? selected?.id ?? null} width={chatWidth} onResize={resizeChat} onClose={() => toggleChat(false)} />
      ) : null}
      {searching ? (
        <SearchPalette routerId={routeRouterId ?? selected?.id ?? null} routers={routerList} specs={specs.data ?? []} actions={actions} onClose={() => setSearching(false)} />
      ) : null}
    </div>
  )
}
