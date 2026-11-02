import { useState } from 'react'

import { describeError } from '../api/client'
import { useClearProviderKey, useProviderModels, useProviders, useSaveProvider, useSetActiveProvider, useTestProvider } from '../api/hooks'
import type { ProviderStatus } from '../api/types'
import { useToast } from './toast-context'

function ProviderForm({ provider }: { provider: ProviderStatus }) {
  const toast = useToast()
  const save = useSaveProvider()
  const clear = useClearProviderKey()
  const test = useTestProvider()
  const models = useProviderModels(provider.id, provider.ready)
  const [apiKey, setApiKey] = useState('')
  const [model, setModel] = useState(provider.model)
  const [baseUrl, setBaseUrl] = useState(provider.base_url)
  const listId = `models-${provider.id}`
  const suggestions = models.data?.models ?? provider.suggested_models

  function submit() {
    const body: { model: string; base_url?: string; api_key?: string } = { model }
    if (provider.needs_base_url) body.base_url = baseUrl
    if (apiKey.trim()) body.api_key = apiKey.trim()
    save.mutate(
      { id: provider.id, body },
      {
        onSuccess: () => {
          setApiKey('')
          test.reset()
          toast.show(`${provider.label} saved.`, 'success')
        },
      },
    )
  }

  return (
    <form
      className="form"
      onSubmit={(event) => {
        event.preventDefault()
        submit()
      }}
    >
      <p className="muted">{provider.note}</p>

      {provider.needs_base_url ? (
        <label>
          Server address
          <input value={baseUrl} placeholder={provider.default_base_url} onChange={(event) => setBaseUrl(event.target.value)} spellCheck={false} />
        </label>
      ) : null}

      <label>
        {provider.key_label}
        <input
          type="password"
          autoComplete="off"
          spellCheck={false}
          value={apiKey}
          placeholder={provider.has_key ? 'Saved in the OS keychain. Type to replace it.' : ''}
          onChange={(event) => setApiKey(event.target.value)}
        />
      </label>
      {provider.help_url ? (
        <p className="muted">
          <a href={provider.help_url}>Where to get one</a>
        </p>
      ) : null}

      <label>
        Model {provider.id === 'copilot' ? '(empty: the runtime chooses)' : ''}
        <input
          list={listId}
          value={model}
          placeholder={provider.default_model || 'model name'}
          onChange={(event) => setModel(event.target.value)}
          spellCheck={false}
        />
        <datalist id={listId}>
          {suggestions.map((name) => (
            <option key={name} value={name} />
          ))}
        </datalist>
      </label>
      {models.data?.message ? <p className="muted">{models.data.message}</p> : null}

      {save.isError ? <p className="error-text">{describeError(save.error)}</p> : null}
      {test.data ? <p className={test.data.ok ? 'ok-text' : 'error-text'}>{test.data.message}</p> : null}
      {test.isError ? <p className="error-text">{describeError(test.error)}</p> : null}

      <div className="actions">
        <button type="submit" className="primary" disabled={save.isPending}>
          Save
        </button>
        <button type="button" disabled={!provider.ready || test.isPending} onClick={() => test.mutate(provider.id)}>
          Test connection
        </button>
        <button type="button" className="danger" disabled={!provider.has_key || clear.isPending} onClick={() => clear.mutate(provider.id)}>
          Remove key
        </button>
      </div>
    </form>
  )
}

export function AssistantSettings() {
  const providers = useProviders()
  const setActive = useSetActiveProvider()
  const data = providers.data
  if (!data) return <p className="muted">{providers.isError ? describeError(providers.error) : 'Loading...'}</p>
  const current = data.providers.find((p) => p.id === data.active) ?? data.providers[0]
  if (!current) return null
  return (
    <div className="card assistant-settings">
      <h2>Assistant</h2>
      <p className="muted">
        Where the assistant gets its model. Keys and tokens are saved in the OS keychain, never in a file. What you ask, and what the assistant reads
        from a router (with secrets masked), goes to the provider you pick here.
      </p>
      <label>
        Provider
        <select value={data.active} onChange={(event) => setActive.mutate(event.target.value)}>
          {data.providers.map((p) => (
            <option key={p.id} value={p.id}>
              {p.label}
              {p.ready ? '' : ' (not set up)'}
            </option>
          ))}
        </select>
      </label>
      <ProviderForm key={current.id} provider={current} />
    </div>
  )
}
