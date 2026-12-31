import { useSyncExternalStore } from 'react'

export type Theme = 'system' | 'light' | 'dark'
/** The look of the app: its colors, corners and font, and of some, the shape of everything. Each is light and dark. */
export type Look =
  | 'classic'
  | 'graphite'
  | 'blueprint'
  | 'solder'
  | 'phosphor'
  | 'contrast'
  | 'sketch'
  | 'board'
  | 'datasheet'
  | 'retro'
  | 'pop'
  | 'cloud'
  | 'panels'
  | 'breadboard'
  | 'schematic'
  | 'neon'
  | 'bench'

export const THEMES: { value: Theme; label: string }[] = [
  { value: 'system', label: 'Like this device' },
  { value: 'light', label: 'Light' },
  { value: 'dark', label: 'Dark' },
]

export interface LookColor {
  value: string
  label: string
  swatch: string
}

/** The first color of a look is the one it has in the style sheets without a name. */
export const LOOKS: { value: Look; label: string; text: string; swatches: string[]; colors?: LookColor[] }[] = [
  { value: 'classic', label: 'Classic', text: 'Calm teal, the look the app always had.', swatches: ['oklch(0.47 0.09 170)', 'oklch(0.94 0.03 170)', 'oklch(0.145 0 0)'] },
  { value: 'graphite', label: 'Graphite', text: 'Black and white, with small corners. Nothing distracts from the numbers.', swatches: ['oklch(0.24 0 0)', 'oklch(0.92 0 0)', 'oklch(0.6 0 0)'] },
  { value: 'blueprint', label: 'Blueprint', text: 'Blue like a drawing on the bench, with sharp corners.', swatches: ['oklch(0.5 0.16 258)', 'oklch(0.8 0.12 220)', 'oklch(0.21 0.045 258)'] },
  { value: 'solder', label: 'Solder', text: 'Warm copper and cream, with round corners.', swatches: ['oklch(0.56 0.15 45)', 'oklch(0.78 0.14 68)', 'oklch(0.985 0.007 80)'] },
  {
    value: 'phosphor', label: 'Phosphor', text: 'A green terminal with a typewriter font. Best in the dark.', swatches: ['oklch(0.85 0.2 145)', 'oklch(0.48 0.14 150)', 'oklch(0.15 0.02 155)'],
    colors: [
      { value: 'green', label: 'Green', swatch: 'oklch(0.72 0.18 145)' },
      { value: 'amber', label: 'Amber', swatch: 'oklch(0.78 0.15 75)' },
      { value: 'ice', label: 'Ice', swatch: 'oklch(0.78 0.11 220)' },
    ],
  },
  { value: 'contrast', label: 'High contrast', text: 'The strongest contrast and clear borders, for small screens and bright light.', swatches: ['oklch(0.42 0.2 265)', 'oklch(0.85 0.15 90)', 'oklch(0 0 0)'] },
  {
    value: 'sketch', label: 'Sketch', text: 'Drawn by hand on a whiteboard, with the lettering of Excalidraw.', swatches: ['#6965db', '#ffec99', '#1e1e1e'],
    colors: [
      { value: 'violet', label: 'Violet', swatch: '#6965db' },
      { value: 'blue', label: 'Blue', swatch: 'oklch(0.57 0.16 250)' },
      { value: 'green', label: 'Green', swatch: 'oklch(0.57 0.14 150)' },
      { value: 'orange', label: 'Orange', swatch: 'oklch(0.63 0.16 50)' },
      { value: 'pink', label: 'Pink', swatch: 'oklch(0.6 0.19 355)' },
      { value: 'ink', label: 'Ink', swatch: 'oklch(0.3 0 0)' },
    ],
  },
  {
    value: 'board', label: 'Circuit board', text: 'Green solder mask, gold pads and white print.', swatches: ['#c9a227', '#0f5132', '#0a2e1f'],
    colors: [
      { value: 'green', label: 'Green', swatch: '#0f6b3f' },
      { value: 'blue', label: 'Blue', swatch: 'oklch(0.44 0.13 255)' },
      { value: 'red', label: 'Red', swatch: 'oklch(0.47 0.16 25)' },
      { value: 'purple', label: 'Purple', swatch: 'oklch(0.42 0.14 310)' },
      { value: 'black', label: 'Black', swatch: 'oklch(0.27 0 0)' },
    ],
  },
  {
    value: 'datasheet', label: 'Datasheet', text: 'Printed on paper: serif letters and thin rules instead of boxes.', swatches: ['#a11d21', '#fffefa', '#1a1a1a'],
    colors: [
      { value: 'red', label: 'Red', swatch: '#a11d21' },
      { value: 'blue', label: 'Blue', swatch: 'oklch(0.45 0.13 255)' },
      { value: 'green', label: 'Green', swatch: 'oklch(0.45 0.1 155)' },
    ],
  },
  {
    value: 'retro', label: 'Retro desktop', text: 'Gray windows with raised buttons and blue title bars, like in the nineties.', swatches: ['#000080', '#c0c0c0', '#008080'],
    colors: [
      { value: 'navy', label: 'Navy', swatch: '#000080' },
      { value: 'teal', label: 'Teal', swatch: 'oklch(0.42 0.08 195)' },
      { value: 'plum', label: 'Plum', swatch: 'oklch(0.4 0.12 330)' },
    ],
  },
  {
    value: 'pop', label: 'Pop', text: 'Thick outlines, hard shadows and loud colors.', swatches: ['#ffd23f', '#ff6b9d', '#111111'],
    colors: [
      { value: 'candy', label: 'Candy', swatch: '#ff9fc0' },
      { value: 'mint', label: 'Mint', swatch: '#5ee6b0' },
      { value: 'tangerine', label: 'Tangerine', swatch: '#ff9a3d' },
    ],
  },
  {
    value: 'cloud', label: 'Cloud', text: 'No lines at all: round, floating cards on a soft sky.', swatches: ['#5b6cf0', '#dfe7ff', '#f8dcef'],
    colors: [
      { value: 'sky', label: 'Sky', swatch: '#5b6cf0' },
      { value: 'rose', label: 'Rose', swatch: 'oklch(0.62 0.17 0)' },
      { value: 'meadow', label: 'Meadow', swatch: 'oklch(0.6 0.12 165)' },
      { value: 'peach', label: 'Peach', swatch: 'oklch(0.66 0.14 50)' },
    ],
  },
  {
    value: 'panels', label: 'Board panels', text: 'Each card is a small circuit board with white print and gold pads, on a plain page.', swatches: ['#1d6a45', '#d6ad3a', '#f4f4f2'],
    colors: [
      { value: 'green', label: 'Green', swatch: 'oklch(0.4 0.09 155)' },
      { value: 'blue', label: 'Blue', swatch: 'oklch(0.4 0.11 255)' },
      { value: 'red', label: 'Red', swatch: 'oklch(0.4 0.12 25)' },
      { value: 'purple', label: 'Purple', swatch: 'oklch(0.4 0.11 310)' },
      { value: 'black', label: 'Black', swatch: 'oklch(0.27 0 0)' },
    ],
  },
  { value: 'breadboard', label: 'Breadboard', text: 'White plastic with rows of holes, red and blue rails, and round buttons like jumper wires.', swatches: ['#fbfbf8', '#e03131', '#1c7ed6'] },
  { value: 'schematic', label: 'Schematic', text: 'A schematic sheet: thin red lines, square corners and a title block in the corner of each card.', swatches: ['#840000', '#009600', '#fffffb'] },
  {
    value: 'neon', label: 'Neon', text: 'Glowing outlines over a grid, like a synthwave poster. Best in the dark.', swatches: ['#ff2bd6', '#2de2e6', '#0d0221'],
    colors: [
      { value: 'magenta', label: 'Magenta', swatch: '#ff2bd6' },
      { value: 'cyan', label: 'Cyan', swatch: '#2de2e6' },
      { value: 'lime', label: 'Lime', swatch: '#9cff2e' },
    ],
  },
  { value: 'bench', label: 'Bench instrument', text: 'Brushed metal panels held by screws, with keys like those of a lab power supply.', swatches: ['#d5d8dc', '#e8590c', '#2b2f34'] },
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

/** The color of a look, or nothing for its first one, or when it has only one. */
export function readColor(look: Look) {
  const colors = LOOKS.find(({ value }) => value === look)?.colors ?? []
  const saved = read(`color-${look}`)
  return colors.findIndex(({ value }) => value === saved) > 0 ? saved! : ''
}

export function applyTheme() {
  const theme = readTheme()
  const root = document.documentElement
  root.classList.toggle('dark', theme === 'dark' || (theme === 'system' && prefersDark().matches))
  const look = readLook()
  if (look === 'classic') delete root.dataset.look
  else root.dataset.look = look
  const color = readColor(look)
  if (color) root.dataset.color = color
  else delete root.dataset.color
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

/** Whether the dark version of the look shows now. */
export const useIsDark = () => useSyncExternalStore(subscribe, () => document.documentElement.classList.contains('dark'))

export function useLook() {
  const look = useSyncExternalStore(subscribe, readLook)
  // One text for all of them, since a new list each time would look like a change.
  const colors = useSyncExternalStore(subscribe, () => LOOKS.map(({ value }) => readColor(value)).join(' ')).split(' ')
  return {
    look,
    setLook: (next: Look) => save('look', next),
    colorOf: (of: Look) => colors[LOOKS.findIndex(({ value }) => value === of)],
    /** Also changes to that look. */
    setColor: (of: Look, color: string) => {
      chosen.look = of
      save(`color-${of}`, color)
      save('look', of)
    },
  }
}
