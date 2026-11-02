import { describe, expect, it } from 'vitest'

import { parseBlocks, parseInline } from './markdown'

describe('parseBlocks', () => {
  it('reads paragraphs, headings, lists, quotes and code fences', () => {
    const blocks = parseBlocks(
      ['# Title', '', 'First line', 'second line', '', '- one', '- two', '', '1. a', '2) b', '', '> quoted', '', '```routeros', '/ip address print', '```'].join(
        '\n',
      ),
    )
    expect(blocks).toEqual([
      { kind: 'heading', level: 1, text: 'Title' },
      { kind: 'paragraph', text: 'First line\nsecond line' },
      { kind: 'list', ordered: false, items: ['one', 'two'] },
      { kind: 'list', ordered: true, items: ['a', 'b'] },
      { kind: 'quote', text: 'quoted' },
      { kind: 'code', language: 'routeros', text: '/ip address print' },
    ])
  })

  it('keeps an unfinished code fence open while an answer streams', () => {
    expect(parseBlocks('Look:\n```\n/ip address\nadd addr')).toEqual([
      { kind: 'paragraph', text: 'Look:' },
      { kind: 'code', language: '', text: '/ip address\nadd addr' },
    ])
  })

  it('does not treat markup inside a code fence as anything', () => {
    const [block] = parseBlocks('```\n# not a heading\n- not a list\n```')
    expect(block).toEqual({ kind: 'code', language: '', text: '# not a heading\n- not a list' })
  })

  it('handles empty input and Windows line endings', () => {
    expect(parseBlocks('')).toEqual([])
    expect(parseBlocks('a\r\nb')).toEqual([{ kind: 'paragraph', text: 'a\nb' }])
  })
})

describe('parseInline', () => {
  it('finds code, bold, italic and http links', () => {
    expect(parseInline('Run `print`, **now** or *later* ([docs](https://help.mikrotik.com/x)).')).toEqual([
      { kind: 'text', text: 'Run ' },
      { kind: 'code', text: 'print' },
      { kind: 'text', text: ', ' },
      { kind: 'strong', text: 'now' },
      { kind: 'text', text: ' or ' },
      { kind: 'em', text: 'later' },
      { kind: 'text', text: ' (' },
      { kind: 'link', text: 'docs', href: 'https://help.mikrotik.com/x' },
      { kind: 'text', text: ').' },
    ])
  })

  it('leaves other link schemes, images and markup as plain text', () => {
    for (const text of ['[x](javascript:alert(1))', '![x](https://example.org/a.png)', '<script>alert(1)</script>', '[x](data:text/html,hi)']) {
      const parts = parseInline(text)
      expect(parts.some((p) => p.kind === 'link' && !p.href.startsWith('http'))).toBe(false)
      expect(parts.every((p) => p.kind === 'text' || p.kind === 'link')).toBe(true)
    }
    expect(parseInline('![x](https://example.org/a.png)').some((p) => p.kind === 'link' && p.text === 'x')).toBe(true)
  })
})
