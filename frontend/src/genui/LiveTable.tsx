import { useMemo } from 'react'

import { describeError } from '../api/client'
import { useRouters, useTable } from '../api/hooks'
import type { Column, Row } from '../api/types'
import { DataTable } from '../components/DataTable'

type Source = { feed: 'table'; router: string; table: string }

function Live({ title, source }: { title?: string; source: Source }) {
  const routers = useRouters()
  const found = routers.data?.find((r) => r.id === source.router || r.title.toLowerCase() === source.router.toLowerCase())
  const table = useTable(found?.id ?? '', source.table, 5000)
  const rows = useMemo(() => {
    const data = table.data
    if (!data) return []
    return data.spec.tail ? [...data.rows].reverse() : data.rows
  }, [table.data])

  if (routers.isSuccess && !found) return <p className="error-text">The view names a router that is not saved: {source.router}.</p>
  if (table.isError) return <p className="error-text">{describeError(table.error)}</p>
  return (
    <div className="gu-table">
      <strong>{title ?? table.data?.spec.title ?? source.table}</strong>
      {table.data ? <DataTable columns={table.data.spec.columns} rows={rows} /> : <p className="muted">Reading {source.router}...</p>}
    </div>
  )
}

/** A table of a router's rows: live from one of the app's table views, or fixed columns and rows that the assistant wrote. */
export function LiveTable({
  title,
  source,
  columns,
  rows,
}: {
  title?: string
  source?: Source
  columns?: string[]
  rows?: (string | number | boolean)[][]
}) {
  if (source) return <Live title={title} source={source} />
  const cols: Column[] = (columns ?? []).map((label, index) => ({ key: String(index), title: label, kind: 'text' }))
  const data: Row[] = (rows ?? []).map((row) => Object.fromEntries(row.map((value, index) => [String(index), value])))
  return (
    <div className="gu-table">
      {title ? <strong>{title}</strong> : null}
      <DataTable columns={cols} rows={data} />
    </div>
  )
}
