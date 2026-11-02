import { useEffect, useState } from 'react'

import { ApiError } from './api/client'
import { useRouters, useSession, useTableSpecs } from './api/hooks'
import type { Router, TableSpec } from './api/types'
import { Icon, type IconName } from './components/Icon'
import { RouterGate } from './components/RouterGate'
import { href, routerIdOf, type Route } from './lib/route'
import { useRoute } from './lib/useRoute'
import { ComingSoon } from './views/ComingSoon'
import { DashboardView } from './views/DashboardView'
import { MenuView } from './views/MenuView'
import { RoutersView } from './views/RoutersView'
import { TableView } from './views/TableView'

const REMEMBERED = 'sagebox.router'

const GROUP_ICONS: Record<string, IconName> = { Interfaces: 'network', IP: 'network', Firewall: 'shield', System: 'clock' }

function groupSpecs(specs: TableSpec[]): [string, TableSpec[]][] {
  const groups = new Map<string, TableSpec[]>()
  for (const spec of specs) groups.set(spec.group, [...(groups.get(spec.group) ?? []), spec])
  return [...groups.entries()]
}

function Sidebar({ route, routers, selected, specs }: { route: Route; routers: Router[]; selected: Router | null; specs: TableSpec[] }) {
  const active = (kind: Route['kind'], name?: string) =>
    route.kind === kind && (name === undefined || (route.kind === 'table' && route.name === name)) ? 'active' : undefined
  return (
    <nav className="sidebar" aria-label="Main">
      <a className="brand" href={href.routers()}>
        <Icon name="shield" size={20} /> SageBox
      </a>

      <a className={active('routers')} href={href.routers()}>
        <Icon name="router" /> Routers
      </a>

      {selected ? (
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
      ) : routers.length === 0 ? null : null}

      <div className="nav-spacer" />
      <a className={active('changes')} href={href.changes()}>
        <Icon name="history" /> Changes
      </a>
      <a className={active('settings')} href={href.settings()}>
        <Icon name="settings" /> Settings
      </a>
    </nav>
  )
}

function Content({ route, routers }: { route: Route; routers: Router[] }) {
  if (route.kind === 'routers') return <RoutersView />
  if (route.kind === 'changes') return <ComingSoon title="Changes">Proposed changes, approvals and history appear here.</ComingSoon>
  if (route.kind === 'settings') return <ComingSoon title="Settings" />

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
      {route.kind === 'terminal' ? <ComingSoon title="Terminal">The terminal arrives with the next slice.</ComingSoon> : null}
    </RouterGate>
  )
}

export default function App() {
  const route = useRoute()
  const session = useSession()
  const routers = useRouters()
  const specs = useTableSpecs()
  const [remembered] = useState(() => {
    try {
      return window.localStorage.getItem(REMEMBERED)
    } catch {
      return null
    }
  })

  const routerList = routers.data ?? []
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

  if (routers.isError && routers.error instanceof ApiError && routers.error.status === 401) {
    return (
      <main className="blocked">
        <h1>SageBox</h1>
        <p>This page needs the one-time address that SageBox prints (or opens in its window) when it starts. Open SageBox from the app.</p>
      </main>
    )
  }

  return (
    <div className="app">
      <Sidebar route={route} routers={routerList} selected={selected} specs={specs.data ?? []} />
      <header className="topbar">
        <span className="muted">{selected && routeRouterId ? selected.title : 'All routers'}</span>
        <span className="spacer" />
        {session.data?.demo ? <span className="badge">demo mode: fake routers</span> : null}
        {session.data && !session.data.keychain ? <span className="badge bad">no OS keychain: passwords cannot be saved</span> : null}
      </header>
      <main className="content">
        <Content route={route} routers={routerList} />
      </main>
    </div>
  )
}
