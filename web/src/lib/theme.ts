import { useSyncExternalStore } from 'react'

export type Theme = 'system' | 'light' | 'dark'
/** The look of the app: its colors, corners and font. Each has a light and a dark version. */
export type Look = 'classic' | 'graphite' | 'blueprint' | 'solder' | 'phosphor' | 'contrast'

export const THEMES: { value: Theme; label: string }[] = [
  { value: 'system', label: 'Like this device' },
  { value: 'light', label: 'Light' },
  { value: 'dark', label: 'Dark' },
]

export const LOOKS: { value: Look; label: string; text: string; swatches: string[] }[] = [
  { value: 'classic', label: 'Classic', text: 'Calm teal, the look the app always had.', swatches: ['oklch(0.47 0.09 170)', 'oklch(0.94 0.03 170)', 'oklch(0.145 0 0)'] },
  { value: 'graphite', label: 'Graphite', text: 'Black and white, with small corners. Nothing distracts from the numbers.', swatches: ['oklch(0.24 0 0)', 'oklch(0.92 0 0)', 'oklch(0.6 0 0)'] },
  { value: 'blueprint', label: 'Blueprint', text: 'Blue like a drawing on the bench, with sharp corners.', swatches: ['oklch(0.5 0.16 258)', 'oklch(0.8 0.12 220)', 'oklch(0.21 0.045 258)'] },
  { value: 'solder', label: 'Solder', text: 'Warm copper and cream, with round corners.', swatches: ['oklch(0.56 0.15 45)', 'oklch(0.78 0.14 68)', 'oklch(0.985 0.007 80)'] },
  { value: 'phosphor', label: 'Phosphor', text: 'A green terminal with a typewriter font. Best in the dark.', swatches: ['oklch(0.85 0.2 145)', 'oklch(0.48 0.14 150)', 'oklch(0.15 0.02 155)'] },
  { value: 'contrast', label: 'High contrast', text: 'The strongest contrast and clear borders, for small screens and bright light.', swatches: ['oklch(0.42 0.2 265)', 'oklch(0.85 0.15 90)', 'oklch(0 0 0)'] },
]

const listeners = new Set<() => void>()
const prefersDark = () => window.matchMedia('(prefers-color-scheme: dark)')

// What was chosen, for browsers that keep nothing, such as some private windows.
const chosen: Record<string, string> = {}

function read(name: string) {
  try {
    return chosen[name] ?? localStorage.getItem(name)
  } catch {
    return chosen[name] ?? null
  }
}

function readTheme(): Theme {
  const saved = read('theme')
  return saved === 'light' || saved === 'dark' ? saved : 'system'
}

function readLook(): Look {
  const saved = read('look')
  return LOOKS.some(({ value }) => value === saved) ? (saved as Look) : 'classic'
}

export function applyTheme() {
  const theme = readTheme()
  const root = document.documentElement
  root.classList.toggle('dark', theme === 'dark' || (theme === 'system' && prefersDark().matches))
  const look = readLook()
  if (look === 'classic') delete root.dataset.look
  else root.dataset.look = look
  listeners.forEach((listener) => listener())
}

function subscribe(listener: () => void) {
  listeners.add(listener)
  const media = prefersDark()
  media.addEventListener('change', applyTheme)
  return () => {
    listeners.delete(listener)
    media.removeEventListener('change', applyTheme)
  }
}

function save(name: string, value: string) {
  chosen[name] = value
  try {
    localStorage.setItem(name, value)
  } catch {
    // Private windows may not keep it. The choice still counts until the page is closed.
  }
  applyTheme()
}

export function useTheme() {
  const theme = useSyncExternalStore(subscribe, readTheme)
  return { theme, setTheme: (next: Theme) => save('theme', next) }
}

export function useLook() {
  const look = useSyncExternalStore(subscribe, readLook)
  return { look, setLook: (next: Look) => save('look', next) }
}
