import { useCallback, useEffect, type RefObject } from 'react'
import { useBlocker } from 'react-router'

import { ConfirmDialog } from './common'

/** Asks before a form with changes is left. Once `isDone` is set, such as after saving, it lets go. */
export function LeaveGuard({ isChanged, isDone }: { isChanged: boolean; isDone: RefObject<boolean> }) {
  const blocker = useBlocker(useCallback(() => isChanged && !isDone.current, [isChanged, isDone]))
  useEffect(() => {
    if (!isChanged) return
    // Closing the tab or reloading. The browser asks in its own words.
    const ask = (event: BeforeUnloadEvent) => {
      if (!isDone.current) event.preventDefault()
    }
    window.addEventListener('beforeunload', ask)
    return () => window.removeEventListener('beforeunload', ask)
  }, [isChanged, isDone])
  return (
    <ConfirmDialog
      open={blocker.state === 'blocked'}
      title="Leave without saving?"
      text="What you changed here has not been saved yet."
      cancel="Keep editing"
      action="Leave without saving"
      onConfirm={() => blocker.proceed?.()}
      onClose={() => blocker.reset?.()}
    />
  )
}
