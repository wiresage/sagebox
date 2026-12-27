import { describe, expect, it } from 'vitest'

import { effortsFor, modelChoices } from './models'

const haiku = { id: 'haiku', name: 'Haiku', description: '', efforts: ['low'], recommended: false, more: false }

describe('the model picker', () => {
  it('offers only the efforts the model has, after Default', () => {
    expect(effortsFor(haiku).map(([id]) => id)).toEqual(['', 'low'])
  })

  it('keeps a saved model that the list does not have', () => {
    expect(modelChoices([], [haiku], 'old-model').map((m) => m.id)).toEqual(['old-model', 'haiku'])
  })
})
