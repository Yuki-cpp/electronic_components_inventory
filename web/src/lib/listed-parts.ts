/** The parts of the list in their order, for the list itself and for going through them one by one. */
import { useEffect, useEffectEvent, useMemo } from 'react'

import { useStored } from './hooks'
import { isPlainKey } from './keys'
import { usePartList } from './queries'
import { sortParts, type Sort } from './sort'

/** Reads the filters and the open part from the address. */
export function useListedParts(parameters: URLSearchParams) {
  const query = useMemo(() => {
    const all = Object.fromEntries(parameters)
    delete all.selected
    // A tab of the page of a part.
    delete all.tab
    return all
  }, [parameters])
  const selected = parameters.get('selected') ?? ''
  const list = usePartList(query)
  const [sort, setSort] = useStored<Sort | null>('parts-sort', null)
  const columns = list.data?.columns
  const listed = list.data?.parts
  const parts = useMemo(() => sortParts(listed ?? [], columns ?? [], sort), [listed, columns, sort])
  const place = parts.findIndex((part) => part.id === selected)
  const previous = place > 0 ? parts[place - 1].id : undefined
  const next = place >= 0 ? parts[place + 1]?.id : undefined
  return { query, selected, list, parts, sort, setSort, place, previous, next }
}

interface StepKeys {
  isOn: boolean
  /** How many dialogs the page itself has open. */
  layers?: number
  previous?: string
  next?: string
  onStep: (id: string) => void
  onEscape?: () => void
}

/** The left and right arrow keys go through the parts. */
export function useStepKeys({ isOn, layers = 0, previous, next, onStep, onEscape }: StepKeys) {
  const onKey = useEffectEvent((event: KeyboardEvent) => {
    if (!isOn || !isPlainKey(event, layers)) return
    const id = event.key === 'ArrowLeft' ? previous : event.key === 'ArrowRight' ? next : undefined
    if (id) onStep(id)
    else if (event.key === 'Escape' && onEscape) onEscape()
    else return
    event.preventDefault()
  })
  useEffect(() => {
    const listen = (event: KeyboardEvent) => onKey(event)
    window.addEventListener('keydown', listen)
    return () => window.removeEventListener('keydown', listen)
  }, [])
}
