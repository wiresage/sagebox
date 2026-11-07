/**
 * What the renderer checks again before it draws a view the server already validated. The A2UI processor rejects a property the
 * catalog does not declare, but it accepts an unknown component and a child that does not exist, and it does not mind a function call
 * it has no function for. A view that gets here with any of those is refused whole, not drawn in part.
 */

import { apis, CATALOG_ID } from './apis'

type Obj = Record<string, unknown>

const isObject = (value: unknown): value is Obj => typeof value === 'object' && value !== null && !Array.isArray(value)

function callsAFunction(value: unknown): boolean {
  if (Array.isArray(value)) return value.some(callsAFunction)
  if (!isObject(value)) return false
  return 'call' in value || 'functionCall' in value || Object.values(value).some(callsAFunction)
}

function childIds(name: string, props: Obj): string[] {
  if ((name === 'Column' || name === 'Row') && Array.isArray(props.children)) return props.children.filter((c): c is string => typeof c === 'string')
  if ((name === 'Card' || name === 'Button' || name === 'Modal') && typeof props.child === 'string') return [props.child]
  return []
}

export function checkView(messages: unknown[]): string[] {
  const problems: string[] = []
  const components: Obj[] = []
  for (const message of messages) {
    if (!isObject(message) || message.version !== 'v0.9') {
      problems.push('A message is not an A2UI v0.9 message.')
      continue
    }
    if (isObject(message.createSurface) && message.createSurface.catalogId !== CATALOG_ID) problems.push('The view uses a catalog this app does not have.')
    if (isObject(message.updateComponents) && Array.isArray(message.updateComponents.components)) {
      components.push(...message.updateComponents.components.filter(isObject))
    }
  }
  const ids = new Set(components.map((c) => String(c.id)))
  if (!ids.has('root')) problems.push("No component has the id 'root'.")
  const known = apis as Record<string, { schema: { safeParse: (value: unknown) => { success: boolean; error?: { issues: { path: (string | number)[]; message: string }[] } } } }>
  for (const component of components) {
    const name = String(component.component)
    const { id, component: _kind, ...props } = component
    void _kind
    const api = known[name]
    if (!api) {
      problems.push(`Unknown component '${name}'.`)
      continue
    }
    const parsed = api.schema.safeParse(props)
    if (!parsed.success) {
      const issue = parsed.error?.issues[0]
      problems.push(`${name} '${String(id)}': ${issue?.path.join('.') || 'properties'}: ${issue?.message ?? 'not valid'}`)
    }
    if (callsAFunction(props)) problems.push(`${name} '${String(id)}' calls a function; the catalog has none.`)
    for (const child of childIds(name, props)) {
      if (!ids.has(child)) problems.push(`'${String(id)}' names the child '${child}', which does not exist.`)
    }
  }
  return problems
}
