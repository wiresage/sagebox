import { cellText, formatBitRate, formatBytes, percent } from './format'

describe('formatBytes', () => {
  it('uses binary units', () => {
    expect(formatBytes(0)).toBe('0 B')
    expect(formatBytes(1023)).toBe('1023 B')
    expect(formatBytes(1024)).toBe('1.00 KiB')
    expect(formatBytes(1536)).toBe('1.50 KiB')
    expect(formatBytes(10 * 1024 * 1024)).toBe('10.0 MiB')
    expect(formatBytes(3 * 1024 ** 3)).toBe('3.00 GiB')
  })

  it('accepts numeric strings and rejects junk', () => {
    expect(formatBytes('2048')).toBe('2.00 KiB')
    expect(formatBytes('x')).toBe('')
    expect(formatBytes(-1)).toBe('')
  })
})

describe('formatBitRate', () => {
  it('uses decimal units', () => {
    expect(formatBitRate(500)).toBe('500 bit/s')
    expect(formatBitRate(6808)).toBe('6.81 kbit/s')
    expect(formatBitRate(2_500_000)).toBe('2.50 Mbit/s')
    expect(formatBitRate(Number.NaN)).toBe('')
  })
})

describe('percent', () => {
  it('is clamped and safe for a zero total', () => {
    expect(percent(25, 100)).toBe(25)
    expect(percent(5, 0)).toBe(0)
    expect(percent(200, 100)).toBe(100)
  })
})

describe('cellText', () => {
  it('formats by kind and is what the filter searches', () => {
    expect(cellText(true, 'status')).toBe('up')
    expect(cellText(false, 'status')).toBe('down')
    expect(cellText(true, 'flag')).toBe('yes')
    expect(cellText(false, 'flag')).toBe('')
    expect(cellText(2048, 'bytes')).toBe('2.00 KiB')
    expect(cellText(['system', 'info'], 'list')).toBe('system, info')
    expect(cellText(null, 'text')).toBe('')
    expect(cellText(1500, 'number')).toBe('1500')
  })
})
