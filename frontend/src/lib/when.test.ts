import { describe, expect, it } from 'vitest'

import { formatWhen, fullWhen } from './when'

describe('formatWhen', () => {
  const now = new Date(2026, 10, 7, 15, 0, 0)

  it('shows only the time for today and the date as well for another day', () => {
    const today = new Date(2026, 10, 7, 9, 5, 0).toISOString()
    const earlier = new Date(2026, 10, 5, 9, 5, 0).toISOString()
    expect(formatWhen(today, now)).toMatch(/9:05|09:05/)
    expect(formatWhen(today, now)).not.toMatch(/Nov/)
    expect(formatWhen(earlier, now)).toMatch(/5/)
    expect(formatWhen(earlier, now)).toMatch(/Nov/)
  })

  it('adds the year when it is not this year', () => {
    expect(formatWhen(new Date(2025, 0, 2, 9, 5, 0).toISOString(), now)).toMatch(/2025/)
  })

  it('answers with nothing for a time it cannot read', () => {
    expect(formatWhen('not a time', now)).toBe('')
    expect(fullWhen('not a time')).toBe('')
    expect(fullWhen(new Date(2026, 10, 7, 9, 5, 0).toISOString())).toMatch(/2026/)
  })
})
