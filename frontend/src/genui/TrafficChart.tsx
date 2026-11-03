import { useRouters, useTraffic } from '../api/hooks'
import { formatBitRate } from '../lib/format'
import { useHistory } from '../lib/history'

const WIDTH = 560

function scale(values: number[], top: number, height: number): string {
  const pad = 6
  const step = values.length > 1 ? (WIDTH - 2 * pad) / (values.length - 1) : 0
  return values.map((v, i) => `${(pad + i * step).toFixed(1)},${(height - pad - (v / top) * (height - 2 * pad)).toFixed(1)}`).join(' ')
}

/** Live receive and transmit rate of one interface. The samples are read from the router every two seconds; nothing is embedded in the view. */
export function TrafficChart({ title, router, interfaceName, height }: { title?: string; router: string; interfaceName: string; height: number }) {
  const routers = useRouters()
  const found = routers.data?.find((r) => r.id === router || r.title.toLowerCase() === router.toLowerCase())
  const traffic = useTraffic(found?.id, interfaceName)
  const rx = useHistory(`${found?.id}:${interfaceName}:rx`)
  const tx = useHistory(`${found?.id}:${interfaceName}:tx`)

  if (routers.isSuccess && !found) return <p className="error-text">The view names a router that is not saved: {router}.</p>
  if (traffic.isError) return <p className="error-text">{traffic.error instanceof Error ? traffic.error.message : 'The traffic could not be read.'}</p>

  const top = Math.max(1000, ...rx, ...tx) * 1.1
  const last = (series: number[]) => (series.length ? formatBitRate(series[series.length - 1] ?? 0) : '...')
  return (
    <figure className="gu-chart">
      <figcaption>
        <strong>{title ?? `${interfaceName} on ${found?.title ?? router}`}</strong>
        <span className="legend">
          <span className="rx">rx {last(rx)}</span>
          <span className="tx">tx {last(tx)}</span>
        </span>
      </figcaption>
      <svg viewBox={`0 0 ${WIDTH} ${height}`} width="100%" height={height} role="img" aria-label={`Traffic of ${interfaceName}: receive ${last(rx)}, transmit ${last(tx)}`}>
        {[0, 0.5, 1].map((fraction) => {
          const y = height - 6 - fraction * (height - 12)
          return (
            <g key={fraction}>
              <line x1="0" x2={WIDTH} y1={y} y2={y} className="grid" />
              <text x="4" y={y - 3} className="axis">
                {formatBitRate(top * fraction)}
              </text>
            </g>
          )
        })}
        {rx.length > 1 ? <polyline points={scale(rx, top, height)} className="line rx" fill="none" /> : null}
        {tx.length > 1 ? <polyline points={scale(tx, top, height)} className="line tx" fill="none" /> : null}
      </svg>
    </figure>
  )
}
