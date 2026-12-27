import { href, parseHash, routerIdOf } from './route'

describe('parseHash', () => {
  it('defaults to the router list', () => {
    expect(parseHash('')).toEqual({ kind: 'routers' })
    expect(parseHash('#/routers')).toEqual({ kind: 'routers' })
    expect(parseHash('#/nonsense')).toEqual({ kind: 'routers' })
  })

  it('parses router views', () => {
    expect(parseHash('#/r/abc/dashboard')).toEqual({ kind: 'dashboard', routerId: 'abc' })
    expect(parseHash('#/r/abc')).toEqual({ kind: 'dashboard', routerId: 'abc' })
    expect(parseHash('#/r/abc/table/ip-addresses')).toEqual({ kind: 'table', routerId: 'abc', name: 'ip-addresses' })
    expect(parseHash('#/r/abc/terminal')).toEqual({ kind: 'terminal', routerId: 'abc' })
    expect(parseHash('#/r/abc/unknown')).toEqual({ kind: 'dashboard', routerId: 'abc' })
  })

  it('parses the menu browser path from the query', () => {
    expect(parseHash('#/r/abc/menu?path=%2Fip%2Fpool')).toEqual({ kind: 'menu', routerId: 'abc', path: '/ip/pool' })
    expect(parseHash('#/r/abc/menu')).toEqual({ kind: 'menu', routerId: 'abc', path: '/ip/address' })
  })

  it('parses the global pages', () => {
    expect(parseHash('#/settings')).toEqual({ kind: 'settings', section: 'assistant' })
    expect(parseHash('#/settings/components')).toEqual({ kind: 'settings', section: 'components' })
    expect(parseHash('#/assistant')).toEqual({ kind: 'assistant' })
    expect(routerIdOf(parseHash('#/assistant'))).toBeNull()
    expect(parseHash('#/changes')).toEqual({ kind: 'changes' })
  })
})

describe('href', () => {
  it('round trips through parseHash', () => {
    expect(parseHash(href.dashboard('a b'))).toEqual({ kind: 'dashboard', routerId: 'a b' })
    expect(parseHash(href.table('r1', 'logs'))).toEqual({ kind: 'table', routerId: 'r1', name: 'logs' })
    expect(parseHash(href.menu('r1', '/ip/dns'))).toEqual({ kind: 'menu', routerId: 'r1', path: '/ip/dns' })
  })

  it('tells which router a route belongs to', () => {
    expect(routerIdOf(parseHash('#/r/x/dashboard'))).toBe('x')
    expect(routerIdOf(parseHash('#/settings'))).toBeNull()
  })
})
