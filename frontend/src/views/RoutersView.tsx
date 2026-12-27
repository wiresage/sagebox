import { useState, type FormEvent } from 'react'

import { describeError } from '../api/client'
import { useDeleteRouter, useRouters, useSaveRouter, useSecretPlace } from '../api/hooks'
import type { Router, RouterInput } from '../api/types'
import { Dialog } from '../components/Dialog'
import { DiscoverDialog } from '../components/DiscoverDialog'
import { Icon } from '../components/Icon'
import { useToast } from '../components/toast-context'
import { href } from '../lib/route'

type Draft = { title: string; host: string; port: string; username: string; password: string; tags: string; region: string; notes: string }

const EMPTY: Draft = { title: '', host: '', port: '22', username: 'admin', password: '', tags: '', region: '', notes: '' }

function draftOf(router: Router | null, prefill: Partial<Draft>): Draft {
  if (!router) return { ...EMPTY, ...prefill }
  return {
    title: router.title,
    host: router.host,
    port: String(router.port),
    username: router.username,
    password: '',
    tags: router.tags.join(', '),
    region: router.region ?? '',
    notes: router.notes,
  }
}

function RouterForm({ router, prefill, onDone }: { router: Router | null; prefill: Partial<Draft>; onDone: () => void }) {
  const [draft, setDraft] = useState<Draft>(() => draftOf(router, prefill))
  const save = useSaveRouter()
  const toast = useToast()
  const place = useSecretPlace()
  const set = (key: keyof Draft) => (event: { target: { value: string } }) => setDraft((d) => ({ ...d, [key]: event.target.value }))

  function submit(event: FormEvent) {
    event.preventDefault()
    const input: Partial<RouterInput> = {
      title: draft.title.trim(),
      host: draft.host.trim(),
      port: Number(draft.port) || 22,
      username: draft.username.trim() || 'admin',
      tags: draft.tags.split(',').map((t) => t.trim()).filter(Boolean),
      region: draft.region.trim() || null,
      notes: draft.notes,
    }
    // An empty password field keeps the saved one when editing.
    if (draft.password || !router) input.password = draft.password
    save.mutate(
      { id: router?.id, input },
      {
        onSuccess: () => {
          toast.show(router ? 'Router saved.' : 'Router added.', 'success')
          onDone()
        },
      },
    )
  }

  return (
    <Dialog title={router ? `Edit ${router.title}` : 'Add a router'} onClose={onDone}>
      <form onSubmit={submit} className="form">
        <label>
          Title
          <input required autoFocus value={draft.title} onChange={set('title')} placeholder="Branch NL" />
        </label>
        <div className="row">
          <label className="grow">
            Address
            <input required value={draft.host} onChange={set('host')} placeholder="192.168.88.1 or router.example.com" />
          </label>
          <label className="narrow">
            SSH port
            <input required type="number" min={1} max={65535} value={draft.port} onChange={set('port')} />
          </label>
        </div>
        <p className="hint">{draft.port === '8291' ? '8291 is the WinBox port. SageBox uses SSH, usually port 22.' : 'SageBox connects over SSH, usually port 22 (not the WinBox port 8291).'}</p>
        <div className="row">
          <label className="grow">
            User
            <input required value={draft.username} onChange={set('username')} autoComplete="off" />
          </label>
          <label className="grow">
            Password
            <input
              type="password"
              value={draft.password}
              onChange={set('password')}
              autoComplete="new-password"
              placeholder={router?.has_password ? `unchanged (stored ${place})` : `stored ${place}`}
            />
          </label>
        </div>
        <div className="row">
          <label className="grow">
            Tags
            <input value={draft.tags} onChange={set('tags')} placeholder="branch, eu" />
          </label>
          <label className="grow">
            Region
            <input value={draft.region} onChange={set('region')} placeholder="NL" />
          </label>
        </div>
        <label>
          Notes
          <textarea rows={2} value={draft.notes} onChange={set('notes')} />
        </label>
        {save.isError ? <p className="error-text">{describeError(save.error)}</p> : null}
        <div className="actions end">
          <button type="button" onClick={onDone}>
            Cancel
          </button>
          <button type="submit" className="primary" disabled={save.isPending}>
            {router ? 'Save' : 'Add router'}
          </button>
        </div>
      </form>
    </Dialog>
  )
}

export function RoutersView() {
  const routers = useRouters()
  const remove = useDeleteRouter()
  const toast = useToast()
  const place = useSecretPlace()
  const [editing, setEditing] = useState<Router | null | 'new'>(null)
  const [discovering, setDiscovering] = useState(false)
  const [prefill, setPrefill] = useState<Partial<Draft>>({})

  return (
    <section className="page">
      <header className="page-head">
        <div>
          <h1>Routers</h1>
          <p className="muted">Saved routers. Passwords are kept {place}, never in plain text.</p>
        </div>
        <div className="actions">
          <button type="button" onClick={() => setDiscovering(true)}>
            <Icon name="radar" /> Discover
          </button>
          <button
            type="button"
            className="primary"
            onClick={() => {
              setPrefill({})
              setEditing('new')
            }}
          >
            <Icon name="plus" /> Add router
          </button>
        </div>
      </header>

      {routers.isError ? <p className="error-text">{describeError(routers.error)}</p> : null}

      {routers.data?.length === 0 ? (
        <div className="empty-state">
          <Icon name="router" size={36} />
          <h2>No routers yet</h2>
          <p>Add the first router, or discover routers on your network.</p>
        </div>
      ) : null}

      <ul className="router-list">
        {routers.data?.map((router) => (
          <li key={router.id} className="router-card">
            <div className="router-main">
              <Icon name="router" size={22} />
              <div>
                <h2>{router.title}</h2>
                <p className="muted mono">
                  {router.username}@{router.host}:{router.port}
                </p>
                <p className="chips">
                  {router.region ? <span className="chip">{router.region}</span> : null}
                  {router.tags.map((tag) => (
                    <span key={tag} className="chip">
                      {tag}
                    </span>
                  ))}
                  {!router.has_password ? <span className="chip warn">no password saved</span> : null}
                  {router.host_key_fingerprint ? <span className="chip">key pinned</span> : <span className="chip warn">key not trusted yet</span>}
                </p>
              </div>
            </div>
            <div className="actions">
              <a className="button primary" href={href.dashboard(router.id)}>
                <Icon name="play" size={14} /> Open
              </a>
              <button type="button" onClick={() => setEditing(router)} aria-label={`Edit ${router.title}`}>
                <Icon name="edit" size={14} /> Edit
              </button>
              <button
                type="button"
                className="danger"
                aria-label={`Delete ${router.title}`}
                onClick={() => {
                  if (window.confirm(`Delete ${router.title}? Its saved password is removed as well.`)) {
                    remove.mutate(router.id, { onSuccess: () => toast.show(`${router.title} deleted.`, 'success') })
                  }
                }}
              >
                <Icon name="trash" size={14} />
              </button>
            </div>
          </li>
        ))}
      </ul>

      {discovering ? (
        <DiscoverDialog
          onClose={() => setDiscovering(false)}
          onPick={(neighbor) => {
            setPrefill({ title: neighbor.identity || neighbor.address, host: neighbor.address })
            setDiscovering(false)
            setEditing('new')
          }}
        />
      ) : null}
      {editing ? <RouterForm router={editing === 'new' ? null : editing} prefill={prefill} onDone={() => setEditing(null)} /> : null}
    </section>
  )
}
