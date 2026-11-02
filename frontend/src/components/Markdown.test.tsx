import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { Markdown } from './Markdown'

describe('Markdown', () => {
  it('shows markup in an answer as text, never as elements', () => {
    const { container } = render(<Markdown text={'<script>alert(1)</script> <img src=x onerror=alert(1)> **bold**'} />)
    expect(container.querySelector('script')).toBeNull()
    expect(container.querySelector('img')).toBeNull()
    expect(container.textContent).toContain('<script>alert(1)</script>')
    expect(container.querySelector('strong')?.textContent).toBe('bold')
  })

  it('links only http and https and keeps the page safe from the target', () => {
    const { container } = render(<Markdown text={'[good](https://help.mikrotik.com/docs) and [bad](javascript:alert(1))'} />)
    const links = container.querySelectorAll('a')
    expect(links).toHaveLength(1)
    expect(links[0]?.getAttribute('href')).toBe('https://help.mikrotik.com/docs')
    expect(links[0]?.getAttribute('rel')).toBe('noopener noreferrer')
  })

  it('renders code blocks with their language and a copy button', () => {
    render(<Markdown text={'```routeros\n/ip address print\n```'} />)
    expect(screen.getByText('routeros')).toBeInTheDocument()
    expect(screen.getByText('/ip address print')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Copy' })).toBeInTheDocument()
  })

  it('renders lists', () => {
    const { container } = render(<Markdown text={'- one\n- two\n\n1. a\n2. b'} />)
    expect(container.querySelectorAll('ul > li')).toHaveLength(2)
    expect(container.querySelectorAll('ol > li')).toHaveLength(2)
  })
})
