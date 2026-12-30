/** Adding parts to a project: chosen from the inventory, by part number, or from a pasted list. */
import { CheckIcon, ClipboardListIcon, FolderKanbanIcon, PlusIcon, SearchIcon, XIcon } from 'lucide-react'
import { useState, type ReactNode } from 'react'

import { BusyButton, Problem, Segmented, Spinner, StockNumber } from '@/components/common'
import { CompanionOffer, useAddParts, type Offer } from '@/components/companion-offer'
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
import type { NewLine } from '@/lib/companions'
import { useDebounced } from '@/lib/hooks'
import { MAX_PER_UNIT } from '@/lib/projects'
import { useApp, useChange, usePartList, useProject, useProjects } from '@/lib/queries'
import { count } from '@/lib/text'
import type { ReadPart } from '@/lib/types'

const SHOWN = 100
const PROJECTS = 'projects'

/** The buttons to add parts. What the new parts need around them is offered right after. */
export function AddParts({ project }: { project: number }) {
  const [open, setOpen] = useState<'choose' | 'paste' | Offer | null>(null)
  return (
    <div className="flex flex-wrap gap-2">
      <Button className="pointer-coarse:h-11" onClick={() => setOpen('choose')}>
        <PlusIcon /> Add parts
      </Button>
      <Button variant="outline" className="pointer-coarse:h-11" onClick={() => setOpen('paste')}>
        <ClipboardListIcon /> Paste a list
      </Button>
      {open === 'choose' && <ChooseParts project={project} onClose={() => setOpen(null)} onDone={setOpen} />}
      {open === 'paste' && <PasteList project={project} onClose={() => setOpen(null)} onDone={setOpen} />}
      {open && typeof open === 'object' && <CompanionOffer offer={open} onClose={() => setOpen(null)} />}
    </div>
  )
}

/** What is chosen, but not added yet. */
interface Chosen {
  key: string
  name: string
  text: string
  line: Omit<NewLine, 'quantity'>
  quantity: number
}

type Choice = Omit<Chosen, 'quantity'>

function ChooseParts({ project, onClose, onDone }: { project: number; onClose: () => void; onDone: (offer: Offer | null) => void }) {
  const { component_types } = useApp()
  const [text, setText] = useState('')
  const [type, setType] = useState('')
  const [chosen, setChosen] = useState<Chosen[]>([])
  const wanted = text.trim()
  const asked = useDebounced(wanted)
  const isProjects = type === PROJECTS
  const { data, error, isFetching } = usePartList({ ...(asked && { q: asked }), ...(type && !isProjects && { component_type: type }) })
  const all = useProjects()
  const { data: here } = useProject(String(project), 1)
  const add = useAddParts({ onDone })
  const others =
    wanted || isProjects
      ? (all.data?.projects ?? []).filter(({ id, name }) => id !== project && name.toLowerCase().includes(wanted.toLowerCase()))
      : []
  const parts = isProjects ? [] : (data?.parts ?? [])
  const isKnown = parts.some(({ id }) => id.toLowerCase() === wanted.toLowerCase())
  const isSettled = asked === wanted && !isFetching
  const used = new Map(here?.lines.map((line) => [line.component?.id ?? `project ${line.module?.id}`, line.quantity]))

  /** Another one of it, if it is chosen already. */
  const choose = (choice: Choice) =>
    setChosen((old) =>
      old.some(({ key }) => key === choice.key)
        ? old.map((one) => (one.key === choice.key ? { ...one, quantity: Math.min(one.quantity + 1, MAX_PER_UNIT) } : one))
        : [...old, { ...choice, quantity: 1 }],
    )
  const options: { choice: Choice; body: ReactNode; label: string; stock?: ReactNode; inUse?: number }[] = [
    ...others.map(({ id, name, description }) => ({
      choice: { key: `project ${id}`, name, text: 'Your project', line: { module_id: id } },
      label: `Choose the project ${name}`,
      inUse: used.get(`project ${id}`),
      body: (
        <>
          <span className="flex items-center gap-1.5 font-medium">
            <FolderKanbanIcon className="size-4 shrink-0 text-primary" aria-hidden /> <span className="truncate">{name}</span>
          </span>
          <span className="block truncate text-xs text-muted-foreground">{['Your project', description].filter(Boolean).join(' · ')}</span>
        </>
      ),
    })),
    ...parts.slice(0, SHOWN).map((part) => ({
      choice: { key: part.id, name: part.id, text: part.description, line: { component_id: part.id } },
      label: `Choose ${part.id}`,
      inUse: used.get(part.id),
      stock: <StockNumber quantity={part.quantity} isLow={part.is_low} minimum={part.minimum_quantity} />,
      body: (
        <>
          <span className="block truncate">
            <ValueAndSpecs part={part} />
          </span>
          <span className="block truncate text-xs text-muted-foreground">
            {part.id}
            {part.location && ` · ${part.location}`}
          </span>
        </>
      ),
    })),
    ...(wanted && !isProjects && isSettled && !isKnown
      ? [
          {
            choice: { key: `buy ${wanted.toLowerCase()}`, name: wanted, text: 'Not in your inventory', line: { part_number: wanted } },
            label: `Choose ${wanted} as a part you do not own`,
            body: (
              <>
                <span className="block font-medium wrap-anywhere">{wanted}</span>
                <span className="block text-xs text-muted-foreground">As a part you do not own yet</span>
              </>
            ),
          },
        ]
      : []),
  ]
  return (
    <Dialog open onOpenChange={(isOpen) => !isOpen && onClose()}>
      <DialogContent
        className="flex h-[min(46rem,92svh)] flex-col gap-3 sm:max-w-4xl"
        onInteractOutside={(event) => event.preventDefault()}
      >
        <DialogHeader>
          <DialogTitle>Add parts</DialogTitle>
          <DialogDescription>Choose as many as you like, then add them together. Enter chooses the first one of the list.</DialogDescription>
        </DialogHeader>
        <div className="relative">
          <SearchIcon className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            type="search"
            autoFocus
            aria-label="Find a part to add"
            placeholder="10k 0603, STM32, a location or one of your projects…"
            autoComplete="off"
            className="pl-9 pointer-coarse:h-11"
            value={text}
            onChange={(event) => setText(event.target.value)}
            onKeyDown={(event) => {
              if (event.key !== 'Enter') return
              event.preventDefault()
              // What is shown must belong to what was typed.
              if (!isSettled || !options.length) return
              choose(options[0].choice)
              event.currentTarget.select()
            }}
          />
        </div>
        <Segmented
          label="Kind of part"
          value={type}
          options={[
            { value: '', label: 'All' },
            ...component_types.map((name) => ({ value: name, label: name })),
            { value: PROJECTS, label: 'My projects' },
          ]}
          onChange={setType}
        />
        <Problem error={error} />
        <div className="grid min-h-0 flex-1 grid-rows-[minmax(0,1fr)_auto] gap-3 md:grid-cols-[minmax(0,1fr)_18rem] md:grid-rows-1">
          <ul aria-label="Parts to choose from" aria-busy={!isSettled} className="min-h-0 divide-y overflow-y-auto rounded-lg border">
            {options.map(({ choice, body, label, stock, inUse }) => {
              const picked = chosen.find(({ key }) => key === choice.key)
              return (
                <li key={choice.key}>
                  <button
                    type="button"
                    aria-label={label}
                    className="flex w-full items-center gap-3 px-3 py-2 text-left text-sm outline-none hover:bg-muted/60 focus-visible:bg-muted pointer-coarse:py-3"
                    onClick={() => choose(choice)}
                  >
                    <span className="min-w-0 flex-1">
                      {body}
                      {inUse && <span className="block text-xs text-primary">{inUse.toLocaleString('en-US')} in the project already</span>}
                    </span>
                    {stock}
                    <span
                      className={
                        picked
                          ? 'flex h-7 min-w-7 items-center justify-center gap-1 rounded-md bg-primary px-1.5 text-xs font-medium text-primary-foreground'
                          : 'flex size-7 items-center justify-center rounded-md border text-muted-foreground'
                      }
                    >
                      {picked ? (
                        <>
                          <CheckIcon className="size-3.5" aria-hidden /> {picked.quantity}
                        </>
                      ) : (
                        <PlusIcon className="size-4" aria-hidden />
                      )}
                    </span>
                  </button>
                </li>
              )
            })}
            {parts.length > SHOWN && (
              <li className="px-3 py-2 text-xs text-muted-foreground">
                And {count(parts.length - SHOWN, 'more part', 'more parts')}. Type more to narrow it down.
              </li>
            )}
            {!options.length && (
              <li className="grid place-items-center px-3 py-8 text-sm text-muted-foreground">
                {isSettled ? (isProjects ? 'No other projects found.' : 'No parts found.') : <Spinner label="Looking for parts" />}
              </li>
            )}
          </ul>
          <section aria-label="Chosen parts" className="flex max-h-44 min-h-0 flex-col rounded-lg border bg-muted/30 md:max-h-none">
            <h3 className="flex justify-between gap-2 px-3 pt-2.5 pb-2 text-sm font-semibold">
              Chosen {chosen.length > 0 && <span className="font-normal text-muted-foreground">for one unit</span>}
            </h3>
            {chosen.length ? (
              <ul className="min-h-0 divide-y overflow-y-auto border-t">
                {chosen.map(({ key, name, text: about, quantity }) => (
                  <li key={key} className="flex items-center gap-2 px-3 py-2 text-sm">
                    <span className="min-w-0 flex-1" title={about}>
                      <span className="block truncate font-medium">{name}</span>
                      <span className="block truncate text-xs text-muted-foreground">{about}</span>
                    </span>
                    <Input
                      type="number"
                      min={1}
                      max={MAX_PER_UNIT}
                      step={1}
                      className="h-8 w-16 bg-background px-2 pointer-coarse:h-10"
                      aria-label={`How many of ${name}`}
                      value={Number.isNaN(quantity) ? '' : quantity}
                      onChange={(event) => {
                        const next = event.target.valueAsNumber
                        setChosen(chosen.map((one) => (one.key === key ? { ...one, quantity: next } : one)))
                      }}
                    />
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon-sm"
                      className="-mr-1.5 pointer-coarse:size-10"
                      aria-label={`Leave out ${name}`}
                      onClick={() => setChosen(chosen.filter((one) => one.key !== key))}
                    >
                      <XIcon />
                    </Button>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="px-3 pb-3 text-sm text-muted-foreground">Nothing yet. Click a part to choose it, and again for one more.</p>
            )}
          </section>
        </div>
        <DialogFooter>
          <Button type="button" variant="outline" className="pointer-coarse:h-11" onClick={onClose}>
            Cancel
          </Button>
          <BusyButton
            type="button"
            className="pointer-coarse:h-11"
            busy={add.isPending}
            disabled={!chosen.length || chosen.some(({ quantity }) => !Number.isInteger(quantity) || quantity < 1 || quantity > MAX_PER_UNIT)}
            onClick={() => add.mutate({ project, parts: chosen.map(({ line, quantity }) => ({ ...line, quantity })) })}
          >
            {chosen.length ? `Add ${count(chosen.length, 'part')} to the project` : 'Add to the project'}
          </BusyButton>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

interface Row extends ReadPart {
  isOn: boolean
  /** The part it means, or nothing to add it as one that is not owned. */
  chosen: string
}

function PasteList({ project, onClose, onDone }: { project: number; onClose: () => void; onDone: (offer: Offer | null) => void }) {
  const [text, setText] = useState('')
  const [rows, setRows] = useState<Row[] | null>(null)
  const read = useChange(
    () => request<{ parts: ReadPart[] }>('projects/read-list', { method: 'POST', body: { text } }),
    {
      quiet: true,
      onSuccess: ({ parts }) => setRows(parts.map((part) => ({ ...part, isOn: true, chosen: part.matches[0]?.id ?? '' }))),
    },
  )
  const add = useAddParts({ onDone })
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
              add.mutate({
                project,
                parts: chosen.map(({ chosen: component_id, part_number, description, note, quantity }) => ({
                  ...(component_id ? { component_id } : { part_number, description }),
                  note: note.slice(0, 200),
                  quantity,
                })),
              })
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
