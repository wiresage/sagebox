import { describe, expect, it } from 'vitest'

import { CHAT_DEFAULT_WIDTH, CHAT_MIN_WIDTH, chatMaxWidth, clampChatWidth, readChatWidth, writeChatWidth } from './chatWidth'

describe('the width of the assistant panel', () => {
  it('never gets narrower than the minimum, and grows left only as far as the page stays readable', () => {
    expect(clampChatWidth(100, 1600)).toBe(CHAT_MIN_WIDTH)
    expect(clampChatWidth(700, 1600)).toBe(700)
    expect(chatMaxWidth(1600)).toBe(1600 - 232 - 360)
    expect(clampChatWidth(5000, 1600)).toBe(chatMaxWidth(1600))
    expect(clampChatWidth(5000, 800)).toBe(CHAT_MIN_WIDTH) // a small window leaves room for nothing more
  })

  it('falls back to the default for nonsense', () => {
    expect(clampChatWidth(Number.NaN, 1600)).toBe(CHAT_DEFAULT_WIDTH)
  })

  it('is remembered, and a remembered width is clamped to the window it is read in', () => {
    writeChatWidth(640)
    expect(readChatWidth()).toBe(Math.min(640, chatMaxWidth(window.innerWidth)))
    window.localStorage.setItem('sagebox.chat.width', 'wide')
    expect(readChatWidth()).toBe(CHAT_DEFAULT_WIDTH)
    window.localStorage.removeItem('sagebox.chat.width')
    expect(readChatWidth()).toBe(CHAT_DEFAULT_WIDTH)
  })
})
