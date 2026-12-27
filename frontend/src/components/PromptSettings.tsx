import { useState } from 'react'

import { describeError } from '../api/client'
import { usePromptActions, usePrompts } from '../api/hooks'
import type { Prompt, PromptKind } from '../api/types'
import { Dialog } from './Dialog'
import { useToast } from './toast-context'

const KINDS: { kind: PromptKind; title: string; about: string; add: string }[] = [
  { kind: 'system', title: 'System prompts', about: 'Added to the instructions of every chat.', add: 'Add a system prompt' },
  { kind: 'pre', title: 'Pre-prompts', about: 'Given to the assistant once, at the start of each new chat.', add: 'Add a pre-prompt' },
]

type Draft = { id: string | null; kind: PromptKind; title: string; body: string }

function Editor({ draft, onClose }: { draft: Draft; onClose: () => void }) {
  const actions = usePromptActions()
  const toast = useToast()
  const [title, setTitle] = useState(draft.title)
  const [body, setBody] = useState(draft.body)
  const save = draft.id === null ? actions.add : actions.update

  function submit() {
    const done = {
      onSuccess: () => {
        toast.show('Saved. It takes effect in new chats.', 'success')
        onClose()
      },
    }
    if (draft.id === null) actions.add.mutate({ kind: draft.kind, title, body }, done)
    else actions.update.mutate({ id: draft.id, patch: { title, body } }, done)
  }

  return (
    <Dialog title={draft.id === null ? 'New prompt' : 'Edit prompt'} onClose={onClose} wide>
      <form
        className="form"
        onSubmit={(event) => {
          event.preventDefault()
          submit()
        }}
      >
        <label>
          Title
          <input value={title} maxLength={80} onChange={(event) => setTitle(event.target.value)} autoFocus />
        </label>
        <label>
          Text the assistant reads
          <textarea value={body} maxLength={4000} rows={10} onChange={(event) => setBody(event.target.value)} />
        </label>
        {save.isError ? <p className="error-text">{describeError(save.error)}</p> : null}
        <div className="actions end">
          <button type="button" onClick={onClose}>
            Cancel
          </button>
          <button type="submit" className="primary" disabled={save.isPending || title.trim() === '' || body.trim() === ''}>
            Save
          </button>
        </div>
      </form>
    </Dialog>
  )
}

function PromptRow({ prompt, index, siblings, onEdit }: { prompt: Prompt; index: number; siblings: Prompt[]; onEdit: () => void }) {
  const actions = usePromptActions()
  const [confirming, setConfirming] = useState(false)

  function move(by: -1 | 1) {
    const ids = siblings.map((p) => p.id)
    ids.splice(index, 1)
    ids.splice(index + by, 0, prompt.id)
    actions.order.mutate({ kind: prompt.kind, ids })
  }

  return (
    <li className={prompt.enabled ? 'card prompt' : 'card prompt off'}>
      <div className="prompt-head">
        <label className="check">
          <input type="checkbox" checked={prompt.enabled} onChange={(event) => actions.update.mutate({ id: prompt.id, patch: { enabled: event.target.checked } })} />
          <strong>{prompt.title}</strong>
        </label>
        {prompt.default ? <span className="chip">Default</span> : null}
        {prompt.edited ? <span className="chip warn">Edited</span> : null}
        <span className="spacer" />
        <button type="button" disabled={index === 0} aria-label={`Move ${prompt.title} up`} title="Move up" onClick={() => move(-1)}>
          ↑
        </button>
        <button type="button" disabled={index === siblings.length - 1} aria-label={`Move ${prompt.title} down`} title="Move down" onClick={() => move(1)}>
          ↓
        </button>
        <button type="button" onClick={onEdit}>
          Edit
        </button>
        {prompt.default ? (
          <button type="button" disabled={!prompt.edited && prompt.enabled} onClick={() => actions.reset.mutate(prompt.id)}>
            Reset to default
          </button>
        ) : (
          <button type="button" className="danger" onClick={() => setConfirming(true)}>
            Delete
          </button>
        )}
      </div>
      <p className="prompt-body muted">{prompt.body}</p>
      {confirming ? (
        <Dialog title="Delete this prompt?" onClose={() => setConfirming(false)}>
          <p>“{prompt.title}” is removed. New chats will not get it.</p>
          <div className="actions end">
            <button type="button" onClick={() => setConfirming(false)}>
              Cancel
            </button>
            <button type="button" className="danger" onClick={() => actions.remove.mutate(prompt.id)}>
              Delete
            </button>
          </div>
        </Dialog>
      ) : null}
    </li>
  )
}

/** The owner's system prompts and pre-prompts, and SageBox's own instructions, read only. */
export function PromptSettings() {
  const prompts = usePrompts()
  const [draft, setDraft] = useState<Draft | null>(null)
  if (!prompts.data) return <p className="muted">{prompts.isError ? describeError(prompts.error) : 'Loading...'}</p>

  return (
    <div className="prompt-settings">
      <h2>Assistant instructions</h2>
      <p className="muted">What the assistant is told before you say anything. Changes take effect in new chats; a chat that already started keeps what it began with.</p>

      {KINDS.map(({ kind, title, about, add }) => {
        const listed = prompts.data.prompts.filter((p) => p.kind === kind)
        return (
          <section key={kind} aria-label={title}>
            <h3>{title}</h3>
            <p className="muted">{about}</p>
            <ul>
              {listed.map((prompt, index) => (
                <PromptRow
                  key={prompt.id}
                  prompt={prompt}
                  index={index}
                  siblings={listed}
                  onEdit={() => setDraft({ id: prompt.id, kind, title: prompt.title, body: prompt.body })}
                />
              ))}
            </ul>
            <button type="button" onClick={() => setDraft({ id: null, kind, title: '', body: '' })}>
              {add}
            </button>
          </section>
        )
      })}

      <section aria-label="Built into SageBox">
        <h3>Built into SageBox</h3>
        <p className="muted">
          Locked. It covers untrusted router data, secrets and approval before changes. Your prompts come after it and cannot replace it, and no change reaches a router without your approval
          whatever the assistant is told.
        </p>
        <ul>
          {prompts.data.locked.map((section) => (
            <li key={section.title} className="card prompt">
              <details>
                <summary>
                  <strong>{section.title}</strong> <span className="chip">Locked</span>
                </summary>
                <pre className="prompt-locked">{section.body}</pre>
              </details>
            </li>
          ))}
        </ul>
      </section>
      {draft ? <Editor draft={draft} onClose={() => setDraft(null)} /> : null}
    </div>
  )
}
