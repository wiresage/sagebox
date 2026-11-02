import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useRef, useState, type KeyboardEvent } from 'react'

import { api } from '../api/client'
import type { Hit } from '../api/types'
import { hitHash } from '../lib/hits'
import { Dialog } from './Dialog'
import { Icon } from './Icon'

const GROUPS: { label: string; kinds: Hit['kind'][] }[] = [
  { label: 'Go to', kinds: ['view'] },
  { label: 'On this router', kinds: ['row'] },
  { label: 'RouterOS menus and settings', kinds: ['menu', 'command', 'parameter'] },
]

export function SearchPalette({ routerId, onClose }: { routerId: string | null; onClose: () => void }) {
  const [query, setQuery] = useState('')
  const [debounced, setDebounced] = useState('')
  const [active, setActive] = useState(0)
  const timer = useRef<number | undefined>(undefined)

  const search = useQuery({
    queryKey: ['search', routerId, debounced],
    queryFn: () => api.get<{ results: Hit[] }>(`/api/search?q=${encodeURIComponent(debounced)}${routerId ? `&router=${encodeURIComponent(routerId)}` : ''}`),
    enabled: debounced.trim().length > 0,
    placeholderData: keepPreviousData,
    staleTime: 10_000,
    retry: false,
  })

  const grouped = GROUPS.map((group) => ({ ...group, hits: (search.data?.results ?? []).filter((h) => group.kinds.includes(h.kind)) })).filter((g) => g.hits.length > 0)
  const flat = grouped.flatMap((g) => g.hits)

  function open(hit: Hit) {
    window.location.assign(hitHash(hit, routerId))
    onClose()
  }

  function onKeyDown(event: KeyboardEvent) {
    if (event.key === 'ArrowDown') {
      event.preventDefault()
      setActive((i) => Math.min(i + 1, Math.max(flat.length - 1, 0)))
    } else if (event.key === 'ArrowUp') {
      event.preventDefault()
      setActive((i) => Math.max(i - 1, 0))
    } else if (event.key === 'Enter') {
      const hit = flat[active]
      if (hit) open(hit)
    }
  }

  const offsets = grouped.map((_, g) => grouped.slice(0, g).reduce((n, previous) => n + previous.hits.length, 0))
  return (
    <Dialog title="Search" onClose={onClose} wide>
      <div className="palette" onKeyDown={onKeyDown}>
        <div className="palette-input">
          <Icon name="search" />
          <input
            autoFocus
            aria-label="Search"
            placeholder={routerId ? 'Search views, RouterOS menus and settings, and this router' : 'Search views and RouterOS menus and settings'}
            value={query}
            onChange={(event) => {
              const value = event.target.value
              setQuery(value)
              setActive(0)
              window.clearTimeout(timer.current)
              timer.current = window.setTimeout(() => setDebounced(value), 120)
            }}
          />
        </div>
        {search.isError ? <p className="error-text">The search failed.</p> : null}
        {debounced.trim() && !search.isFetching && flat.length === 0 && !search.isError ? <p className="muted palette-empty">Nothing found.</p> : null}
        {!debounced.trim() ? <p className="muted palette-empty">Type to search. Try "dhcp lease time", "firewall", or a router interface name.</p> : null}
        <div className="palette-results" role="listbox" aria-label="Results">
          {grouped.map((group, groupIndex) => (
            <div key={group.label}>
              <div className="nav-sub">{group.label}</div>
              {group.hits.map((hit, hitIndex) => {
                const mine = (offsets[groupIndex] ?? 0) + hitIndex
                return (
                  <button
                    key={`${hit.kind}-${hit.title}-${mine}`}
                    type="button"
                    role="option"
                    aria-selected={mine === active}
                    className={`palette-hit${mine === active ? ' active' : ''}`}
                    onMouseEnter={() => setActive(mine)}
                    onClick={() => open(hit)}
                  >
                    <span className="palette-kind">{hit.kind}</span>
                    <span className="palette-title">{hit.title}</span>
                    {hit.subtitle ? <span className="palette-sub">{hit.subtitle}</span> : null}
                  </button>
                )
              })}
            </div>
          ))}
        </div>
      </div>
    </Dialog>
  )
}
