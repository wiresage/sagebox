import { createContext, useContext } from 'react'

export type Proposed = { ok: true } | { ok: false; problem: string }

/** What a part of a view may do: propose a change (it waits for approval on a card under the view) and see how many were proposed. */
export type ViewActions = {
  propose: (name: string, context: Record<string, unknown>) => Promise<Proposed>
  proposals: number
  /** The view has just been shown. A modal asked to open at once does so only then, not when the chat is read back later. */
  live: boolean
}

export const ViewActionsContext = createContext<ViewActions>({
  propose: async () => ({ ok: false, problem: 'This view cannot propose changes.' }),
  proposals: 0,
  live: false,
})

export function useViewActions(): ViewActions {
  return useContext(ViewActionsContext)
}
