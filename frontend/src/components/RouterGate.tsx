import { useState, type ReactNode } from 'react'

import { ApiError, describeError } from '../api/client'
import { useConnection, useTrust } from '../api/hooks'
import type { Router } from '../api/types'
import { href } from '../lib/route'
import { Icon } from './Icon'

function Notice({ tone = 'info', title, children }: { tone?: 'info' | 'warn' | 'bad'; title: string; children: ReactNode }) {
  return (
    <div className={`notice ${tone}`} role={tone === 'bad' ? 'alert' : 'status'}>
      <h3>{title}</h3>
      {children}
    </div>
  )
}

/** Makes sure the session to a router is open before showing the view, and walks the user through trusting its SSH key. */
export function RouterGate({ router, children }: { router: Router; children: ReactNode }) {
  const connection = useConnection(router.id)
  const trust = useTrust(router.id)
  const [understood, setUnderstood] = useState(false)

  if (connection.isPending) {
    return (
      <Notice title={`Connecting to ${router.title}`}>
        <p className="muted">
          {router.host}:{router.port}
        </p>
      </Notice>
    )
  }

  if (connection.isError) {
    const error = connection.error
    const code = error instanceof ApiError ? error.code : ''
    const data = error instanceof ApiError ? error.data : {}

    if (code === 'host_key_unknown') {
      const fingerprint = String(data.fingerprint ?? '')
      return (
        <Notice title="Trust this router?">
          <p>
            SageBox has not connected to <strong>{router.title}</strong> ({router.host}:{router.port}) before. It will remember this SSH key and warn you if it ever
            changes.
          </p>
          <dl className="facts">
            <dt>Key type</dt>
            <dd>{String(data.key_type ?? '')}</dd>
            <dt>Fingerprint</dt>
            <dd className="mono">{fingerprint}</dd>
          </dl>
          <div className="actions">
            <button type="button" className="primary" disabled={trust.isPending} onClick={() => trust.mutate(fingerprint)}>
              <Icon name="check" /> Trust and connect
            </button>
            <a className="button" href={href.routers()}>
              Cancel
            </a>
          </div>
          {trust.isError ? <p className="error-text">{describeError(trust.error)}</p> : null}
        </Notice>
      )
    }

    if (code === 'host_key_mismatch') {
      const actual = String(data.actual ?? '')
      return (
        <Notice tone="bad" title="The SSH key of this router changed">
          <p>
            <strong>{router.title}</strong> presented a different key than the one SageBox remembered. This happens after a router is reset or replaced. It can also mean
            that someone is intercepting the connection.
          </p>
          <dl className="facts">
            <dt>Remembered</dt>
            <dd className="mono">{String(data.expected ?? '')}</dd>
            <dt>Now presented</dt>
            <dd className="mono">{actual}</dd>
          </dl>
          <label className="check">
            <input type="checkbox" checked={understood} onChange={(event) => setUnderstood(event.target.checked)} /> I know why the key changed
          </label>
          <div className="actions">
            <button type="button" className="danger" disabled={!understood || trust.isPending} onClick={() => trust.mutate(actual)}>
              Trust the new key
            </button>
            <a className="button" href={href.routers()}>
              Cancel
            </a>
          </div>
          {trust.isError ? <p className="error-text">{describeError(trust.error)}</p> : null}
        </Notice>
      )
    }

    if (code === 'router_auth_failed') {
      return (
        <Notice tone="warn" title="The router rejected the login">
          <p>{describeError(error)}</p>
          <div className="actions">
            <a className="button primary" href={href.routers()}>
              <Icon name="edit" /> Edit the router
            </a>
            <button type="button" onClick={() => void connection.refetch()}>
              Try again
            </button>
          </div>
        </Notice>
      )
    }

    return (
      <Notice tone="bad" title={`Could not use ${router.title}`}>
        <p>{describeError(error)}</p>
        <div className="actions">
          <button type="button" className="primary" onClick={() => void connection.refetch()}>
            <Icon name="refresh" /> Try again
          </button>
        </div>
      </Notice>
    )
  }

  return <>{children}</>
}
