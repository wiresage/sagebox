import { useEffect, useRef, useState, type ReactNode } from 'react'

import { Dialog } from '../components/Dialog'
import { useViewActions } from './actions-context'

/** A button that opens its content in a dialog. It closes itself when the content proposes a change, so the approval card is in view. */
export function ModalView({ label, title, open: startOpen, children }: { label: string; title: string; open: boolean; children: ReactNode }) {
  const { proposals, live } = useViewActions()
  const [open, setOpen] = useState(startOpen && live)
  const seen = useRef(proposals)

  useEffect(() => {
    if (proposals > seen.current) setOpen(false)
    seen.current = proposals
  }, [proposals])

  return (
    <>
      <button type="button" className="gu-modal-button" onClick={() => setOpen(true)}>
        {label}
      </button>
      {open ? (
        <Dialog title={title} onClose={() => setOpen(false)} wide>
          {children}
        </Dialog>
      ) : null}
    </>
  )
}
