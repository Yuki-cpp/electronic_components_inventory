export const count = (number: number, noun: string, plural = `${noun}s`) =>
  `${number.toLocaleString('en-US')} ${number === 1 ? noun : plural}`

export function joinNames(names: string[], word = 'and') {
  return names.length < 2 ? (names[0] ?? '') : `${names.slice(0, -1).join(', ')} ${word} ${names.at(-1)}`
}

export const partUrl = (id: string) => `/parts?${new URLSearchParams({ selected: id })}`

/** Only web pages may be opened: a link could come from a KiCad file or a supplier. */
export const safeUrl = (url: string | null | undefined) => (url && /^https?:\/\//i.test(url) ? url : undefined)
