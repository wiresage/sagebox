import { useState } from 'react'

import { describeError } from '../api/client'
import { useChange, useChangeAction, useChangeCard } from '../api/hooks'
import type { Change } from '../api/types'
import { CONFIRM_PHRASE, formatClock, lastEvent, STATUS_LABEL, statusTone } from '../lib/changes'

function Commands({ text }: { text: string }) {
  const lines = text.replace(/\n$/, '').split('\n')
  return (
    <pre className="commands" aria-label="Commands, exactly as they will run">
      {lines.map((line, index) => (
        <span key={index} className="command-line">
          <span className="line-number" aria-hidden="true">
            {index + 1}
          </span>
          {line}
          {'\n'}
        </span>
      ))}
    </pre>
  )
}

function Checks({ change }: { change: Change }) {
  const { script, router, refused, unresolved } = change.findings
  const problems = script.filter((f) => f.severity === 'error')
  const warnings = script.filter((f) => f.severity === 'warning')
  return (
    <ul className="checks">
      <li className={problems.length || refused.length ? 'bad' : 'good'}>
        Script check: {problems.length || refused.length ? 'problems found' : warnings.length ? `${warnings.length} to look at` : 'no problems'}
      </li>
      {refused.map((r) => (
        <li key={`r${r.line}`} className="bad">
          Line {r.line}: {r.reason}
        </li>
      ))}
      {[...problems, ...warnings].map((f) => (
        <li key={`${f.rule}-${f.line}-${f.column}`} className={f.severity === 'error' ? 'bad' : 'warn'}>
          Line {f.line}: {f.message}
        </li>
      ))}
      {router ? (
        <li className={!router.available ? 'warn' : router.ok ? 'good' : 'bad'}>
          {router.available ? `The router's own check: ${router.ok ? 'no problems' : router.message}` : router.message}
        </li>
      ) : null}
      {unresolved.length ? <li className="warn">Some commands could not be placed in the RouterOS command tree, so they could not be checked.</li> : null}
    </ul>
  )
}

/**
 * The card a person decides on. It is drawn by the app, not by the assistant or by a generated view: the commands shown here are
 * the stored text, and approving sends the nonce of this card and the hash of exactly that text.
 */
export function ApprovalCard({ changeId }: { changeId: string }) {
  const query = useChange(changeId)
  const change = query.data
  const pending = change?.status === 'pending'
  const card = useChangeCard(changeId, pending)
  const approve = useChangeAction(changeId, 'approve')
  const reject = useChangeAction(changeId, 'reject')
  const keep = useChangeAction(changeId, 'keep')
  const revert = useChangeAction(changeId, 'revert')
  const [confirmation, setConfirmation] = useState('')

  if (query.isError) return <div className="approval error-text">{describeError(query.error)}</div>
  if (!change) return <div className="approval muted">Loading the change...</div>

  const busy = approve.isPending || reject.isPending || keep.isPending || revert.isPending
  const nonce = card.data?.nonce ?? null
  const confirmed = !change.needs_confirmation || confirmation.trim().toLowerCase() === CONFIRM_PHRASE.toLowerCase()
  const error = [approve, reject, keep, revert].find((m) => m.isError)?.error

  return (
    <div className={`approval status-${statusTone(change.status)}`} role="group" aria-label={`Change: ${change.title}`}>
      <header>
        <div>
          <div className="muted">Change on {change.router_title}</div>
          <h3>{change.title}</h3>
        </div>
        <span className={`status-chip ${statusTone(change.status)}`}>{STATUS_LABEL[change.status]}</span>
      </header>
      {change.summary ? <p>{change.summary}</p> : null}

      <Commands text={change.commands} />
      <p className="muted hash" title={change.commands_sha256}>
        Approval is bound to the hash of these exact commands: {change.commands_sha256.slice(0, 12)}...
      </p>
      <Checks change={change} />

      {pending ? (
        <>
          <p className="muted">
            If you approve, SageBox uploads these commands, runs them inside RouterOS Safe Mode and holds them until you keep or revert them. If you
            do nothing, RouterOS takes them back.
          </p>
          {change.needs_confirmation ? (
            <label className="confirm">
              Type &quot;{CONFIRM_PHRASE}&quot; to approve commands that could not be checked
              <input value={confirmation} onChange={(event) => setConfirmation(event.target.value)} spellCheck={false} autoComplete="off" />
            </label>
          ) : null}
          <div className="actions">
            <button
              type="button"
              className="primary"
              disabled={busy || !nonce || !confirmed}
              onClick={() =>
                approve.mutate(
                  { nonce: nonce ?? '', sha256: change.commands_sha256, confirmation: change.needs_confirmation ? confirmation : undefined },
                  { onError: () => void card.refetch() },
                )
              }
            >
              Approve and apply in Safe Mode
            </button>
            <button type="button" disabled={busy} onClick={() => reject.mutate(undefined)}>
              Reject
            </button>
          </div>
        </>
      ) : null}

      {change.status === 'approved' || change.status === 'applying' ? <p className="muted">Applying... the router is running the commands inside Safe Mode.</p> : null}

      {change.status === 'applied' ? (
        <>
          <p>
            Applied. Safe Mode is holding the changes. They are reverted in <strong>{formatClock(change.seconds_left ?? 0)}</strong> unless you keep them. Look at
            the router, then decide.
          </p>
          <div className="actions">
            <button type="button" className="primary" disabled={busy} onClick={() => keep.mutate(undefined)}>
              Keep
            </button>
            <button type="button" disabled={busy} onClick={() => revert.mutate(undefined)}>
              Revert now
            </button>
          </div>
        </>
      ) : null}

      {['committed', 'rolled_back', 'failed', 'rejected'].includes(change.status) ? <p className={change.status === 'failed' ? 'error-text' : 'muted'}>{lastEvent(change)}</p> : null}
      {error ? <p className="error-text">{describeError(error)}</p> : null}

      {change.output || change.events.length ? (
        <details className="approval-log">
          <summary>History and router output</summary>
          <ol>
            {change.events.map((event, index) => (
              <li key={index}>
                <span className="muted">{event.at.slice(11, 19)}</span> {event.detail}
              </li>
            ))}
          </ol>
          {change.output ? <pre>{change.output}</pre> : null}
        </details>
      ) : null}
    </div>
  )
}
