import type { ModelDetail } from '../api/types'

export const EFFORTS: [string, string][] = [
  ['', 'Default'],
  ['low', 'Low'],
  ['medium', 'Medium'],
  ['high', 'High'],
  ['xhigh', 'Extra'],
  ['max', 'Max'],
]

export function effortLabel(value: string): string {
  return EFFORTS.find(([id]) => id === value)?.[1] ?? value
}

/** The efforts a model offers, "Default" first. A provider that does not say gets all of them. */
export function effortsFor(model: ModelDetail | undefined): [string, string][] {
  if (!model) return EFFORTS
  return EFFORTS.filter(([id]) => id === '' || model.efforts.includes(id))
}

/** The models as the picker shows them: what the provider describes, or the bare names. A saved model the list lacks stays visible. */
export function modelChoices(names: string[], details: ModelDetail[] | null | undefined, current: string): ModelDetail[] {
  const bare = (id: string): ModelDetail => ({ id, name: id, description: '', efforts: EFFORTS.slice(1).map(([e]) => e), recommended: false, more: false })
  const listed = details ?? names.map(bare)
  return current && !listed.some((m) => m.id === current) ? [bare(current), ...listed] : listed
}
