import { describeError } from '../api/client'
import { useDashboard } from '../api/hooks'
import type { Router } from '../api/types'
import { Meter } from '../components/Meter'
import { Sparkline } from '../components/Sparkline'
import { formatBytes } from '../lib/format'
import { useHistory } from '../lib/history'

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <div className="fact">
      <span className="muted">{label}</span>
      <strong>{value || 'unknown'}</strong>
    </div>
  )
}

export function DashboardView({ router }: { router: Router }) {
  const dashboard = useDashboard(router.id)
  const cpu = useHistory(`${router.id}:cpu`)
  const memory = useHistory(`${router.id}:memory`)
  const info = dashboard.data?.info

  if (dashboard.isError) return <p className="error-text">{describeError(dashboard.error)}</p>
  if (!info) return <p className="muted">Reading {router.title}...</p>

  const diskUsed = info.total_disk > 0 ? Math.round((100 * (info.total_disk - info.free_disk)) / info.total_disk) : 0

  return (
    <section className="page">
      <header className="page-head">
        <div>
          <h1>{info.identity || router.title}</h1>
          <p className="muted">
            {router.title} · {router.host}:{router.port}
          </p>
        </div>
      </header>

      <div className="facts-grid" aria-label="Router facts">
        <Fact label="RouterOS" value={info.version} />
        <Fact label="Board" value={info.board_name} />
        <Fact label="Architecture" value={info.architecture} />
        <Fact label="Uptime" value={info.uptime} />
      </div>

      <div className="cards">
        <div className="card">
          <Meter label="CPU" value={info.cpu_load} detail={`${info.cpu_count} core${info.cpu_count === 1 ? '' : 's'}`} />
          <div className="spark">
            <Sparkline values={cpu} label="CPU load" />
          </div>
        </div>
        <div className="card">
          <Meter
            label="Memory"
            value={info.memory_used_percent}
            detail={`${formatBytes(info.total_memory - info.free_memory)} of ${formatBytes(info.total_memory)}`}
          />
          <div className="spark">
            <Sparkline values={memory} label="Memory use" />
          </div>
        </div>
        <div className="card">
          <Meter label="Disk" value={diskUsed} detail={`${formatBytes(info.free_disk)} free of ${formatBytes(info.total_disk)}`} />
        </div>
      </div>
    </section>
  )
}
