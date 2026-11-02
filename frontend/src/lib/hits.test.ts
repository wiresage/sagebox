import type { Hit } from '../api/types'
import { hitHash } from './hits'

const hit = (target: Hit['target']): Hit => ({ kind: 'view', title: 't', subtitle: '', target })

describe('hitHash', () => {
  it('opens a table view of the current router', () => {
    expect(hitHash(hit({ type: 'table', name: 'logs' }), 'r1')).toBe('#/r/r1/table/logs')
  })

  it('opens a RouterOS menu in the menu browser', () => {
    expect(hitHash(hit({ type: 'menu', path: '/ip/dhcp-server' }), 'r1')).toBe('#/r/r1/menu?path=%2Fip%2Fdhcp-server')
  })

  it('goes to global pages without a router', () => {
    expect(hitHash(hit({ type: 'route', name: 'settings' }), null)).toBe('#/settings')
    expect(hitHash(hit({ type: 'route', name: 'changes' }), null)).toBe('#/changes')
    expect(hitHash(hit({ type: 'route', name: 'routers' }), 'r1')).toBe('#/routers')
  })

  it('falls back to the router list when a router is needed but none is selected', () => {
    expect(hitHash(hit({ type: 'table', name: 'logs' }), null)).toBe('#/routers')
    expect(hitHash(hit({ type: 'route', name: 'terminal' }), null)).toBe('#/routers')
    expect(hitHash(hit({ type: 'route', name: 'terminal' }), 'r1')).toBe('#/r/r1/terminal')
    expect(hitHash(hit({ type: 'route', name: 'dashboard' }), 'r1')).toBe('#/r/r1/dashboard')
  })
})
