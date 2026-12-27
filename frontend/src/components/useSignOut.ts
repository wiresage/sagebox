import { useQueryClient } from '@tanstack/react-query'

import { api } from '../api/client'
import { useAuthStatus } from '../api/hooks'

/** The action behind "Sign out", or null where there is no sign-in. */
export function useSignOut() {
  const client = useQueryClient()
  const status = useAuthStatus()
  if (status.data?.mode !== 'server') return null
  return async () => {
    try {
      await api.post('/api/auth/logout')
    } finally {
      client.clear()
      window.location.assign('/')
    }
  }
}
