import { useState } from 'react'

import type { EditField, Row } from '../api/types'
import { Dialog } from '../components/Dialog'
import type { Proposed } from './actions-context'

function startValue(row: Row | undefined, field: EditField): string {
  const value = row?.[field.name]
  if (value === undefined || value === null) return ''
  return Array.isArray(value) ? value.join(',') : String(value)
}

/**
 * The form of one row of a table: blank for a new row, filled in for a change. It only collects values. What they mean for the
 * router is decided on the server, which validates them, renders the commands and asks for approval.
 */
export function RowForm({
  title,
  fields,
  row,
  onSubmit,
  onClose,
}: {
  title: string
  fields: EditField[]
  /** The row being changed; none for a new row. */
  row?: Row
  onSubmit: (values: Record<string, string>) => Promise<Proposed>
  onClose: () => void
}) {
  const initial = Object.fromEntries(fields.map((field) => [field.name, startValue(row, field)]))
  const [values, setValues] = useState<Record<string, string>>(initial)
  const [problem, setProblem] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  async function submit() {
    // A new row sends what was filled in; a change sends only what was changed, so nothing else is touched.
    const sent = Object.fromEntries(Object.entries(values).filter(([name, value]) => (row ? value !== initial[name] : value.trim() !== '')))
    setBusy(true)
    setProblem(null)
    const result = await onSubmit(sent)
    setBusy(false)
    if (result.ok) onClose()
    else setProblem(result.problem)
  }

  return (
    <Dialog title={title} onClose={onClose}>
      <form
        className="form"
        onSubmit={(event) => {
          event.preventDefault()
          void submit()
        }}
      >
        {fields.map((field) => (
          <label key={field.name} className="gu-field">
            {field.label}
            {field.required && !row ? ' *' : ''}
            {field.kind === 'enum' ? (
              <select value={values[field.name] ?? ''} onChange={(event) => setValues({ ...values, [field.name]: event.target.value })}>
                <option value="">{row ? '(no change)' : 'Choose'}</option>
                {field.options.map((option) => (
                  <option key={option} value={option}>
                    {option}
                  </option>
                ))}
              </select>
            ) : (
              <input
                value={values[field.name] ?? ''}
                inputMode={field.kind === 'int' ? 'numeric' : undefined}
                autoComplete="off"
                spellCheck={false}
                onChange={(event) => setValues({ ...values, [field.name]: event.target.value })}
              />
            )}
          </label>
        ))}
        <p className="muted">Nothing changes on the router yet. You see the exact commands on a card and approve them there.</p>
        {problem ? (
          <p className="error-text" role="alert">
            {problem}
          </p>
        ) : null}
        <div className="actions end">
          <button type="button" onClick={onClose}>
            Cancel
          </button>
          <button type="submit" className="primary" disabled={busy}>
            {busy ? 'Checking...' : 'Propose the change'}
          </button>
        </div>
      </form>
    </Dialog>
  )
}
