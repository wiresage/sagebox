import { useQueryClient } from '@tanstack/react-query'

import { api, describeError } from '../api/client'
import { useNeighbors, useSession } from '../api/hooks'
import type { Neighbor } from '../api/types'
import { Dialog } from './Dialog'
import { Icon } from './Icon'

function uptime(seconds: number | null): string {
  if (seconds === null) return ''
  const d = Math.floor(seconds / 86400)
  const h = Math.floor((seconds % 86400) / 3600)
  const m = Math.floor((seconds % 3600) / 60)
  return d > 0 ? `${d}d ${h}h` : h > 0 ? `${h}h ${m}m` : `${m}m`
}

/** Routers announcing themselves on the local network (MNDP, UDP 5678). Pick one to prefill the add form. */
export function DiscoverDialog({ onPick, onClose }: { onPick: (neighbor: Neighbor) => void; onClose: () => void }) {
  const client = useQueryClient()
  const neighbors = useNeighbors()
  const server = useSession().data?.mode === 'server'

  return (
    <Dialog title="Routers on your network" onClose={onClose} wide>
      <div className="actions">
        <button
          type="button"
          onClick={() => {
            void api.post('/api/neighbors/refresh').then(() => client.invalidateQueries({ queryKey: ['neighbors'] }))
          }}
        >
          <Icon name="refresh" /> Ask routers to announce themselves
        </button>
        <span className="muted">Uses MikroTik Neighbor Discovery (UDP 5678). Only routers on the same network answer.</span>
      </div>
      {server ? <p className="muted">In a container, discovery only works with host networking. The README says how.</p> : null}
      {neighbors.isError ? <p className="error-text">{describeError(neighbors.error)}</p> : null}
      {neighbors.data?.error ? <p className="error-text">{neighbors.data.error}</p> : null}
      {neighbors.data && neighbors.data.neighbors.length === 0 && !neighbors.data.error ? (
        <p className="muted">Nothing seen yet. Routers announce themselves about once a minute, or press the button above.</p>
      ) : null}
      {neighbors.data && neighbors.data.neighbors.length > 0 ? (
        <table className="data neighbors">
          <thead>
            <tr>
              <th>Identity</th>
              <th>Address</th>
              <th>MAC</th>
              <th>RouterOS</th>
              <th>Board</th>
              <th>Uptime</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {neighbors.data.neighbors.map((n) => (
              <tr key={n.mac}>
                <td>{n.identity}</td>
                <td className="mono">{n.address}</td>
                <td className="mono">{n.mac}</td>
                <td>{n.version}</td>
                <td>{n.board}</td>
                <td>{uptime(n.uptime_seconds)}</td>
                <td>
                  <button type="button" onClick={() => onPick(n)} disabled={!n.address}>
                    <Icon name="plus" size={14} /> Add
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}
    </Dialog>
  )
}
