import { useEffect, useState, useSyncExternalStore } from 'react'

/** Returns the value once it has not changed for a moment. */
export function useDebounced<Value>(value: Value, delay = 200) {
  const [settled, setSettled] = useState(value)
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), delay)
    return () => clearTimeout(timer)
  }, [value, delay])
  return settled
}

export function useMedia(query: string) {
  return useSyncExternalStore(
    (listener) => {
      const media = window.matchMedia(query)
      media.addEventListener('change', listener)
      return () => media.removeEventListener('change', listener)
    },
    () => window.matchMedia(query).matches,
  )
}

export function useTitle(title: string) {
  useEffect(() => {
    document.title = `${title} · Component Inventory`
  }, [title])
}

/** State that is still there after a reload. */
export function useStored<Value>(key: string, initial: Value) {
  const [value, setValue] = useState<Value>(() => {
    try {
      const saved = localStorage.getItem(key)
      return saved === null ? initial : (JSON.parse(saved) as Value)
    } catch {
      return initial
    }
  })
  const store = (next: Value) => {
    setValue(next)
    try {
      localStorage.setItem(key, JSON.stringify(next))
    } catch {
      // Without storage it lasts until the page is closed.
    }
  }
  return [value, store] as const
}
