/** Hash routes: #/ (the welcome screen), #/assistant/<chat>, #/routers, #/r/<id>/dashboard, #/r/<id>/table/<name>, #/r/<id>/menu?path=/ip/pool,
 * #/r/<id>/terminal, #/changes, #/settings */

export const SETTINGS_SECTIONS = ['assistant', 'instructions', 'appearance', 'safety', 'components', 'about'] as const

export type SettingsSection = (typeof SETTINGS_SECTIONS)[number]

export type Route =
  | { kind: 'home' }
  | { kind: 'routers' }
  | { kind: 'dashboard'; routerId: string }
  | { kind: 'table'; routerId: string; name: string }
  | { kind: 'menu'; routerId: string; path: string }
  | { kind: 'terminal'; routerId: string }
  | { kind: 'changes' }
  | { kind: 'assistant'; chatId?: string }
  | { kind: 'settings'; section: SettingsSection }

export function parseHash(hash: string): Route {
  const [pathPart = '', queryPart = ''] = hash.replace(/^#/, '').split('?')
  const parts = pathPart.split('/').filter(Boolean).map(decodeURIComponent)
  if (parts[0] === 'settings') return { kind: 'settings', section: SETTINGS_SECTIONS.find((s) => s === parts[1]) ?? 'assistant' }
  if (parts[0] === 'changes') return { kind: 'changes' }
  if (parts[0] === 'assistant') return parts[1] ? { kind: 'assistant', chatId: parts[1] } : { kind: 'assistant' }
  if (parts[0] === 'routers') return { kind: 'routers' }
  if (parts[0] === 'r' && parts[1]) {
    const routerId = parts[1]
    switch (parts[2]) {
      case 'table':
        if (parts[3]) return { kind: 'table', routerId, name: parts[3] }
        break
      case 'menu':
        return { kind: 'menu', routerId, path: new URLSearchParams(queryPart).get('path') ?? '/ip/address' }
      case 'terminal':
        return { kind: 'terminal', routerId }
      case 'dashboard':
      case undefined:
        return { kind: 'dashboard', routerId }
    }
    return { kind: 'dashboard', routerId }
  }
  return { kind: 'home' }
}

export const href = {
  home: () => '#/',
  routers: () => '#/routers',
  dashboard: (routerId: string) => `#/r/${encodeURIComponent(routerId)}/dashboard`,
  table: (routerId: string, name: string) => `#/r/${encodeURIComponent(routerId)}/table/${encodeURIComponent(name)}`,
  menu: (routerId: string, path: string) => `#/r/${encodeURIComponent(routerId)}/menu?path=${encodeURIComponent(path)}`,
  terminal: (routerId: string) => `#/r/${encodeURIComponent(routerId)}/terminal`,
  changes: () => '#/changes',
  assistant: (chatId?: string) => (chatId ? `#/assistant/${encodeURIComponent(chatId)}` : '#/assistant'),
  settings: (section?: SettingsSection) => (section ? `#/settings/${section}` : '#/settings'),
}

export function routerIdOf(route: Route): string | null {
  return 'routerId' in route ? route.routerId : null
}
