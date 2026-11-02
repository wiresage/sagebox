const UNITS = ['B', 'KiB', 'MiB', 'GiB', 'TiB']

export function formatBytes(value: unknown): string {
  const n = typeof value === 'number' ? value : Number(value)
  if (!Number.isFinite(n) || n < 0) return ''
  let size = n
  let unit = 0
  while (size >= 1024 && unit < UNITS.length - 1) {
    size /= 1024
    unit += 1
  }
  return `${unit === 0 ? size : size.toFixed(size < 10 ? 2 : 1)} ${UNITS[unit]}`
}

export function formatBitRate(bitsPerSecond: number): string {
  if (!Number.isFinite(bitsPerSecond) || bitsPerSecond < 0) return ''
  const units = ['bit/s', 'kbit/s', 'Mbit/s', 'Gbit/s']
  let rate = bitsPerSecond
  let unit = 0
  while (rate >= 1000 && unit < units.length - 1) {
    rate /= 1000
    unit += 1
  }
  return `${unit === 0 ? Math.round(rate) : rate.toFixed(rate < 10 ? 2 : 1)} ${units[unit]}`
}

export function percent(part: number, total: number): number {
  if (!total || total <= 0) return 0
  return Math.min(100, Math.max(0, Math.round((100 * part) / total)))
}

/** The text a table cell shows for a value, also what the filter box searches. */
export function cellText(value: unknown, kind: string): string {
  if (value === null || value === undefined) return ''
  if (Array.isArray(value)) return value.join(', ')
  if (kind === 'bytes') return formatBytes(value)
  if (kind === 'flag') return value === true || value === 'true' || value === 'yes' ? 'yes' : ''
  if (kind === 'status') return value === true || value === 'true' ? 'up' : 'down'
  return String(value)
}
