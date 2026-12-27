import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { UNAUTHORIZED } from '../api/client'
import { AuthGate } from './AuthGate'

const reply = (body: unknown, status = 200) => Promise.resolve(new Response(JSON.stringify(body), { status }))

function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <AuthGate>
        <p>the app</p>
      </AuthGate>
    </QueryClientProvider>,
  )
}

describe('AuthGate', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('passes straight through where there is no sign-in', async () => {
    vi.stubGlobal('fetch', vi.fn(() => reply({ mode: 'local', authenticated: true })))
    show()
    expect(await screen.findByText('the app')).toBeInTheDocument()
  })

  it('asks for the password, says why it was refused, and lets the owner in', async () => {
    let signedIn = false
    const fetch = vi.fn((path: string, init?: RequestInit) => {
      if (path === '/api/auth/status') return reply({ mode: 'server', authenticated: signedIn })
      const { password } = JSON.parse(String(init?.body)) as { password: string }
      if (password !== 'right') return reply({ code: 'wrong_password', message: 'That password is not right.' }, 401)
      signedIn = true
      return reply({ authenticated: true })
    })
    vi.stubGlobal('fetch', fetch)
    show()

    const field = await screen.findByLabelText('Password')
    expect(screen.queryByText('the app')).not.toBeInTheDocument()
    fireEvent.change(field, { target: { value: 'wrong' } })
    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('That password is not right.')

    fireEvent.change(field, { target: { value: 'right' } })
    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(await screen.findByText('the app')).toBeInTheDocument()
  })

  it('goes back to the sign-in when the session ends while the page is open', async () => {
    let signedIn = true
    vi.stubGlobal('fetch', vi.fn(() => reply({ mode: 'server', authenticated: signedIn })))
    show()
    expect(await screen.findByText('the app')).toBeInTheDocument()

    signedIn = false
    window.dispatchEvent(new Event(UNAUTHORIZED))

    await waitFor(() => expect(screen.getByLabelText('Password')).toBeInTheDocument())
  })
})
