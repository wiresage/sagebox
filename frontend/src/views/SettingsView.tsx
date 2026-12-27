import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState, type ReactNode } from 'react'

import { api, describeError } from '../api/client'
import { useComponents, useSecretPlace, useSession, useSettings } from '../api/hooks'
import type { Settings } from '../api/types'
import { AssistantSettings } from '../components/AssistantSettings'
import { PromptSettings } from '../components/PromptSettings'
import { useToast } from '../components/toast-context'
import { externalLink } from '../lib/links'
import { href, SETTINGS_SECTIONS, type SettingsSection } from '../lib/route'

const TITLES: Record<SettingsSection, string> = {
  assistant: 'Assistant',
  instructions: 'Instructions',
  appearance: 'Appearance',
  safety: 'Safety',
  components: 'Components',
  about: 'About',
}

function SettingsForm({ title, initial, fields, children }: { title: string; initial: Settings; fields: (keyof Settings)[]; children: (draft: Settings, set: (patch: Partial<Settings>) => void) => ReactNode }) {
  const client = useQueryClient()
  const toast = useToast()
  const [draft, setDraft] = useState<Settings>(initial)
  const save = useMutation({
    mutationFn: (patch: Partial<Settings>) => api.put<Settings>('/api/settings', patch),
    onSuccess: (saved) => {
      client.setQueryData(['settings'], saved)
      toast.show('Settings saved.', 'success')
    },
  })

  return (
    <form
      className="card form settings-form"
      onSubmit={(event) => {
        event.preventDefault()
        save.mutate(Object.fromEntries(fields.map((key) => [key, draft[key]])))
      }}
    >
      <h2>{title}</h2>
      {children(draft, (patch) => setDraft((current) => ({ ...current, ...patch })))}
      {save.isError ? <p className="error-text">{describeError(save.error)}</p> : null}
      <div className="actions">
        <button type="submit" className="primary" disabled={save.isPending}>
          Save
        </button>
      </div>
    </form>
  )
}

function Appearance({ initial }: { initial: Settings }) {
  return (
    <SettingsForm title="Appearance" initial={initial} fields={['theme']}>
      {(draft, set) => (
        <label>
          Theme
          <select value={draft.theme} onChange={(event) => set({ theme: event.target.value as Settings['theme'] })}>
            <option value="system">Follow the system</option>
            <option value="light">Light</option>
            <option value="dark">Dark</option>
          </select>
        </label>
      )}
    </SettingsForm>
  )
}

function Safety({ initial }: { initial: Settings }) {
  return (
    <SettingsForm title="Safety" initial={initial} fields={['safe_mode_seconds', 'strict_script_check']}>
      {(draft, set) => (
        <>
          <label>
            Revert an applied change automatically after (seconds)
            <input type="number" min={30} max={900} value={draft.safe_mode_seconds} onChange={(event) => set({ safe_mode_seconds: Number(event.target.value) })} />
          </label>
          <p className="muted">A change is applied inside RouterOS Safe Mode. If nobody keeps or reverts it within this time, it is reverted. If SageBox closes or crashes, RouterOS reverts it as well.</p>
          <label className="check">
            <input type="checkbox" checked={draft.strict_script_check} onChange={(event) => set({ strict_script_check: event.target.checked })} />
            Refuse to apply a script when the script check has warnings (not only errors)
          </label>
        </>
      )}
    </SettingsForm>
  )
}

function Components() {
  const components = useComponents()
  if (components.isError) return <p className="error-text">{describeError(components.error)}</p>
  return (
    <div className="card">
      <h2>Components</h2>
      <p className="muted">The WireSage projects built into this copy of SageBox, and the version of each.</p>
      <ul className="component-list">
      {(components.data ?? []).map((part) => (
        <li key={part.name}>
          <div>
            <a href={part.url} {...externalLink()}>
              {part.name}
            </a>
            <p className="muted">{part.detail}</p>
          </div>
          <span className="chip mono">{part.version ?? 'not installed'}</span>
        </li>
      ))}
      </ul>
    </div>
  )
}

function About() {
  const session = useSession()
  if (!session.data) return <p className="muted">Loading...</p>
  return (
    <div className="card about">
      <h2>About</h2>
      <dl className="facts">
        <dt>Version</dt>
        <dd>{session.data.version}</dd>
        <dt>System</dt>
        <dd>{session.data.platform}</dd>
        <dt>Passwords and keys</dt>
        <dd>
          {session.data.mode === 'server'
            ? 'encrypted on the server'
            : session.data.keychain
              ? 'in the OS keychain'
              : 'no OS keychain: SageBox cannot save passwords'}
        </dd>
        <dt>Mode</dt>
        <dd>{session.data.demo ? 'demo (fake routers, nothing is saved)' : 'normal'}</dd>
        <dt>Links</dt>
        <dd className="links">
          {['sagebox.dev', 'wiresage.dev', 'mikrotik-mcp.com'].map((site) => (
            <a key={site} href={`https://${site}`} {...externalLink()}>
              {site}
            </a>
          ))}
        </dd>
      </dl>
    </div>
  )
}

export function SettingsView({ section }: { section: SettingsSection }) {
  const settings = useSettings()
  const place = useSecretPlace()
  const form = (render: (initial: Settings) => ReactNode) => (settings.data ? render(settings.data) : <p className="muted">Loading...</p>)
  return (
    <section className="page">
      <header className="page-head">
        <div>
          <h1>Settings</h1>
          <p className="muted">Stored by SageBox. Passwords and keys are kept {place}, never in plain text.</p>
        </div>
      </header>
      <div className="settings">
        <nav className="settings-nav" aria-label="Settings sections">
          {SETTINGS_SECTIONS.map((id) => (
            <a key={id} href={href.settings(id)} className={id === section ? 'active' : undefined} aria-current={id === section ? 'page' : undefined}>
              {TITLES[id]}
            </a>
          ))}
        </nav>
        <div className="settings-body">
          {section === 'assistant' ? <AssistantSettings /> : null}
          {section === 'instructions' ? <PromptSettings /> : null}
          {section === 'appearance' ? form((initial) => <Appearance initial={initial} />) : null}
          {section === 'safety' ? form((initial) => <Safety initial={initial} />) : null}
          {section === 'components' ? <Components /> : null}
          {section === 'about' ? <About /> : null}
        </div>
      </div>
    </section>
  )
}
