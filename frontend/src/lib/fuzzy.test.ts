import { describe, expect, it } from 'vitest'

import { fuzzy, wordMarks } from './fuzzy'

describe('fuzzy matching', () => {
  it('finds letters in order and ranks a whole word above scattered letters', () => {
    expect(fuzzy('fw', 'Firewall filter')).not.toBeNull()
    expect(fuzzy('xyz', 'Firewall filter')).toBeNull()
    expect(fuzzy('fire', 'Firewall filter')!.score).toBeGreaterThan(fuzzy('fr', 'Firewall filter')!.score)
  })

  it('marks the typed words in a server result', () => {
    expect(wordMarks('ip pool', '/ip/pool')).toEqual([1, 2, 4, 5, 6, 7])
  })
})
