import { useEffect, useRef, useState, useSyncExternalStore } from 'react'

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

/** Returns numbers that move to the given ones, or jump there for those who prefer less motion. */
export function useGlide(target: number[], duration = 400) {
  const [shown, setShown] = useState(target)
  const now = useRef(target)
  const key = JSON.stringify(target)
  useEffect(() => {
    const from = now.current
    const to = JSON.parse(key) as number[]
    const isStill = window.matchMedia('(prefers-reduced-motion: reduce)').matches || from.every((value, index) => value === to[index])
    let frame = 0
    let start: number | undefined
    const move = (time: number) => {
      start ??= time
      const done = isStill ? 1 : Math.min(1, (time - start) / duration)
      const eased = 1 - (1 - done) ** 3
      now.current = done === 1 ? to : from.map((value, index) => value + (to[index] - value) * eased)
      setShown(now.current)
      if (done < 1) frame = requestAnimationFrame(move)
    }
    frame = requestAnimationFrame(move)
    return () => cancelAnimationFrame(frame)
  }, [key, duration])
  return shown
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
