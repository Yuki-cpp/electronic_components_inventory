/** Adding parts to a project: from the inventory, by part number, or from a pasted list. */
import { useQuery } from '@tanstack/react-query'
import { ClipboardListIcon, FolderKanbanIcon, PlusIcon, SearchIcon } from 'lucide-react'
import { useId, useState } from 'react'
import { toast } from 'sonner'

import { BusyButton, Problem, Spinner, StockNumber } from '@/components/common'
import { ValueAndSpecs } from '@/components/part-marks'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select'
import { Textarea } from '@/components/ui/textarea'
import { request } from '@/lib/api'
import { useDebounced } from '@/lib/hooks'
import { MAX_PER_UNIT } from '@/lib/projects'
import { useChange, useProjects } from '@/lib/queries'
import { count } from '@/lib/text'
import type { PartList, ReadPart } from '@/lib/types'

const SHOWN = 8

interface NewLine {
  component_id?: string
  /** Another project. */
  module_id?: number
  part_number?: string
  description?: string
  note?: string
  quantity: number | string
}

export function useAddParts(project: number, onAdded?: () => void) {
  return useChange(
    (parts: NewLine[]) => request<{ message: string }>(`projects/${project}/parts`, { method: 'POST', body: { parts } }),
    {
      onSuccess: ({ message }) => {
        toast.success(message)
        onAdded?.()
      },
    },
  )
}

export function AddParts({ project }: { project: number }) {
  const quantityId = useId()
  const [text, setText] = useState('')
  const [quantity, setQuantity] = useState('1')
  const [isPasting, setIsPasting] = useState(false)
  const wanted = text.trim()
  const asked = useDebounced(wanted)
  const found = useQuery({
    queryKey: ['parts', { q: asked }],
    queryFn: ({ signal }) => request<PartList>('parts', { query: { q: asked }, signal }),
    enabled: !!asked,
    placeholderData: (old) => old,
  })
  const add = useAddParts(project, () => {
    setText('')
    setQuantity('1')
  })
  const projects = useProjects(!!wanted)
  const others = wanted
    ? (projects.data?.projects ?? []).filter(({ id, name }) => id !== project && name.toLowerCase().includes(wanted.toLowerCase()))
    : []
  const parts = wanted ? (found.data?.parts ?? []) : []
  const isKnown = parts.some(({ id }) => id.toLowerCase() === wanted.toLowerCase())
  const isSettled = asked === wanted && !found.isFetching
  return (
    <div className="space-y-3 rounded-lg border bg-muted/30 p-4">
      <div className="flex flex-wrap items-end gap-3">
        <div className="relative min-w-52 flex-1">
          <SearchIcon className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            type="search"
            aria-label="Find a part to add"
            placeholder="Add a part or project: 10k 0603, STM32…"
            autoComplete="off"
            className="bg-background pl-9 pointer-coarse:h-11"
            value={text}
            onChange={(event) => setText(event.target.value)}
          />
        </div>
        <div className="flex items-center gap-2 text-sm">
          <label htmlFor={quantityId}>Per unit</label>
          <Input
            id={quantityId}
            type="number"
            min={1}
            max={MAX_PER_UNIT}
            step={1}
            className="w-20 bg-background pointer-coarse:h-11"
            value={quantity}
            onChange={(event) => setQuantity(event.target.value)}
          />
        </div>
        <Button variant="outline" className="bg-background pointer-coarse:h-11" onClick={() => setIsPasting(true)}>
          <ClipboardListIcon /> Paste a list
        </Button>
      </div>
      {wanted && (
        <>
          <Problem error={found.error} />
          <ul aria-label="Parts to add" className="divide-y rounded-lg border bg-background">
            {others.slice(0, SHOWN).map(({ id, name, description }) => (
              <li key={id} className="flex items-center gap-3 px-3 py-2 text-sm">
                <span className="min-w-0 flex-1">
                  <span className="flex items-center gap-1.5 font-medium">
                    <FolderKanbanIcon className="size-4 shrink-0 text-primary" aria-hidden />
                    <span className="truncate">{name}</span>
                  </span>
                  <span className="block truncate text-xs text-muted-foreground">
                    {['Your project', description].filter(Boolean).join(' · ')}
                  </span>
                </span>
                <Button
                  size="sm"
                  variant="outline"
                  className="pointer-coarse:h-10"
                  aria-label={`Add the project ${name}`}
                  disabled={add.isPending}
                  onClick={() => add.mutate([{ module_id: id, quantity }])}
                >
                  <PlusIcon /> Add
                </Button>
              </li>
            ))}
            {parts.slice(0, SHOWN).map((part) => (
              <li key={part.id} className="flex items-center gap-3 px-3 py-2 text-sm">
                <span className="min-w-0 flex-1">
                  <span className="block truncate">
                    <ValueAndSpecs part={part} />
                  </span>
                  <span className="block truncate text-xs text-muted-foreground">
                    {part.id}
                    {part.location && ` · ${part.location}`}
                  </span>
                </span>
                <StockNumber quantity={part.quantity} isLow={part.is_low} minimum={part.minimum_quantity} />
                <Button
                  size="sm"
                  variant="outline"
                  className="pointer-coarse:h-10"
                  aria-label={`Add ${part.id} to the project`}
                  disabled={add.isPending}
                  onClick={() => add.mutate([{ component_id: part.id, quantity }])}
                >
                  <PlusIcon /> Add
                </Button>
              </li>
            ))}
            {parts.length > SHOWN && (
              <li className="px-3 py-2 text-xs text-muted-foreground">
                And {count(parts.length - SHOWN, 'more part', 'more parts')}. Type more to narrow it down.
              </li>
            )}
            {!isKnown && (
              <li className="flex items-center gap-3 px-3 py-2 text-sm">
                <span className="min-w-0 flex-1">
                  {isSettled ? (
                    <>
                      <span className="block font-medium wrap-anywhere">{wanted}</span>
                      <span className="block text-xs text-muted-foreground">As a part you do not own yet</span>
                    </>
                  ) : (
                    <Spinner label="Looking for parts" />
                  )}
                </span>
                {isSettled && (
                  <Button
                    size="sm"
                    variant="outline"
                    className="pointer-coarse:h-10"
                    aria-label={`Add ${wanted} as a part you do not own`}
                    disabled={add.isPending}
                    onClick={() => add.mutate([{ part_number: wanted, quantity }])}
                  >
                    <PlusIcon /> Add
                  </Button>
                )}
              </li>
            )}
          </ul>
        </>
      )}
      {isPasting && <PasteList project={project} onClose={() => setIsPasting(false)} />}
    </div>
  )
}

interface Row extends ReadPart {
  isOn: boolean
  /** The part it means, or nothing to add it as one that is not owned. */
  chosen: string
}

function PasteList({ project, onClose }: { project: number; onClose: () => void }) {
  const [text, setText] = useState('')
  const [rows, setRows] = useState<Row[] | null>(null)
  const read = useChange(
    () => request<{ parts: ReadPart[] }>('projects/read-list', { method: 'POST', body: { text } }),
    {
      quiet: true,
      onSuccess: ({ parts }) => setRows(parts.map((part) => ({ ...part, isOn: true, chosen: part.matches[0]?.id ?? '' }))),
    },
  )
  const add = useAddParts(project, onClose)
  const change = (index: number, changes: Partial<Row>) =>
    setRows(rows!.map((row, at) => (at === index ? { ...row, ...changes } : row)))
  const chosen = rows?.filter(({ isOn }) => isOn) ?? []
  return (
    <Dialog open onOpenChange={(isOpen) => !isOpen && onClose()}>
      <DialogContent
        className="max-h-[90svh] overflow-y-auto sm:max-w-3xl"
        onInteractOutside={(event) => event.preventDefault()}
      >
        <DialogHeader>
          <DialogTitle>Paste a parts list</DialogTitle>
          <DialogDescription>
            {rows
              ? 'Check what was found. Parts that you do not own are added by their number.'
              : 'One part on each line, such as “4x 10k 0603”, or rows copied from a spreadsheet or CSV file. With a header row, the columns are recognized.'}
          </DialogDescription>
        </DialogHeader>
        {!rows ? (
          <form
            className="space-y-4"
            onSubmit={(event) => {
              event.preventDefault()
              read.mutate()
            }}
          >
            <Problem error={read.error} />
            <Textarea
              aria-label="Parts list"
              required
              // Long lists scroll, so that the buttons stay in view.
              className="max-h-[50svh] min-h-48 font-mono text-sm"
              placeholder={'4x 10k 0603\n2 100nF 0402\nSTM32F103C8T6'}
              value={text}
              onChange={(event) => setText(event.target.value)}
            />
            <DialogFooter>
              <Button type="button" variant="outline" onClick={onClose}>
                Cancel
              </Button>
              <BusyButton type="submit" busy={read.isPending}>
                Read the list
              </BusyButton>
            </DialogFooter>
          </form>
        ) : (
          <form
            className="min-w-0 space-y-4"
            onSubmit={(event) => {
              event.preventDefault()
              add.mutate(
                chosen.map(({ chosen: component_id, part_number, description, note, quantity }) => ({
                  ...(component_id ? { component_id } : { part_number, description }),
                  note: note.slice(0, 200),
                  quantity,
                })),
              )
            }}
          >
            <ul aria-label="Parts found in the list" className="divide-y rounded-lg border">
              {rows.map((row, index) => (
                <li key={index} className="grid grid-cols-[auto_1fr_5rem] items-center gap-x-3 gap-y-2 p-3 text-sm sm:grid-cols-[auto_1fr_1.4fr_5rem]">
                  <input
                    type="checkbox"
                    className="size-4 accent-primary"
                    aria-label={`Add ${row.part_number}`}
                    checked={row.isOn}
                    onChange={(event) => change(index, { isOn: event.target.checked })}
                  />
                  <span className="min-w-0">
                    <span className="block font-medium wrap-anywhere">{row.part_number}</span>
                    {(row.note || row.description) && (
                      <span className="block text-xs text-muted-foreground wrap-anywhere">
                        {[row.note, row.description].filter(Boolean).join(' · ')}
                      </span>
                    )}
                  </span>
                  <span className="col-span-2 col-start-2 row-start-2 min-w-0 sm:col-span-1 sm:col-start-3 sm:row-start-1">
                    {row.matches.length ? (
                      <>
                        <NativeSelect
                          size="sm"
                          aria-label={`Part for ${row.part_number}`}
                          disabled={!row.isOn}
                          value={row.chosen}
                          onChange={(event) => change(index, { chosen: event.target.value })}
                        >
                          {row.matches.map(({ id, quantity }) => (
                            <NativeSelectOption key={id} value={id}>
                              {id} ({quantity.toLocaleString('en-US')} in stock)
                            </NativeSelectOption>
                          ))}
                          <NativeSelectOption value="">Not in my inventory</NativeSelectOption>
                        </NativeSelect>
                        {!row.is_exact && row.chosen && (
                          <span className="mt-1 block text-xs text-warning">
                            {row.matches.length > 1 ? 'Several parts match, so check it.' : 'Found by search, so check it.'}
                          </span>
                        )}
                      </>
                    ) : (
                      <span className="text-muted-foreground">Not in your inventory</span>
                    )}
                  </span>
                  <Input
                    type="number"
                    min={1}
                    max={MAX_PER_UNIT}
                    step={1}
                    required
                    className="col-start-3 row-start-1 h-8 sm:col-start-4"
                    aria-label={`Quantity of ${row.part_number}`}
                    disabled={!row.isOn}
                    value={Number.isNaN(row.quantity) ? '' : row.quantity}
                    onChange={(event) => change(index, { quantity: event.target.valueAsNumber })}
                  />
                </li>
              ))}
            </ul>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setRows(null)}>
                Back to the text
              </Button>
              <BusyButton type="submit" busy={add.isPending} disabled={!chosen.length}>
                Add {count(chosen.length, 'part')}
              </BusyButton>
            </DialogFooter>
          </form>
        )}
      </DialogContent>
    </Dialog>
  )
}
