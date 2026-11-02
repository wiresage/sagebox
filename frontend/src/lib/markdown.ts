/**
 * A small Markdown reader for assistant answers. It produces blocks and inline tokens, never HTML: the components that render
 * them build React elements only, so nothing a model writes can become markup, a script or an image.
 */

export type Block =
  | { kind: 'paragraph'; text: string }
  | { kind: 'heading'; level: number; text: string }
  | { kind: 'list'; ordered: boolean; items: string[] }
  | { kind: 'code'; language: string; text: string }
  | { kind: 'quote'; text: string }

export type Inline =
  | { kind: 'text'; text: string }
  | { kind: 'code'; text: string }
  | { kind: 'strong'; text: string }
  | { kind: 'em'; text: string }
  | { kind: 'link'; text: string; href: string }

const FENCE = /^```([\w+-]*)\s*$/
const CLOSING_FENCE = /^```\s*$/
const HEADING = /^(#{1,4})\s+(.*)$/
const BULLET = /^\s*[-*]\s+(.*)$/
const NUMBERED = /^\s*\d+[.)]\s+(.*)$/
const QUOTE = /^>\s?(.*)$/

function startsBlock(line: string): boolean {
  return FENCE.test(line) || HEADING.test(line) || BULLET.test(line) || NUMBERED.test(line) || QUOTE.test(line)
}

export function parseBlocks(source: string): Block[] {
  const blocks: Block[] = []
  const lines = source.replace(/\r\n/g, '\n').split('\n')
  let i = 0
  while (i < lines.length) {
    const line = lines[i] ?? ''
    const fence = FENCE.exec(line)
    if (fence) {
      const body: string[] = []
      i += 1
      while (i < lines.length && !CLOSING_FENCE.test(lines[i] ?? '')) {
        body.push(lines[i] ?? '')
        i += 1
      }
      i += 1 // the closing fence; while an answer is still streaming the block simply runs to the end
      blocks.push({ kind: 'code', language: fence[1] ?? '', text: body.join('\n') })
      continue
    }
    if (line.trim() === '') {
      i += 1
      continue
    }
    const heading = HEADING.exec(line)
    if (heading) {
      blocks.push({ kind: 'heading', level: (heading[1] ?? '#').length, text: heading[2] ?? '' })
      i += 1
      continue
    }
    const ordered = NUMBERED.test(line)
    if (ordered || BULLET.test(line)) {
      const pattern = ordered ? NUMBERED : BULLET
      const items: string[] = []
      for (let match = pattern.exec(lines[i] ?? ''); match; match = pattern.exec(lines[i] ?? '')) {
        items.push(match[1] ?? '')
        i += 1
      }
      blocks.push({ kind: 'list', ordered, items })
      continue
    }
    if (QUOTE.test(line)) {
      const quoted: string[] = []
      for (let match = QUOTE.exec(lines[i] ?? ''); match; match = QUOTE.exec(lines[i] ?? '')) {
        quoted.push(match[1] ?? '')
        i += 1
      }
      blocks.push({ kind: 'quote', text: quoted.join('\n') })
      continue
    }
    const paragraph = [line]
    i += 1
    while (i < lines.length && (lines[i] ?? '').trim() !== '' && !startsBlock(lines[i] ?? '')) {
      paragraph.push(lines[i] ?? '')
      i += 1
    }
    blocks.push({ kind: 'paragraph', text: paragraph.join('\n') })
  }
  return blocks
}

const INLINE = /(`[^`\n]+`)|(\*\*[^*\n]+\*\*)|(\*[^*\s][^*\n]*\*)|(\[[^\]\n]+\]\(https?:\/\/[^\s)]+\))/g
const LINK = /^\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)$/

/** Inline spans. Only `http` and `https` links become links; images and every other scheme stay plain text. */
export function parseInline(text: string): Inline[] {
  const out: Inline[] = []
  let last = 0
  for (const match of text.matchAll(INLINE)) {
    const token = match[0]
    const index = match.index ?? 0
    if (index > last) out.push({ kind: 'text', text: text.slice(last, index) })
    const link = LINK.exec(token)
    if (match[1]) out.push({ kind: 'code', text: token.slice(1, -1) })
    else if (match[2]) out.push({ kind: 'strong', text: token.slice(2, -2) })
    else if (match[3]) out.push({ kind: 'em', text: token.slice(1, -1) })
    else if (link) out.push({ kind: 'link', text: link[1] ?? '', href: link[2] ?? '' })
    else out.push({ kind: 'text', text: token })
    last = index + token.length
  }
  if (last < text.length) out.push({ kind: 'text', text: text.slice(last) })
  return out
}
