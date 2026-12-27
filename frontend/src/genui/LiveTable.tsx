import { useMemo, useState } from 'react'

import { describeError } from '../api/client'
import { useRouters, useTable } from '../api/hooks'
import type { Column, Row, TableEdit } from '../api/types'
import { DataTable } from '../components/DataTable'
import { Icon } from '../components/Icon'
import { cellText } from '../lib/format'
import { useViewActions } from './actions-context'
import { RowForm } from './RowForm'

type Source = { feed: 'table'; router: string; table: string }
type Form = { row?: Row } | null

const isTrue = (value: unknown) => value === true || value === 'true'

/** A few words that name a row in the title of a change: its first two filled-in editable fields, not the comment. */
function rowLabel(edit: TableEdit | null, columns: Column[], row: Row): string {
  const keys = edit ? edit.fields.map((field) => field.name).filter((name) => name !== 'comment') : columns.map((column) => column.key)
  return keys
    .map((key) => cellText(row[key], columns.find((column) => column.key === key)?.kind ?? 'text'))
    .filter((text) => text !== '')
    // A name is enough by itself; a row without one needs two values to be told apart.
    .slice(0, keys[0] === 'name' ? 1 : 2)
    .join(' ')
}

function Live({ title, source, editable }: { title?: string; source: Source; editable: boolean }) {
  const routers = useRouters()
  const { propose } = useViewActions()
  const found = routers.data?.find((r) => r.id === source.router || r.title.toLowerCase() === source.router.toLowerCase())
  const table = useTable(found?.id ?? '', source.table, 5000)
  const [form, setForm] = useState<Form>(null)
  const [problem, setProblem] = useState<string | null>(null)
  const rows = useMemo(() => {
    const data = table.data
    if (!data) return []
    return data.spec.tail ? [...data.rows].reverse() : data.rows
  }, [table.data])

  if (routers.isSuccess && !found) return <p className="error-text">The view names a router that is not saved: {source.router}.</p>
  if (table.isError) return <p className="error-text">{describeError(table.error)}</p>

  const spec = table.data?.spec
  const edit: TableEdit | null = editable && spec?.edit ? spec.edit : null
  const columns = spec?.columns ?? []

  function ask(op: string, row: Row | undefined, values: Record<string, string>) {
    return propose('routeros.edit_row', {
      router: source.router,
      table: source.table,
      op,
      ...(row ? { id: String(row['.id'] ?? '') } : {}),
      values,
      label: row ? rowLabel(edit, columns, row) : '',
    })
  }

  async function quick(op: string, row: Row) {
    setProblem(null)
    const result = await ask(op, row, {})
    if (!result.ok) setProblem(result.problem)
  }

  return (
    <div className="gu-table">
      <strong>{title ?? spec?.title ?? source.table}</strong>
      {problem ? <p className="error-text">{problem}</p> : null}
      {table.data ? (
        <DataTable
          columns={columns}
          rows={rows}
          toolbar={
            edit?.can_add ? (
              <button type="button" onClick={() => setForm({})}>
                <Icon name="plus" size={14} /> Add
              </button>
            ) : null
          }
          rowActions={
            edit
              ? (row) =>
                  isTrue(row.dynamic) || !row['.id'] ? null : (
                    <span className="row-buttons">
                      <button type="button" className="icon-button" aria-label="Edit" title="Edit" onClick={() => setForm({ row })}>
                        <Icon name="edit" size={14} />
                      </button>
                      {edit.can_toggle ? (
                        <button type="button" onClick={() => void quick(isTrue(row.disabled) ? 'enable' : 'disable', row)}>
                          {isTrue(row.disabled) ? 'Enable' : 'Disable'}
                        </button>
                      ) : null}
                      {edit.can_remove ? (
                        <button type="button" className="icon-button" aria-label="Remove" title="Remove" onClick={() => void quick('remove', row)}>
                          <Icon name="trash" size={14} />
                        </button>
                      ) : null}
                    </span>
                  )
              : undefined
          }
        />
      ) : (
        <p className="muted">Reading {source.router}...</p>
      )}
      {form && edit ? (
        <RowForm
          title={form.row ? `Change ${rowLabel(edit, columns, form.row) || 'this row'}` : `Add to ${spec?.title ?? source.table}`}
          fields={edit.fields}
          row={form.row}
          onSubmit={(values) => ask(form.row ? 'set' : 'add', form.row, values)}
          onClose={() => setForm(null)}
        />
      ) : null}
    </div>
  )
}

/** A table of a router's rows: live from one of the app's table views, or fixed columns and rows that the assistant wrote. */
export function LiveTable({
  title,
  source,
  columns,
  rows,
  editable = false,
}: {
  title?: string
  source?: Source
  columns?: string[]
  rows?: (string | number | boolean)[][]
  editable?: boolean
}) {
  if (source) return <Live title={title} source={source} editable={editable} />
  const cols: Column[] = (columns ?? []).map((label, index) => ({ key: String(index), title: label, kind: 'text' }))
  const data: Row[] = (rows ?? []).map((row) => Object.fromEntries(row.map((value, index) => [String(index), value])))
  return (
    <div className="gu-table">
      {title ? <strong>{title}</strong> : null}
      <DataTable columns={cols} rows={data} />
    </div>
  )
}
