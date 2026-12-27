import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useEffect, useRef, useState, type KeyboardEvent } from 'react'

import { api } from '../api/client'
import type { Hit, Router, TableSpec } from '../api/types'
import { fuzzy, wordMarks } from '../lib/fuzzy'
import { hitHash } from '../lib/hits'
import { href, SETTINGS_SECTIONS } from '../lib/route'

export type PaletteAction = { title: string; hint?: string; run: () => void }

type Entry = { group: string; title: string; sub: string; kind: string; marks: number[]; key: string; run: () => void }

const RECENT = 'sagebox.palette.recent'

function readRecent(): string[] {
  try {
    const stored: unknown = JSON.parse(window.localStorage.getItem(RECENT) ?? '[]')
    return Array.isArray(stored) ? stored.filter((k): k is string => typeof k === 'string') : []
  } catch {
    return []
  }
}

function remember(key: string) {
  try {
    window.localStorage.setItem(RECENT, JSON.stringify([key, ...readRecent().filter((k) => k !== key)].slice(0, 5)))
  } catch {
    // a convenience only
  }
}

function Marked({ text, marks }: { text: string; marks: number[] }) {
  if (marks.length === 0) return <>{text}</>
  const wanted = new Set(marks)
  const parts: { text: string; mark: boolean }[] = []
  Array.from(text).forEach((letter, i) => {
    const mark = wanted.has(i)
    const last = parts[parts.length - 1]
    if (last && last.mark === mark) last.text += letter
    else parts.push({ text: letter, mark })
  })
  return <>{parts.map((p, i) => (p.mark ? <mark key={i}>{p.text}</mark> : <span key={i}>{p.text}</span>))}</>
}

/**
 * The command palette. Suggestions are there before anything is typed and narrow as the person types.
 * A first character picks what is searched: ">" commands, "/" RouterOS menus, "@" the rows of this router.
 */
export function SearchPalette({
  routerId,
  routers,
  specs,
  actions,
  onClose,
}: {
  routerId: string | null
  routers: Router[]
  specs: TableSpec[]
  actions: PaletteAction[]
  onClose: () => void
}) {
  const [text, setText] = useState('')
  const [debounced, setDebounced] = useState('')
  const [active, setActive] = useState(0)
  const [recent] = useState(readRecent)
  const list = useRef<HTMLDivElement>(null)

  const mode = text.startsWith('>') ? 'commands' : text.startsWith('/') ? 'menus' : text.startsWith('@') ? 'rows' : 'all'
  const query = (mode === 'all' ? text : text.slice(1)).trim()
  const asked = mode === 'commands' ? '' : query

  useEffect(() => {
    const timer = window.setTimeout(() => setDebounced(asked), 120)
    return () => window.clearTimeout(timer)
  }, [asked])

  const search = useQuery({
    queryKey: ['search', routerId, debounced],
    queryFn: () => api.get<{ results: Hit[] }>(`/api/search?q=${encodeURIComponent(debounced)}${routerId ? `&router=${encodeURIComponent(routerId)}` : ''}`),
    enabled: debounced.length > 0,
    placeholderData: keepPreviousData,
    staleTime: 10_000,
    retry: false,
  })

  const go = (hash: string) => () => window.location.assign(hash)
  const view = (title: string, sub: string, hash: string): Entry => ({ group: 'Go to', title, sub, kind: 'view', marks: [], key: `view:${title}`, run: go(hash) })

  const views: Entry[] = [
    ...(routerId
      ? [
          view('Dashboard', 'Resource usage of the router', href.dashboard(routerId)),
          ...specs.map((s) => view(s.title, s.description, href.table(routerId, s.name))),
          view('Menu browser', 'Any RouterOS menu, read only', href.menu(routerId, '/ip/address')),
          view('Terminal', 'A console on the router', href.terminal(routerId)),
        ]
      : []),
    view('Assistant', 'Chat about your routers', href.assistant()),
    view('Routers', 'Saved routers', href.routers()),
    view('Changes', 'Proposals, approvals and history', href.changes()),
    ...SETTINGS_SECTIONS.map((s) => view(`Settings: ${s[0]!.toUpperCase()}${s.slice(1)}`, '', href.settings(s))),
  ]
  const commands: Entry[] = [
    ...actions.map((a) => ({ group: 'Commands', title: a.title, sub: a.hint ?? '', kind: 'command', marks: [], key: `command:${a.title}`, run: a.run })),
    ...routers.map((r) => ({ group: 'Commands', title: `Open router: ${r.title}`, sub: `${r.host}:${r.port}`, kind: 'router', marks: [], key: `router:${r.id}`, run: go(href.dashboard(r.id)) })),
  ]

  function matching(entries: Entry[]): Entry[] {
    return entries
      .map((entry) => ({ entry, found: fuzzy(query, entry.title) }))
      .filter((x) => x.found !== null)
      .sort((a, b) => b.found!.score - a.found!.score)
      .map((x) => ({ ...x.entry, marks: x.found!.marks }))
  }

  const fromServer = (kinds: Hit['kind'][], group: string): Entry[] =>
    debounced && asked
      ? (search.data?.results ?? [])
          .filter((h) => kinds.includes(h.kind))
          .map((h, i) => ({
            group,
            title: h.title,
            sub: h.subtitle,
            kind: h.kind,
            marks: wordMarks(query, h.title),
            key: `${h.kind}:${h.title}:${i}`,
            run: go(hitHash(h, routerId)),
          }))
      : []

  let entries: Entry[]
  if (mode === 'commands') entries = matching(commands)
  else if (mode === 'menus') entries = fromServer(['menu', 'command', 'parameter'], 'RouterOS menus and settings')
  else if (mode === 'rows') entries = fromServer(['row'], 'On this router')
  else if (!query) {
    const all = [...views, ...commands]
    const used = recent.flatMap((key) => all.filter((e) => e.key === key)).map((e) => ({ ...e, group: 'Recently used' }))
    entries = [...used, ...all.filter((e) => !recent.includes(e.key))]
  } else {
    entries = [
      ...matching(views).slice(0, 6),
      ...fromServer(['row'], 'On this router').slice(0, 5),
      ...matching(commands).slice(0, 4),
      ...fromServer(['menu', 'command', 'parameter'], 'RouterOS menus and settings'),
    ]
  }

  const at = Math.min(active, Math.max(entries.length - 1, 0))

  useEffect(() => {
    list.current?.querySelector('[aria-selected="true"]')?.scrollIntoView?.({ block: 'nearest' })
  }, [at, entries.length])

  function open(entry: Entry) {
    if (entry.kind === 'view' || entry.kind === 'command' || entry.kind === 'router') remember(entry.key)
    onClose()
    entry.run()
  }

  function onKeyDown(event: KeyboardEvent) {
    const step = { ArrowDown: 1, ArrowUp: -1, PageDown: 8, PageUp: -8 }[event.key]
    if (step !== undefined) {
      event.preventDefault()
      const size = Math.max(entries.length, 1)
      setActive(Math.abs(step) === 1 ? (at + step + size) % size : Math.max(0, Math.min(at + step, size - 1)))
    } else if (event.key === 'Enter') {
      event.preventDefault()
      const entry = entries[at]
      if (entry) open(entry)
    } else if (event.key === 'Escape') {
      event.preventDefault()
      onClose()
    }
  }

  return (
    <div
      className="palette-overlay"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose()
      }}
    >
      <div className="palette" role="dialog" aria-modal="true" aria-label="Search" onKeyDown={onKeyDown}>
        <input
          autoFocus
          role="combobox"
          aria-label="Search"
          aria-expanded="true"
          aria-controls="palette-results"
          placeholder="Search views, settings and RouterOS. Type > for commands, / for menus, @ for this router"
          spellCheck={false}
          value={text}
          onChange={(event) => {
            setText(event.target.value)
            setActive(0)
          }}
        />
        {search.isError ? <p className="error-text palette-empty">The search failed.</p> : null}
        <div className="palette-results" id="palette-results" role="listbox" aria-label="Results" ref={list}>
          {entries.map((entry, i) => (
            <div key={entry.key}>
              {entry.group !== entries[i - 1]?.group ? <div className="palette-group">{entry.group}</div> : null}
              <button type="button" role="option" aria-selected={i === at} className={`palette-hit${i === at ? ' active' : ''}`} onMouseMove={() => setActive(i)} onClick={() => open(entry)}>
                <span className="palette-title">
                  <Marked text={entry.title} marks={entry.marks} />
                </span>
                <span className="palette-sub">{entry.sub}</span>
                <span className="palette-kind">{entry.kind}</span>
              </button>
            </div>
          ))}
          {entries.length === 0 && !search.isFetching ? (
            <p className="muted palette-empty">{mode === 'rows' && !query ? 'Type to search the rows of this router.' : mode === 'menus' && !query ? 'Type a menu or setting, for example /ip pool.' : 'Nothing found.'}</p>
          ) : null}
        </div>
        <div className="palette-foot">↑↓ move · Enter open · Esc close · &gt; commands · / menus · @ this router</div>
      </div>
    </div>
  )
}
