import { useEffect, useRef, useState } from 'react'

import { describeError } from '../api/client'
import { useProviderModels, useProviders, useSaveProvider, useSession } from '../api/hooks'
import type { ModelDetail } from '../api/types'
import { effortLabel, effortsFor, modelChoices } from '../lib/models'
import { Icon } from './Icon'

type Side = 'effort' | 'more'

const SIDE_WIDTH = 290

function Choice({ label, sub, mark, selected, badge, onClick }: { label: string; sub?: string; mark?: string; selected: boolean; badge?: string; onClick: () => void }) {
  return (
    <button type="button" role="menuitemradio" aria-checked={selected} className="picker-item" onClick={onClick}>
      <span className="picker-text">
        <span>
          {label}
          {badge ? <span className="chip">{badge}</span> : null}
        </span>
        {sub ? <span className="picker-sub">{sub}</span> : null}
      </span>
      {selected ? <Icon name="check" size={15} /> : <span className="picker-sub">{mark}</span>}
    </button>
  )
}

/** The model and the effort of the assistant, in one menu where the person is chatting. The models are the ones the account can use. */
export function ModelBar() {
  const providers = useProviders()
  const session = useSession()
  const save = useSaveProvider()
  const active = providers.data?.providers.find((p) => p.id === providers.data?.active)
  // A server of your own has no default model: the menu is where one is picked.
  const usable = Boolean(active?.ready || active?.needs_model)
  const models = useProviderModels(active?.id ?? '', usable && !session.data?.demo)
  const [open, setOpen] = useState(false)
  const [side, setSide] = useState<Side | null>(null)
  const [flip, setFlip] = useState(false)
  const root = useRef<HTMLDivElement>(null)
  const menu = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!open) return
    const outside = (event: MouseEvent) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false)
    }
    window.addEventListener('mousedown', outside)
    return () => window.removeEventListener('mousedown', outside)
  }, [open])

  if (!active || session.data?.demo) return null

  const current = active.model || active.default_model
  const prompt = active.needs_model ? 'Pick a model' : 'Default'
  const listed = modelChoices(models.data?.models ?? [], models.data?.details, current)
  const choices: ModelDetail[] = active.id === 'copilot' ? [{ id: '', name: 'Default', description: '', efforts: ['low', 'medium', 'high', 'xhigh', 'max'], recommended: false, more: false }, ...listed] : listed
  const main = choices.filter((m) => !m.more)
  const more = choices.filter((m) => m.more)
  const chosen = choices.find((m) => m.id === current)
  const note = models.isLoading ? 'Loading the models...' : (models.data?.message ?? (save.isError ? describeError(save.error) : ''))

  function toggle() {
    setSide(null)
    setOpen((value) => !value)
  }

  function showSide(next: Side) {
    const box = menu.current?.getBoundingClientRect()
    setFlip(Boolean(box && box.right + SIDE_WIDTH > window.innerWidth))
    setSide(next)
  }

  function pickModel(model: ModelDetail) {
    // An effort the new model does not have goes back to its default.
    const keep = active!.effort === '' || model.efforts.includes(active!.effort)
    save.mutate({ id: active!.id, body: { model: model.id, ...(keep ? {} : { effort: '' }) } })
    setOpen(false)
  }

  const item = (model: ModelDetail, index: number | null) => (
    <Choice
      key={model.id}
      label={model.name}
      sub={model.description}
      mark={index !== null && index < 9 ? String(index + 1) : ''}
      selected={model.id === current}
      onClick={() => pickModel(model)}
    />
  )

  return (
    <div
      className="model-bar"
      ref={root}
      onKeyDown={(event) => {
        if (!open) return
        if (event.key === 'Escape') {
          event.stopPropagation()
          setOpen(false)
        } else if (/^[1-9]$/.test(event.key) && main[Number(event.key) - 1]) {
          event.preventDefault()
          pickModel(main[Number(event.key) - 1]!)
        }
      }}
    >
      <button type="button" className="picker-button" aria-haspopup="menu" aria-expanded={open} aria-label="Model and effort" title={note} disabled={!usable} onClick={toggle}>
        {chosen?.name ?? (current || prompt)}
        {active.effort ? <span className="muted">{effortLabel(active.effort)}</span> : null}
        <span aria-hidden="true">▾</span>
      </button>
      {open ? (
        <div className="picker" role="menu" ref={menu}>
          <div className="picker-scroll">
            {note ? <p className="picker-note">{note}</p> : null}
            {main.map((model, index) => item(model, index))}
          </div>
          <hr />
          <button type="button" role="menuitem" className="picker-item" aria-expanded={side === 'effort'} onMouseEnter={() => showSide('effort')} onClick={() => showSide('effort')}>
            <span className="picker-text">Effort</span>
            <span className="picker-sub">{effortLabel(active.effort)} ›</span>
          </button>
          {more.length > 0 ? (
            <button type="button" role="menuitem" className="picker-item" aria-expanded={side === 'more'} onMouseEnter={() => showSide('more')} onClick={() => showSide('more')}>
              <span className="picker-text">More models</span>
              <span className="picker-sub">›</span>
            </button>
          ) : null}
          {side ? (
            <div className={flip ? 'picker picker-side flip' : 'picker picker-side'} role="menu" aria-label={side === 'effort' ? 'Effort' : 'More models'}>
              <div className="picker-scroll">
                {side === 'effort' ? (
                  <>
                    <p className="picker-note">Higher effort means more thorough answers, but they take longer and use your limits faster.</p>
                    {effortsFor(chosen).map(([value, label]) => (
                      <Choice
                        key={value}
                        label={label}
                        badge={value === '' ? 'Recommended' : undefined}
                        selected={active.effort === value}
                        onClick={() => {
                          save.mutate({ id: active.id, body: { effort: value } })
                          setOpen(false)
                        }}
                      />
                    ))}
                  </>
                ) : (
                  more.map((model) => item(model, null))
                )}
              </div>
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  )
}
