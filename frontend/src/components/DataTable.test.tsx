import { fireEvent, render, screen, within } from '@testing-library/react'

import type { Column } from '../api/types'
import { DataTable } from './DataTable'

const columns: Column[] = [
  { key: 'name', title: 'Name', kind: 'text' },
  { key: 'running', title: 'Link', kind: 'status' },
  { key: 'rx-byte', title: 'Rx', kind: 'bytes' },
  { key: 'topics', title: 'Topics', kind: 'list' },
]

const rows = [
  { '.id': '*1', name: 'ether2', running: true, 'rx-byte': 2048, topics: ['system', 'info'] },
  { '.id': '*2', name: 'ether10', running: false, 'rx-byte': 10, topics: [] },
  { '.id': '*3', name: 'bridge', running: true, 'rx-byte': 5000, topics: ['interface'] },
]

function names(): string[] {
  return screen
    .getAllByRole('row')
    .slice(1)
    .map((row) => within(row).getAllByRole('cell')[0]?.textContent ?? '')
}

describe('DataTable', () => {
  it('renders every row with formatted cells', () => {
    render(<DataTable columns={columns} rows={rows} />)
    expect(names()).toEqual(['ether2', 'ether10', 'bridge'])
    expect(screen.getByText('2.00 KiB')).toBeInTheDocument()
    expect(screen.getAllByText('up')).toHaveLength(2)
    expect(screen.getByText('down')).toBeInTheDocument()
    expect(screen.getByText('system')).toBeInTheDocument()
    expect(screen.getByText('3 rows')).toBeInTheDocument()
  })

  it('filters by what the cells show', () => {
    render(<DataTable columns={columns} rows={rows} />)
    fireEvent.change(screen.getByLabelText('Filter rows'), { target: { value: '2.00 kib' } })
    expect(names()).toEqual(['ether2'])
    expect(screen.getByText('1 of 3 rows')).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Filter rows'), { target: { value: 'down' } })
    expect(names()).toEqual(['ether10'])
    fireEvent.change(screen.getByLabelText('Filter rows'), { target: { value: 'zzz' } })
    expect(screen.getByText('Nothing to show.')).toBeInTheDocument()
  })

  it('sorts naturally, then descending, then back to the original order', () => {
    render(<DataTable columns={columns} rows={rows} />)
    const sortByName = screen.getByRole('button', { name: 'Sort by Name' })
    fireEvent.click(sortByName)
    expect(names()).toEqual(['bridge', 'ether2', 'ether10'])
    fireEvent.click(sortByName)
    expect(names()).toEqual(['ether10', 'ether2', 'bridge'])
    fireEvent.click(sortByName)
    expect(names()).toEqual(['ether2', 'ether10', 'bridge'])
  })

  it('sorts numbers as numbers', () => {
    render(<DataTable columns={columns} rows={rows} />)
    fireEvent.click(screen.getByRole('button', { name: 'Sort by Rx' }))
    expect(names()).toEqual(['ether10', 'ether2', 'bridge'])
  })

  it('counts one row as one row', () => {
    render(<DataTable columns={columns} rows={rows.slice(0, 1)} />)
    expect(screen.getByText('1 row')).toBeInTheDocument()
  })
})
