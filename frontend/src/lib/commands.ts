/** The slash commands of the chat box. Typing "/" lists them; add a line here to add a command. */

import type { ChatItem } from './chat'

export type SlashCommand = {
  name: string
  description: string
  /** A command with a prompt puts it in the message box, ready to send or to change. One without is handled by the chat box itself. */
  prompt?: string
}

export const COMMANDS: SlashCommand[] = [
  { name: 'usage', description: 'How big this chat is, and the model and effort in use' },
  { name: 'help', description: 'List the commands' },
  { name: 'new', description: 'Start a new chat' },
  { name: 'status', description: 'Version, uptime, CPU and memory of the router', prompt: 'Give me the state of this router: version, uptime, CPU load and memory.' },
  { name: 'interfaces', description: 'Interfaces, their state and errors', prompt: 'List the interfaces with their state, and point out any that are down or have errors.' },
  { name: 'addresses', description: 'IP addresses and what they are on', prompt: 'List the IP addresses and the interface each one is on.' },
  { name: 'routes', description: 'The routing table and the default route', prompt: 'Show the routing table and tell me which route is the default one.' },
  { name: 'firewall', description: 'Review the firewall for gaps', prompt: 'Review the firewall filter rules, especially the input chain, and point out gaps.' },
  { name: 'dhcp', description: 'DHCP leases and pools', prompt: 'Show the DHCP leases, and whether any pool is nearly full.' },
  { name: 'logs', description: 'Recent log entries, warnings first', prompt: 'Summarize the recent log entries and point out warnings and errors.' },
  { name: 'traffic', description: 'A live traffic chart', prompt: 'Show a live chart of the traffic per interface.' },
  { name: 'vlan', description: 'A form to add a VLAN', prompt: 'Show a form to add a VLAN.' },
  { name: 'diagnose', description: 'Look for problems on the router', prompt: 'Look for problems on this router: errors on interfaces, warnings in the log, and resource use. Tell me what you find.' },
]

/** The commands that fit what has been typed, when the whole message is just "/" and some letters. */
export function matchCommands(draft: string): SlashCommand[] {
  if (!/^\/[a-z]*$/i.test(draft)) return []
  const typed = draft.slice(1).toLowerCase()
  return COMMANDS.filter((command) => command.name.startsWith(typed))
}

export function helpText(): string {
  return COMMANDS.map((command) => `/${command.name}: ${command.description}`).join('\n')
}

/** What /usage says. The size is an estimate from the characters of the messages; the provider's own token count is not shown yet. */
export function usageText(items: ChatItem[], model: string, effort: string): string {
  let questions = 0
  let answers = 0
  let tools = 0
  let characters = 0
  for (const item of items) {
    if (item.kind === 'user') {
      questions += 1
      characters += item.text.length
    } else if (item.kind === 'assistant') {
      answers += 1
      characters += item.text.length
    } else if (item.kind === 'tool') {
      tools += 1
      characters += (item.result ?? '').length
    }
  }
  const tokens = Math.ceil(characters / 4)
  return [
    `This chat: ${questions} ${questions === 1 ? 'question' : 'questions'}, ${answers} ${answers === 1 ? 'answer' : 'answers'}, ${tools} tool ${tools === 1 ? 'call' : 'calls'}.`,
    `Size: about ${tokens.toLocaleString()} tokens of text (estimated from ${characters.toLocaleString()} characters; the provider's own count is not shown yet).`,
    `Model: ${model || 'the provider default'}. Effort: ${effort || 'default'}.`,
  ].join('\n')
}
