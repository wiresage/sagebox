import { render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { Markdown } from './Markdown'

const TABLE = [
  'The interfaces:',
  '',
  '| Name | MTU | State |',
  '|:-----|----:|:-----:|',
  '| `ether1` | 1500 | **up** |',
  '| ether2 | 1500 | [docs](https://help.mikrotik.com/x) |',
  '| a \\| b | ~~9000~~ | *down* |',
].join('\n')

afterEach(() => vi.restoreAllMocks())

describe('tables', () => {
  it('draws a GitHub table with alignment and inline formatting in the cells, in a box that scrolls sideways', () => {
    const { container } = render(<Markdown text={TABLE} />)
    expect(container.querySelector('.md-table > table')).not.toBeNull()
    expect(screen.getAllByRole('columnheader').map((c) => c.textContent)).toEqual(['Name', 'MTU', 'State'])
    expect(screen.getAllByRole('columnheader').map((c) => (c as HTMLElement).style.textAlign)).toEqual(['left', 'right', 'center'])
    expect(container.querySelectorAll('tbody tr')).toHaveLength(3)
    expect(container.querySelector('td code')?.textContent).toBe('ether1')
    expect(container.querySelector('td strong')?.textContent).toBe('up')
    expect(container.querySelector('td del')?.textContent).toBe('9000')
    expect(container.querySelector('td em')?.textContent).toBe('down')
    expect(container.querySelector('td a')?.getAttribute('href')).toBe('https://help.mikrotik.com/x')
    expect(container.querySelectorAll('tbody tr')[2]?.querySelector('td')?.textContent).toBe('a | b')
  })

  it('draws a table while it is still streaming in', () => {
    const { container, rerender } = render(<Markdown text={'| Name | MTU |'} />)
    expect(container.querySelector('table')).toBeNull()
    rerender(<Markdown text={'| Name | MTU |\n|---|---|\n| ether1 |'} />)
    expect(container.querySelectorAll('tbody tr td')).toHaveLength(2)
    rerender(<Markdown text={'| Name | MTU |\n|---|---|\n| ether1 | 1500 |'} />)
    expect(container.querySelector('tbody')?.textContent).toContain('1500')
  })

  it('keeps markup in a cell as text', () => {
    const { container } = render(<Markdown text={'| a |\n|---|\n| <img src=x onerror=alert(1)> |'} />)
    expect(container.querySelector('img')).toBeNull()
    expect(container.querySelector('td')?.textContent).toContain('<img')
  })
})

describe('hostile input', () => {
  it('shows markup in an answer as text, never as elements', () => {
    const { container } = render(<Markdown text={'<script>alert(1)</script> <img src=x onerror=alert(1)>\n\n**bold**\n\n<iframe src="https://example.org"></iframe>\n\n<style>body{display:none}</style>'} />)
    for (const tag of ['script', 'img', 'iframe', 'style']) expect(container.querySelector(tag)).toBeNull()
    expect(container.textContent).toContain('<script>alert(1)</script>')
    expect(container.querySelector('strong')?.textContent).toBe('bold')
  })

  it.each([
    '[x](javascript:alert(1))',
    '[x](JaVaScRiPt:alert(1))',
    '[x](&#106;avascript:alert(1))',
    '[x](data:text/html,<script>alert(1)</script>)',
    '[x](vbscript:msgbox)',
    '[x](file:///etc/passwd)',
    '[x](//example.org/path)',
    '[x](/api/auth/logout)',
    '[x][ref]\n\n[ref]: javascript:alert(1)',
    '<javascript:alert(1)>',
    '<a href="javascript:alert(1)">x</a>',
  ])('makes no link of %s', (text) => {
    const { container } = render(<Markdown text={text} />)
    expect(container.querySelector('a')).toBeNull()
  })

  it('never fetches an image, only shows its description', () => {
    const { container } = render(<Markdown text={'![the network map](https://example.org/a.png) ![y](data:image/png;base64,AAAA)'} />)
    expect(container.querySelector('img')).toBeNull()
    expect(container.textContent).toContain('the network map')
  })

  it('shows text nested too deeply to parse as it is', () => {
    vi.spyOn(console, 'error').mockImplementation(() => undefined)
    const text = `${'> '.repeat(20_000)}deep`
    const { container } = render(<Markdown text={text} />)
    expect(container.textContent).toContain('deep')
  })
})

describe('the rest of an answer', () => {
  it('links web addresses and opens them apart from the app in a browser', () => {
    const { container } = render(<Markdown text={'[good](https://help.mikrotik.com/docs) and www.mikrotik.com'} />)
    const links = container.querySelectorAll('a')
    expect([...links].map((a) => a.getAttribute('href'))).toEqual(['https://help.mikrotik.com/docs', 'http://www.mikrotik.com'])
    expect(links[0]?.getAttribute('rel')).toBe('noopener noreferrer')
    expect(links[0]?.getAttribute('target')).toBe('_blank')
  })

  it('keeps links ordinary in the desktop window, which hands them to the system browser', () => {
    vi.spyOn(navigator, 'userAgent', 'get').mockReturnValue('Mozilla/5.0 QtWebEngine/6.12')
    const { container } = render(<Markdown text={'[good](https://help.mikrotik.com/docs)'} />)
    expect(container.querySelector('a')?.hasAttribute('target')).toBe(false)
  })

  it('renders code blocks with their language and a copy button, also unfinished ones', () => {
    render(<Markdown text={'```routeros\n/ip address print\n```\n\n```\nstill typing'} />)
    expect(screen.getByText('routeros')).toBeInTheDocument()
    expect(screen.getByText('/ip address print')).toBeInTheDocument()
    expect(screen.getByText('still typing')).toBeInTheDocument()
    expect(screen.getAllByRole('button', { name: 'Copy' })).toHaveLength(2)
  })

  it('renders headings, nested lists, task lists and quotes', () => {
    const { container } = render(<Markdown text={'## Title\n\n- one\n  - inside\n- [x] done\n\n1. a\n2. b\n\n> said'} />)
    expect(container.querySelector('.md-heading')?.textContent).toBe('Title')
    expect(container.querySelector('ul ul li')?.textContent).toBe('inside')
    expect(container.querySelector('input[type="checkbox"]')?.hasAttribute('disabled')).toBe(true)
    expect(container.querySelectorAll('ol > li')).toHaveLength(2)
    expect(container.querySelector('blockquote')?.textContent).toContain('said')
  })
})
