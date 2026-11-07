/** The width of the assistant's side panel: how small and how large it may be, and how it is kept between runs. */

export const CHAT_MIN_WIDTH = 320
export const CHAT_DEFAULT_WIDTH = 420
const SIDEBAR_WIDTH = 232
const PAGE_MIN_WIDTH = 360
const STORED = 'sagebox.chat.width'

/** What the panel may grow to, towards the left: the left menu and a readable page stay. */
export function chatMaxWidth(windowWidth: number): number {
  return Math.max(CHAT_MIN_WIDTH, windowWidth - SIDEBAR_WIDTH - PAGE_MIN_WIDTH)
}

export function clampChatWidth(width: number, windowWidth: number): number {
  if (!Number.isFinite(width)) return CHAT_DEFAULT_WIDTH
  return Math.round(Math.min(chatMaxWidth(windowWidth), Math.max(CHAT_MIN_WIDTH, width)))
}

export function readChatWidth(): number {
  try {
    const raw = window.localStorage.getItem(STORED)
    return raw === null ? CHAT_DEFAULT_WIDTH : clampChatWidth(Number(raw), window.innerWidth)
  } catch {
    return CHAT_DEFAULT_WIDTH
  }
}

export function writeChatWidth(width: number) {
  try {
    window.localStorage.setItem(STORED, String(width))
  } catch {
    // remembering the width is a convenience only
  }
}
