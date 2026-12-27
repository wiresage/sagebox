import { useState } from 'react'

import { describeError } from '../api/client'
import { useClaudeAccount, useClaudeLogin, useClaudeUpdate, useClearProviderKey, useProviders, useSaveProvider, useSecretPlace, useSetActiveProvider, useTestProvider } from '../api/hooks'
import type { ProviderStatus } from '../api/types'
import { externalLink } from '../lib/links'
import { useToast } from './toast-context'

/** A Claude plan has no key to type: the person signs in to their own Claude Code, on Anthropic's page. */
function ClaudePlan({ provider }: { provider: ProviderStatus }) {
  const login = useClaudeLogin()
  const account = useClaudeAccount(true, login.isSuccess)
  const update = useClaudeUpdate()
  const data = account.data
  return (
    <div className="form">
      <p className="muted">{provider.note}</p>
      {account.isError ? <p className="error-text">{describeError(account.error)}</p> : null}
      {data ? <p className={data.signed_in ? 'ok-text' : 'error-text'}>{data.message}</p> : <p className="muted">Checking Claude Code...</p>}
      {data && !data.installed ? (
        <p className="muted">
          <a href={provider.help_url} {...externalLink()}>
            How to install Claude Code
          </a>
        </p>
      ) : null}
      {login.isSuccess && !data?.signed_in ? <p className="muted">Finish signing in in the browser window that opened.</p> : null}
      {login.isError ? <p className="error-text">{describeError(login.error)}</p> : null}
      {data?.version ? (
        <p className="muted">
          Claude Code {data.version}. The models in the assistant come from it, so update it when a new model is missing.
        </p>
      ) : null}
      {update.data ? <p className={update.data.ok ? 'muted' : 'error-text'}>{update.data.message}</p> : null}
      {update.isError ? <p className="error-text">{describeError(update.error)}</p> : null}
      <div className="actions">
        {data?.installed ? (
          <button type="button" disabled={update.isPending} onClick={() => update.mutate()}>
            {update.isPending ? 'Updating...' : 'Update Claude Code'}
          </button>
        ) : null}
        {data?.installed && !data.signed_in ? (
          <button type="button" className="primary" disabled={login.isPending} onClick={() => login.mutate()}>
            Sign in with Claude
          </button>
        ) : null}
        <button type="button" disabled={account.isFetching} onClick={() => void account.refetch()}>
          Check again
        </button>
      </div>
    </div>
  )
}

function ProviderForm({ provider }: { provider: ProviderStatus }) {
  const toast = useToast()
  const save = useSaveProvider()
  const clear = useClearProviderKey()
  const test = useTestProvider()
  const place = useSecretPlace()
  const [apiKey, setApiKey] = useState('')
  const [baseUrl, setBaseUrl] = useState(provider.base_url)
  const typed = apiKey.trim()

  function submit() {
    const body: { base_url?: string; api_key?: string } = {}
    if (provider.needs_base_url) body.base_url = baseUrl
    if (typed) body.api_key = typed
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

  // A key can be tried before it is saved: what is typed in the form is what gets tested.
  function tryIt() {
    test.mutate({ id: provider.id, body: { api_key: typed || undefined, base_url: provider.needs_base_url ? baseUrl : undefined } })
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
          placeholder={provider.has_key ? `Saved ${place}. Type to replace it.` : ''}
          onChange={(event) => {
            setApiKey(event.target.value)
            test.reset()
          }}
        />
      </label>
      {provider.help_url ? (
        <p className="muted">
          <a href={provider.help_url} {...externalLink()}>
            Where to get one
          </a>
        </p>
      ) : null}

      {save.isError ? <p className="error-text">{describeError(save.error)}</p> : null}
      {test.data ? (
        test.data.ok ? (
          <details className="test-result" open>
            <summary className="ok-text">{test.data.message}</summary>
            <p className="muted">
              Pick the model in the assistant (Ctrl J){typed ? ', after you save the key' : ''}. These are the models this key can use:
            </p>
            <ul className="model-list">
              {test.data.models.map((name) => (
                <li key={name} className="mono">
                  {name}
                </li>
              ))}
            </ul>
          </details>
        ) : (
          <p className="error-text">{test.data.message}</p>
        )
      ) : null}
      {test.isError ? <p className="error-text">{describeError(test.error)}</p> : null}

      <div className="actions">
        <button type="submit" className="primary" disabled={save.isPending}>
          Save
        </button>
        <button type="button" disabled={(!provider.ready && !typed) || test.isPending} onClick={tryIt}>
          {test.isPending ? 'Testing...' : 'Test connection'}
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
  const place = useSecretPlace()
  const data = providers.data
  if (!data) return <p className="muted">{providers.isError ? describeError(providers.error) : 'Loading...'}</p>
  const current = data.providers.find((p) => p.id === data.active) ?? data.providers[0]
  if (!current) return null
  return (
    <div className="card assistant-settings">
      <h2>Assistant</h2>
      <p className="muted">
        Where the assistant gets its model. Keys and tokens are saved {place}, never in plain text. What you ask, and what the assistant reads
        from a router (with secrets masked), goes to the provider you pick here.
      </p>
      <label>
        Provider
        <select value={data.active} onChange={(event) => setActive.mutate(event.target.value)}>
          {data.providers.map((p) => (
            <option key={p.id} value={p.id}>
              {p.label}
              {p.available ? (p.ready ? '' : ' (not set up)') : ' (not available here)'}
            </option>
          ))}
        </select>
      </label>
      {!current.available ? (
        <p className="muted" role="status">
          {current.problem}
        </p>
      ) : current.id === 'claude-code' ? (
        <ClaudePlan provider={current} />
      ) : (
        <ProviderForm key={current.id} provider={current} />
      )}
    </div>
  )
}
