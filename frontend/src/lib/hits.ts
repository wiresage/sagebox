import type { Hit } from '../api/types'
import { href } from './route'

/** Where a search hit leads. Anything that needs a router falls back to the router list when none is selected. */
export function hitHash(hit: Hit, routerId: string | null): string {
  const { target } = hit
  if (target.type === 'route') {
    switch (target.name) {
      case 'routers':
        return href.routers()
      case 'changes':
        return href.changes()
      case 'settings':
        return href.settings()
      case 'menu':
        return routerId ? href.menu(routerId, '/ip/address') : href.routers()
      case 'terminal':
        return routerId ? href.terminal(routerId) : href.routers()
      default:
        return routerId ? href.dashboard(routerId) : href.routers()
    }
  }
  if (!routerId) return href.routers()
  if (target.type === 'table' && target.name) return href.table(routerId, target.name)
  if (target.type === 'menu' && target.path) return href.menu(routerId, target.path)
  return href.dashboard(routerId)
}
