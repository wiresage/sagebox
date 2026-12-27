import type { ReactNode } from 'react'

import { describeError } from '../api/client'
import { useDashboard, useMetrics } from '../api/hooks'
import type { Router } from '../api/types'
import { Meter } from '../components/Meter'
import { Sparkline } from '../components/Sparkline'
import { formatBitRate, formatBytes, percent } from '../lib/format'
import { useHistory } from '../lib/history'

function Panel({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="card panel" aria-label={title}>
      <h2>{title}</h2>
      {children}
    </section>
  )
}

function Line({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="line">
      <span>{label}</span>
      <span className="muted">{value}</span>
    </div>
  )
}

export function DashboardView({ router }: { router: Router }) {
  const dashboard = useDashboard(router.id)
  const metrics = useMetrics(router.id).data?.metrics
  const cpu = useHistory(`${router.id}:cpu`)
  const memory = useHistory(`${router.id}:memory`)
  const rx = useHistory(`${router.id}:total:rx`)
  const tx = useHistory(`${router.id}:total:tx`)
  const info = dashboard.data?.info

  if (dashboard.isError) return <p className="error-text">{describeError(dashboard.error)}</p>
  if (!info) return <p className="muted">Reading {router.title}...</p>

  const diskUsed = percent(info.total_disk - info.free_disk, info.total_disk)
  const connections = metrics?.connections ?? null
  const speed = metrics?.cpu_frequency ? ` · ${metrics.cpu_frequency} MHz` : ''

  return (
    <section className="page">
      <header className="page-head">
        <div>
          <h1>{info.identity || router.title}</h1>
          <p className="muted">
            RouterOS {info.version} · {info.board_name} · {info.architecture} · up {info.uptime}
          </p>
          <p className="muted">
            {router.title} · {router.host}:{router.port}
          </p>
        </div>
      </header>

      <div className="cards">
        <div className="card">
          <Meter label="CPU" value={info.cpu_load} detail={`${info.cpu_count} core${info.cpu_count === 1 ? '' : 's'}${speed}`} />
          <div className="spark">
            <Sparkline values={cpu} label="CPU load" />
          </div>
        </div>
        <div className="card">
          <Meter label="Memory" value={info.memory_used_percent} detail={`${formatBytes(info.total_memory - info.free_memory)} of ${formatBytes(info.total_memory)}`} />
          <div className="spark">
            <Sparkline values={memory} label="Memory use" />
          </div>
        </div>
        <div className="card">
          <Meter label="Disk" value={diskUsed} detail={`${formatBytes(info.free_disk)} free of ${formatBytes(info.total_disk)}`} />
        </div>
        {connections === null ? null : (
          <div className="card">
            <Meter
              label="Connections"
              value={percent(connections, metrics?.max_connections ?? 0)}
              detail={`${connections.toLocaleString()} tracked of ${metrics?.max_connections?.toLocaleString() ?? 'unknown'}`}
            />
          </div>
        )}
        <div className="card wide">
          <div className="meter-head">
            <span>Traffic, all interfaces</span>
          </div>
          <div className="traffic-now">
            <strong>↓ {formatBitRate(rx[rx.length - 1] ?? 0)}</strong>
            <strong>↑ {formatBitRate(tx[tx.length - 1] ?? 0)}</strong>
          </div>
          <div className="spark">
            <Sparkline values={rx} max={1000} label="Received" />
          </div>
          <div className="spark up">
            <Sparkline values={tx} max={1000} label="Sent" />
          </div>
        </div>
      </div>

      {metrics ? (
        <div className="cards panels">
          {metrics.cpus.length > 0 ? (
            <Panel title="CPU per core">
              {metrics.cpus.map((core) => (
                <div key={core.name} className="core">
                  <Meter label={core.name} value={core.load} detail={core.irq || core.disk ? `IRQ ${core.irq}% · disk ${core.disk}%` : undefined} />
                </div>
              ))}
            </Panel>
          ) : null}
          <Panel title="Interfaces, now">
            {metrics.interfaces.length === 0 ? <p className="muted">No interface is reporting.</p> : null}
            {metrics.interfaces.map((i) => (
              <Line
                key={i.name}
                label={i.name}
                value={`↓ ${formatBitRate(i.rx)}  ↑ ${formatBitRate(i.tx)}${i.errors ? `  · ${i.errors} errors/s` : ''}${i.drops ? `  · ${i.drops} drops/s` : ''}`}
              />
            ))}
          </Panel>
          <Panel title="Health and storage">
            {metrics.health.map((h) => (
              <Line key={h.name} label={h.name} value={`${h.value} ${h.unit}`} />
            ))}
            {metrics.health.length === 0 ? <Line label="Sensors" value="none on this router" /> : null}
            {metrics.bad_blocks !== null ? <Line label="Bad blocks" value={`${metrics.bad_blocks}%`} /> : null}
            {metrics.written_sectors !== null ? <Line label="Written sectors" value={metrics.written_sectors.toLocaleString()} /> : null}
          </Panel>
        </div>
      ) : null}
    </section>
  )
}
