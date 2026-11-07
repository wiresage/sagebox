import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'

import { api, describeError } from '../api/client'
import { useSession, useSettings } from '../api/hooks'
import type { Settings } from '../api/types'
import { AssistantSettings } from '../components/AssistantSettings'
import { useToast } from '../components/toast-context'

function SettingsForm({ initial }: { initial: Settings }) {
  const client = useQueryClient()
  const toast = useToast()
  const [draft, setDraft] = useState<Settings>(initial)
  const save = useMutation({
    mutationFn: (settings: Settings) => api.put<Settings>('/api/settings', settings),
    onSuccess: (saved) => {
      client.setQueryData(['settings'], saved)
      toast.show('Settings saved.', 'success')
    },
  })

  return (
    <form
      className="form settings-form"
      onSubmit={(event) => {
        event.preventDefault()
        save.mutate(draft)
      }}
    >
      <h2>Appearance</h2>
      <label>
        Theme
        <select value={draft.theme} onChange={(event) => setDraft({ ...draft, theme: event.target.value as Settings['theme'] })}>
          <option value="system">Follow the system</option>
          <option value="light">Light</option>
          <option value="dark">Dark</option>
        </select>
      </label>

      <h2>Safety</h2>
      <label>
        Revert an applied change automatically after (seconds)
        <input
          type="number"
          min={30}
          max={900}
          value={draft.safe_mode_seconds}
          onChange={(event) => setDraft({ ...draft, safe_mode_seconds: Number(event.target.value) })}
        />
      </label>
      <p className="muted">
        A change is applied inside RouterOS Safe Mode. If nobody keeps or reverts it within this time, it is reverted. If SageBox closes or crashes, RouterOS reverts it as well.
      </p>
      <label className="check">
        <input type="checkbox" checked={draft.strict_script_check} onChange={(event) => setDraft({ ...draft, strict_script_check: event.target.checked })} />
        Refuse to apply a script when the script check has warnings (not only errors)
      </label>

      {save.isError ? <p className="error-text">{describeError(save.error)}</p> : null}
      <div className="actions">
        <button type="submit" className="primary" disabled={save.isPending}>
          Save settings
        </button>
      </div>
    </form>
  )
}

export function SettingsView() {
  const settings = useSettings()
  const session = useSession()
  return (
    <section className="page">
      <header className="page-head">
        <div>
          <h1>Settings</h1>
          <p className="muted">Stored on this computer. Passwords and keys are in the OS keychain, never here.</p>
        </div>
      </header>
      <AssistantSettings />
      {settings.data ? <SettingsForm initial={settings.data} /> : <p className="muted">Loading...</p>}
      {session.data ? (
        <div className="card about">
          <h2>About</h2>
          <dl className="facts">
            <dt>Version</dt>
            <dd>{session.data.version}</dd>
            <dt>System</dt>
            <dd>{session.data.platform}</dd>
            <dt>OS keychain</dt>
            <dd>{session.data.keychain ? 'available' : 'not available: SageBox cannot save passwords'}</dd>
            <dt>Mode</dt>
            <dd>{session.data.demo ? 'demo (fake routers, nothing is saved)' : 'normal'}</dd>
            <dt>Links</dt>
            <dd className="links">
              <a href="https://sagebox.dev">sagebox.dev</a>
              <a href="https://wiresage.dev">wiresage.dev</a>
              <a href="https://mikrotik-mcp.com">mikrotik-mcp.com</a>
            </dd>
          </dl>
        </div>
      ) : null}
    </section>
  )
}
