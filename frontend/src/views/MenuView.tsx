import { useState, type FormEvent } from 'react'

import { describeError } from '../api/client'
import { useMenu } from '../api/hooks'
import type { Column, Router } from '../api/types'
import { DataTable } from '../components/DataTable'
import { href } from '../lib/route'

const SUGGESTIONS = [
  '/ip/address',
  '/ip/pool',
  '/ip/dns',
  '/ip/dhcp-server',
  '/ip/service',
  '/interface/bridge',
  '/interface/vlan',
  '/interface/wireguard',
  '/system/scheduler',
  '/system/script',
  '/system/package',
  '/user',
  '/ppp/secret',
  '/routing/table',
]

/** A read-only browser for any RouterOS menu. Values under keys that look like secrets are masked by the server. */
export function MenuView({ router, path }: { router: Router; path: string }) {
  const [draft, setDraft] = useState(path)
  const menu = useMenu(router.id, path)

  function submit(event: FormEvent) {
    event.preventDefault()
    window.location.hash = href.menu(router.id, draft.trim()).slice(1)
  }

  const columns: Column[] = (menu.data?.columns ?? []).filter((c) => c !== '.id').map((key) => ({ key, title: key, kind: 'text' }))

  return (
    <section className="page">
      <header className="page-head">
        <div>
          <h1>Menu browser</h1>
          <p className="muted">Any menu of {router.title}, read only. Secrets are masked.</p>
        </div>
      </header>
      <form className="menu-form" onSubmit={submit}>
        <input aria-label="Menu path" list="menu-suggestions" value={draft} onChange={(event) => setDraft(event.target.value)} placeholder="/ip/address" />
        <datalist id="menu-suggestions">
          {SUGGESTIONS.map((s) => (
            <option key={s} value={s} />
          ))}
        </datalist>
        <button type="submit" className="primary">
          Show
        </button>
      </form>
      {menu.isError ? <p className="error-text">{describeError(menu.error)}</p> : null}
      {menu.data ? (
        <>
          <p className="muted mono">
            {menu.data.path} · {menu.data.total} item{menu.data.total === 1 ? '' : 's'}
            {menu.data.truncated ? ` (showing ${menu.data.rows.length})` : ''}
          </p>
          <DataTable columns={columns} rows={menu.data.rows} empty="This menu has no items." />
        </>
      ) : null}
    </section>
  )
}
