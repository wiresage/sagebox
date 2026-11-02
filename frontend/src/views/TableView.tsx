import { useMemo } from 'react'

import { describeError } from '../api/client'
import { useTable, useTableSpecs } from '../api/hooks'
import type { Router } from '../api/types'
import { DataTable } from '../components/DataTable'

export function TableView({ router, name }: { router: Router; name: string }) {
  const specs = useTableSpecs()
  const spec = specs.data?.find((s) => s.name === name)
  const table = useTable(router.id, name, spec?.tail ? 3000 : 5000)

  // Log tails arrive oldest first; show the newest on top.
  const rows = useMemo(() => {
    const data = table.data
    if (!data) return []
    return data.spec.tail ? [...data.rows].reverse() : data.rows
  }, [table.data])

  if (table.isError) return <p className="error-text">{describeError(table.error)}</p>
  const heading = table.data?.spec ?? spec

  return (
    <section className="page">
      <header className="page-head">
        <div>
          <h1>{heading?.title ?? name}</h1>
          <p className="muted">
            {router.title}
            {heading?.description ? ` · ${heading.description}` : ''}
            {table.data?.truncated ? ` · showing ${table.data.rows.length} of ${table.data.total}` : ''}
          </p>
        </div>
      </header>
      {table.data ? <DataTable columns={table.data.spec.columns} rows={rows} /> : <p className="muted">Reading {router.title}...</p>}
    </section>
  )
}
