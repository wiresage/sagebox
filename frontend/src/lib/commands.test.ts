import { describe, expect, it } from 'vitest'

import type { ChatItem } from './chat'
import { COMMANDS, helpText, matchCommands, usageText } from './commands'

describe('slash commands', () => {
  it('lists every command for a bare slash and narrows as letters are typed', () => {
    expect(matchCommands('/')).toHaveLength(COMMANDS.length)
    expect(matchCommands('/fi').map((c) => c.name)).toEqual(['firewall'])
    expect(matchCommands('/INT').map((c) => c.name)).toEqual(['interfaces'])
    expect(matchCommands('/zzz')).toEqual([])
  })

  it('only matches when the whole message is the command being typed', () => {
    expect(matchCommands('hello /fi')).toEqual([])
    expect(matchCommands('/firewall now')).toEqual([])
    expect(matchCommands('')).toEqual([])
  })

  it('has unique names, and every command is either handled by the chat box or has a prompt', () => {
    expect(new Set(COMMANDS.map((c) => c.name)).size).toBe(COMMANDS.length)
    const local = new Set(['usage', 'help', 'new'])
    for (const command of COMMANDS) expect(local.has(command.name) || Boolean(command.prompt)).toBe(true)
    expect(helpText()).toContain('/usage')
  })

  it('says how big a chat is, and says it is an estimate', () => {
    const items: ChatItem[] = [
      { kind: 'user', id: '1', text: 'x'.repeat(40) },
      { kind: 'tool', id: '2', name: 'read_menu', args: '{}', result: 'y'.repeat(60), state: 'ok' },
      { kind: 'assistant', id: '3', text: 'z'.repeat(100) },
    ]
    const text = usageText(items, 'gpt-5', '')
    expect(text).toContain('1 question, 1 answer, 1 tool call')
    expect(text).toContain('about 50 tokens')
    expect(text).toContain('estimated')
    expect(text).toContain('Model: gpt-5. Effort: default.')
    expect(usageText([], '', 'high')).toContain('Model: the provider default. Effort: high.')
  })
})
