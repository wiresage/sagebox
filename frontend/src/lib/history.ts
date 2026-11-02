import { useSyncExternalStore } from 'react'

/** Short series of recent samples (for sparklines), kept outside React so fetching can feed it without effects. */
type Listener = () => void

class History {
  private data = new Map<string, number[]>()
  private listeners = new Set<Listener>()

  push(key: string, value: number, max = 60): void {
    const next = [...(this.data.get(key) ?? []), value].slice(-max)
    this.data.set(key, next)
    for (const listener of this.listeners) listener()
  }

  get = (key: string): number[] => this.data.get(key) ?? EMPTY

  subscribe = (listener: Listener): (() => void) => {
    this.listeners.add(listener)
    return () => this.listeners.delete(listener)
  }

  clear(): void {
    this.data.clear()
    for (const listener of this.listeners) listener()
  }
}

const EMPTY: number[] = []

export const history = new History()

export function useHistory(key: string): number[] {
  return useSyncExternalStore(history.subscribe, () => history.get(key))
}
