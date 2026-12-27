import { useMemo, useState, type ReactNode } from 'react'

import type { Column, Row } from '../api/types'
import { cellText } from '../lib/format'

type Sort = { key: string; direction: 1 | -1 } | null

function compare(a: unknown, b: unknown): number {
  if (typeof a === 'number' && typeof b === 'number') return a - b
  return String(a ?? '').localeCompare(String(b ?? ''), undefined, { numeric: true, sensitivity: 'base' })
}

function Cell({ column, value }: { column: Column; value: unknown }) {
  if (column.kind === 'status') {
    const up = value === true || value === 'true'
    return (
      <span className={`status ${up ? 'up' : 'down'}`}>
        <span className="dot" aria-hidden="true" />
        {up ? 'up' : 'down'}
      </span>
    )
  }
  if (column.kind === 'list' && Array.isArray(value)) {
    return (
      <span className="chips">
        {value.map((item, i) => (
          <span key={`${String(item)}-${i}`} className="chip">
            {String(item)}
          </span>
        ))}
      </span>
    )
  }
  const text = cellText(value, column.kind)
  if (column.kind === 'flag') return text ? <span className="flag">{text}</span> : null
  const className = column.kind === 'mono' ? 'mono' : undefined
  return <span className={className}>{text}</span>
}

export function DataTable({
  columns,
  rows,
  empty = 'Nothing to show.',
  initialSort = null,
  toolbar,
  rowActions,
}: {
  columns: Column[]
  rows: Row[]
  empty?: string
  initialSort?: Sort
  /** Next to the filter, for example an Add button. */
  toolbar?: ReactNode
  /** A cell at the end of each row, for example Edit and Remove. */
  rowActions?: (row: Row) => ReactNode
}) {
  const [filter, setFilter] = useState('')
  const [sort, setSort] = useState<Sort>(initialSort)

  const visible = useMemo(() => {
    const needle = filter.trim().toLowerCase()
    let result = rows
    if (needle) {
      result = rows.filter((row) => columns.some((c) => cellText(row[c.key], c.kind).toLowerCase().includes(needle)))
    }
    if (sort) {
      const { key, direction } = sort
      result = [...result].sort((a, b) => direction * compare(a[key], b[key]))
    }
    return result
  }, [rows, columns, filter, sort])

  function toggle(key: string) {
    setSort((current) => (current?.key === key ? (current.direction === 1 ? { key, direction: -1 } : null) : { key, direction: 1 }))
  }

  return (
    <div className="table-wrap">
      <div className="table-tools">
        <input
          type="search"
          placeholder="Filter"
          aria-label="Filter rows"
          value={filter}
          onChange={(event) => setFilter(event.target.value)}
        />
        <span className="muted">
          {visible.length === rows.length ? '' : `${visible.length} of `}
          {rows.length === 1 ? '1 row' : `${rows.length} rows`}
        </span>
        {toolbar ? <span className="table-toolbar">{toolbar}</span> : null}
      </div>
      <div className="table-scroll">
        <table className="data">
          <thead>
            <tr>
              {columns.map((c) => (
                <th key={c.key} className={c.kind === 'number' || c.kind === 'bytes' ? 'num' : undefined}>
                  <button type="button" onClick={() => toggle(c.key)} aria-label={`Sort by ${c.title}`}>
                    {c.title}
                    {sort?.key === c.key ? <span aria-hidden="true">{sort.direction === 1 ? ' ▲' : ' ▼'}</span> : null}
                  </button>
                </th>
              ))}
              {rowActions ? <th aria-label="Actions" /> : null}
            </tr>
          </thead>
          <tbody>
            {visible.map((row, index) => (
              <tr key={`${String(row['.id'] ?? index)}-${index}`}>
                {columns.map((c) => (
                  <td key={c.key} className={c.kind === 'number' || c.kind === 'bytes' ? 'num' : undefined}>
                    <Cell column={c} value={row[c.key]} />
                  </td>
                ))}
                {rowActions ? <td className="row-actions">{rowActions(row)}</td> : null}
              </tr>
            ))}
            {visible.length === 0 ? (
              <tr>
                <td colSpan={columns.length + (rowActions ? 1 : 0)} className="empty">
                  {empty}
                </td>
              </tr>
            ) : null}
          </tbody>
        </table>
      </div>
    </div>
  )
}
