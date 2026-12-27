/** Subsequence matching like a command palette: the letters typed must appear in order. Higher is better; null is no match. */
export function fuzzy(query: string, text: string): { score: number; marks: number[] } | null {
  const wanted = query.toLowerCase().replace(/\s+/g, '')
  const lower = text.toLowerCase()
  if (!wanted) return { score: 0, marks: [] }
  const whole = lower.indexOf(wanted)
  if (whole >= 0) {
    const boundary = whole === 0 || /[^a-z0-9]/.test(lower[whole - 1] ?? '')
    return { score: 100 + (boundary ? 20 : 0) - whole - text.length / 100, marks: Array.from(wanted, (_, i) => whole + i) }
  }
  const marks: number[] = []
  let from = 0
  let score = 0
  for (const letter of wanted) {
    const at = lower.indexOf(letter, from)
    if (at < 0) return null
    const boundary = at === 0 || /[^a-z0-9]/.test(lower[at - 1] ?? '')
    score += boundary ? 8 : at === from ? 4 : 1
    marks.push(at)
    from = at + 1
  }
  return { score: score - text.length / 100, marks }
}

/** Where the typed words occur, for results the server matched by words. */
export function wordMarks(query: string, text: string): number[] {
  const lower = text.toLowerCase()
  const marks: number[] = []
  for (const word of query.toLowerCase().match(/[a-z0-9]+/g) ?? []) {
    const at = lower.indexOf(word)
    if (at >= 0) marks.push(...Array.from(word, (_, i) => at + i))
  }
  return marks
}
