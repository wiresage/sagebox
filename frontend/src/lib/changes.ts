import type { Change, ChangeStatus } from '../api/types'

export const STATUS_LABEL: Record<ChangeStatus, string> = {
  invalid: 'Refused by the checks',
  pending: 'Waiting for your decision',
  rejected: 'Rejected',
  approved: 'Approved',
  applying: 'Applying in Safe Mode',
  applied: 'Applied, held by Safe Mode',
  committed: 'Kept',
  rolled_back: 'Reverted',
  failed: 'Failed, nothing changed',
}

/** The tone of the status chip: what the person should feel about it, not what it technically is. */
export function statusTone(status: ChangeStatus): 'wait' | 'good' | 'bad' | 'neutral' {
  switch (status) {
    case 'pending':
    case 'applied':
    case 'approved':
    case 'applying':
      return 'wait'
    case 'committed':
      return 'good'
    case 'failed':
    case 'invalid':
      return 'bad'
    default:
      return 'neutral'
  }
}

/** Changes that need the person: a decision on a proposal, or on an applied change that Safe Mode holds. */
export function needsDecision(change: Change): boolean {
  return change.status === 'pending' || change.status === 'applied'
}

export function formatClock(seconds: number): string {
  const total = Math.max(0, Math.floor(seconds))
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, '0')}`
}

/** The last thing that happened to a change, in the words the engine recorded it. */
export function lastEvent(change: Change): string {
  return change.events.at(-1)?.detail ?? ''
}

export const CONFIRM_PHRASE = 'I understand'
