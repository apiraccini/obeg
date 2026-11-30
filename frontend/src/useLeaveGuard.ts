import { useEffect, useRef } from 'react'
import { useBlocker } from 'react-router'

/** While `busy`, asks before the user leaves the page or the screen; `onLeave` runs if they do. */
export function useLeaveGuard(
  busy: boolean,
  message: string,
  onLeave: () => void,
): void {
  const blocker = useBlocker(busy)
  const leave = useRef(onLeave)
  useEffect(() => {
    leave.current = onLeave
  })

  useEffect(() => {
    if (blocker.state !== 'blocked') return
    if (window.confirm(message)) {
      leave.current()
      blocker.proceed()
    } else blocker.reset()
  }, [blocker, message])

  useEffect(() => {
    if (!busy) return
    const warn = (event: BeforeUnloadEvent) => event.preventDefault()
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [busy])
}
