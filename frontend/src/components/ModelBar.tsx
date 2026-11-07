import { describeError } from '../api/client'
import { useProviderModels, useProviders, useSaveProvider, useSession } from '../api/hooks'

const EFFORTS: [string, string][] = [
  ['', 'Default'],
  ['low', 'Low'],
  ['medium', 'Medium'],
  ['high', 'High'],
  ['xhigh', 'Extra high'],
  ['max', 'Max'],
]

/** The model and the effort of the assistant, chosen where the person is chatting. The models are the ones the key can use. */
export function ModelBar() {
  const providers = useProviders()
  const session = useSession()
  const save = useSaveProvider()
  const active = providers.data?.providers.find((p) => p.id === providers.data?.active)
  const models = useProviderModels(active?.id ?? '', Boolean(active?.ready) && !session.data?.demo)
  if (!active || session.data?.demo) return null

  const current = active.model || active.default_model
  const listed = models.data?.models ?? []
  const options = current && !listed.includes(current) ? [current, ...listed] : listed
  const note = models.isLoading ? 'Loading the models...' : (models.data?.message ?? (save.isError ? describeError(save.error) : ''))

  return (
    <div className="model-bar">
      <label>
        Model
        <select
          aria-label="Model"
          value={current}
          disabled={!active.ready || save.isPending || (options.length === 0 && active.id !== 'copilot')}
          title={note}
          onChange={(event) => save.mutate({ id: active.id, body: { model: event.target.value } })}
        >
          {active.id === 'copilot' ? <option value="">Default</option> : null}
          {active.id !== 'copilot' && !current ? (
            <option value="" disabled>
              {models.isLoading ? 'Loading...' : 'No models listed'}
            </option>
          ) : null}
          {options.map((name) => (
            <option key={name} value={name}>
              {name}
            </option>
          ))}
        </select>
      </label>
      <label>
        Effort
        <select
          aria-label="Effort"
          value={active.effort}
          disabled={!active.ready || save.isPending}
          title="How hard the model thinks. Not every model supports it: pick Default if a model refuses."
          onChange={(event) => save.mutate({ id: active.id, body: { effort: event.target.value } })}
        >
          {EFFORTS.map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
      </label>
    </div>
  )
}
