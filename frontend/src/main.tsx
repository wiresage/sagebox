import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'

import App from './App'
import { AuthGate } from './components/AuthGate'
import { ToastProvider } from './components/ToastProvider'
import './styles/app.css'

const client = new QueryClient({
  defaultOptions: { queries: { refetchOnWindowFocus: false } },
})

// The window's own menu (Back, Reload, Save page, View source) is of no use in the app. Text fields keep theirs for paste, and the
// chat messages and rows draw their own.
document.addEventListener('contextmenu', (event) => {
  const target = event.target instanceof HTMLElement ? event.target : null
  if (!target?.closest('input, textarea, [contenteditable="true"]')) event.preventDefault()
})

const root = document.getElementById('root')
if (!root) throw new Error('missing #root')

createRoot(root).render(
  <StrictMode>
    <QueryClientProvider client={client}>
      <ToastProvider>
        <AuthGate>
          <App />
        </AuthGate>
      </ToastProvider>
    </QueryClientProvider>
  </StrictMode>,
)
