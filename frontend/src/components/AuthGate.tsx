import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useState, type ReactNode } from 'react'

import { api, ApiError, describeError, UNAUTHORIZED } from '../api/client'
import { useAuthStatus } from '../api/hooks'

/** The sign-in form of a SageBox server. */
function SignIn({ onDone }: { onDone: () => void }) {
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  async function submit() {
    setBusy(true)
    setError(null)
    try {
      await api.post('/api/auth/login', { password })
      onDone()
    } catch (failure) {
      setError(failure instanceof ApiError ? failure.message : describeError(failure))
      setBusy(false)
    }
  }

  return (
    <main className="sign-in">
      <form
        className="form card"
        onSubmit={(event) => {
          event.preventDefault()
          void submit()
        }}
      >
        <h1>
          <img src="/icon.svg" alt="" width={32} height={32} /> SageBox
        </h1>
        <label>
          Password
          <input type="password" name="password" autoComplete="current-password" autoFocus value={password} onChange={(event) => setPassword(event.target.value)} />
        </label>
        {error ? (
          <p className="error-text" role="alert">
            {error}
          </p>
        ) : null}
        <button type="submit" className="primary" disabled={busy || password === ''}>
          Sign in
        </button>
      </form>
    </main>
  )
}

/** Shows the app once the server says who is asking. The desktop app and `sagebox serve` have no sign-in and pass straight through. */
export function AuthGate({ children }: { children: ReactNode }) {
  const client = useQueryClient()
  const status = useAuthStatus()
  const refetch = status.refetch

  // A session can end while the page is open (signed out elsewhere, expired, server restarted).
  useEffect(() => {
    const again = () => void refetch()
    window.addEventListener(UNAUTHORIZED, again)
    return () => window.removeEventListener(UNAUTHORIZED, again)
  }, [refetch])

  if (status.isError) {
    return (
      <main className="blocked">
        <h1>SageBox</h1>
        <p className="error-text">SageBox did not answer: {describeError(status.error)}</p>
      </main>
    )
  }
  if (!status.data) return null
  if (status.data.mode === 'server' && !status.data.authenticated) {
    return (
      <SignIn
        onDone={() => {
          client.clear() // nothing read before the sign-in may linger
          void refetch()
        }}
      />
    )
  }
  return <>{children}</>
}
