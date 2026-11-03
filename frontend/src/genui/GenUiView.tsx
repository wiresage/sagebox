import { A2uiSurface, type ReactCatalogComponent } from '@a2ui/react/v0_9'
import { MessageProcessor } from '@a2ui/web_core/v0_9'
import { useEffect, useRef, useState } from 'react'

import { api, ApiError, describeError } from '../api/client'
import { ApprovalCard } from '../components/ApprovalCard'
import { sageboxCatalog } from './catalog'
import { checkView } from './check'

type ActionPayload = { name: string; context: Record<string, unknown> }

/**
 * A view the assistant generated. The A2UI messages are processed against the SageBox catalog (the processor refuses anything the
 * catalog does not declare) and drawn by the React renderer. A button runs one of the server's typed actions; what comes back is a
 * change request, shown on an approval card under the view. The view itself can neither apply nor approve anything.
 */
export function GenUiView({ title, messages, chatId }: { title: string; messages: unknown[]; chatId: string | null }) {
  const [changes, setChanges] = useState<string[]>([])
  const [problem, setProblem] = useState<string | null>(null)
  const handler = useRef<(action: ActionPayload) => Promise<void>>(async () => undefined)

  useEffect(() => {
    handler.current = async (action) => {
      setProblem(null)
      try {
        const result = await api.post<{ change_id: string }>('/api/genui/actions', { name: action.name, context: action.context, chat_id: chatId })
        setChanges((current) => (current.includes(result.change_id) ? current : [...current, result.change_id]))
      } catch (error) {
        if (error instanceof ApiError && Array.isArray(error.data.problems)) {
          const list = error.data.problems as { field: string; message: string }[]
          setProblem(list.map((p) => `${p.field}: ${p.message}`).join('; '))
        } else setProblem(describeError(error))
      }
    }
  }, [chatId])

  // The handler runs when a button is pressed, never during render, so reading the ref there is safe.
  // eslint-disable-next-line react-hooks/refs
  const [built] = useState(() => {
    try {
      const problems = checkView(messages)
      if (problems.length) return { processor: null, error: problems.join(' ') }
      const processor = new MessageProcessor<ReactCatalogComponent>([sageboxCatalog], (action) => handler.current(action as ActionPayload))
      processor.processMessages(messages as Parameters<MessageProcessor<ReactCatalogComponent>['processMessages']>[0])
      return { processor, error: null as string | null }
    } catch (error) {
      return { processor: null, error: describeError(error) }
    }
  })
  useEffect(() => () => built.processor?.dispose(), [built.processor])

  if (!built.processor) {
    return (
      <div className="gu-view error-text" role="alert">
        This view could not be drawn: {built.error}
      </div>
    )
  }
  const surfaces = Array.from(built.processor.model.surfacesMap.values())
  return (
    <div className="gu-view" role="group" aria-label={title}>
      {surfaces.map((surface) => (
        <A2uiSurface key={surface.id} surface={surface} />
      ))}
      {problem ? (
        <p className="error-text" role="alert">
          {problem}
        </p>
      ) : null}
      {changes.map((id) => (
        <ApprovalCard key={id} changeId={id} />
      ))}
    </div>
  )
}
