import { useEffect, useSyncExternalStore } from 'react'

export const DEMO_USER_ID = 'demo'
const KEY = 'obeg.user'
const listeners = new Set<() => void>()

window.addEventListener('storage', (event) => {
  if (event.key === KEY) window.location.reload()
})

export function getUserId(): string {
  return localStorage.getItem(KEY) ?? DEMO_USER_ID
}

export function setUserId(id: string): void {
  localStorage.setItem(KEY, id)
  for (const listener of listeners) listener()
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

export function useUserId(): string {
  return useSyncExternalStore(subscribe, getUserId)
}

let working = false
const workingListeners = new Set<() => void>()

function subscribeWorking(listener: () => void): () => void {
  workingListeners.add(listener)
  return () => workingListeners.delete(listener)
}

function setWorking(value: boolean) {
  working = value
  for (const listener of workingListeners) listener()
}

/** A screen with an agent running reports it, so the User cannot change mid-Turn. */
export function useReportWorking(busy: boolean): void {
  useEffect(() => {
    setWorking(busy)
    return () => setWorking(false)
  }, [busy])
}

export function useWorking(): boolean {
  return useSyncExternalStore(subscribeWorking, () => working)
}
