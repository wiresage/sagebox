import { FitAddon } from '@xterm/addon-fit'
import { Terminal } from '@xterm/xterm'
import '@xterm/xterm/css/xterm.css'
import { useEffect, useRef, useState } from 'react'

import type { Router } from '../api/types'
import { Icon } from '../components/Icon'

type Status = 'connecting' | 'open' | 'closed' | 'error'

/** A console on the router, over a WebSocket to an SSH shell. Typing here is the user's own hands, so it is not a "change request". */
export function TerminalView({ router }: { router: Router }) {
  const host = useRef<HTMLDivElement>(null)
  const [status, setStatus] = useState<Status>('connecting')
  const [detail, setDetail] = useState('')
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    const element = host.current
    if (!element) return
    const term = new Terminal({
      cursorBlink: true,
      fontFamily: 'ui-monospace, "Cascadia Mono", "SF Mono", Menlo, Consolas, monospace',
      fontSize: 13,
      scrollback: 5000,
      theme: { background: '#0b0f14', foreground: '#d7dde5' },
    })
    const fit = new FitAddon()
    term.loadAddon(fit)
    term.open(element)
    fit.fit()

    const scheme = window.location.protocol === 'https:' ? 'wss' : 'ws'
    const socket = new WebSocket(`${scheme}://${window.location.host}/ws/terminal/${encodeURIComponent(router.id)}?cols=${term.cols}&rows=${term.rows}`)
    socket.binaryType = 'arraybuffer'
    const encoder = new TextEncoder()

    socket.onopen = () => setStatus('open')
    socket.onmessage = (event: MessageEvent<ArrayBuffer | string>) => {
      if (typeof event.data === 'string') {
        const message = JSON.parse(event.data) as { type: string; message?: string }
        if (message.type === 'error') {
          setDetail(message.message ?? 'The terminal could not be opened.')
          setStatus('error')
        } else if (message.type === 'closed') {
          setStatus('closed')
        }
        return
      }
      term.write(new Uint8Array(event.data))
    }
    socket.onclose = () => setStatus((current) => (current === 'error' ? current : 'closed'))

    const input = term.onData((data) => {
      if (socket.readyState === WebSocket.OPEN) socket.send(encoder.encode(data))
    })
    const resize = () => {
      fit.fit()
      if (socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ type: 'resize', cols: term.cols, rows: term.rows }))
    }
    const observer = new ResizeObserver(resize)
    observer.observe(element)
    term.focus()

    return () => {
      observer.disconnect()
      input.dispose()
      socket.close()
      term.dispose()
    }
  }, [router.id, attempt])

  return (
    <section className="page terminal-page">
      <header className="page-head">
        <div>
          <h1>Terminal</h1>
          <p className="muted">
            {router.title} · {router.host}:{router.port} · you type every command yourself
          </p>
        </div>
        <div className="actions">
          <span className={`badge ${status === 'open' ? '' : status === 'connecting' ? '' : 'bad'}`}>{status}</span>
          {status === 'closed' || status === 'error' ? (
            <button
              type="button"
              onClick={() => {
                setStatus('connecting')
                setDetail('')
                setAttempt((n) => n + 1)
              }}
            >
              <Icon name="refresh" /> Reconnect
            </button>
          ) : null}
        </div>
      </header>
      {detail ? <p className="error-text">{detail}</p> : null}
      <div className="terminal-host" ref={host} />
    </section>
  )
}
