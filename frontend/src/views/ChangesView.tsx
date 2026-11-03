import { useChanges } from '../api/hooks'
import { describeError } from '../api/client'
import { ApprovalCard } from '../components/ApprovalCard'
import { needsDecision, STATUS_LABEL, statusTone } from '../lib/changes'

export function ChangesView() {
  const changes = useChanges()
  const list = changes.data ?? []
  return (
    <section className="page">
      <header className="page-head">
        <div>
          <h1>Changes</h1>
          <p className="muted">
            Every change to a router goes through here: proposed by the assistant or a form, checked, approved by you, applied inside Safe Mode, then kept or
            reverted.
          </p>
        </div>
      </header>
      {changes.isError ? <p className="error-text">{describeError(changes.error)}</p> : null}
      {changes.isSuccess && list.length === 0 ? (
        <div className="empty-state">
          <p>No changes yet. Ask the assistant for one, for example to add a VLAN, and it appears here.</p>
        </div>
      ) : null}
      <ul className="change-list">
        {list.map((change) => (
          <li key={change.id}>
            <details open={needsDecision(change)}>
              <summary>
                <span className={`status-chip ${statusTone(change.status)}`}>{STATUS_LABEL[change.status]}</span>
                <strong>{change.title}</strong>
                <span className="muted">
                  {change.router_title} &middot; {change.created_at.slice(0, 16).replace('T', ' ')}
                </span>
              </summary>
              <ApprovalCard changeId={change.id} />
            </details>
          </li>
        ))}
      </ul>
    </section>
  )
}
