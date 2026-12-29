import { useQueryClient } from '@tanstack/react-query'
import {
  ChevronDownIcon,
  ChevronLeftIcon,
  ChevronRightIcon,
  ColumnsIcon,
  CopyIcon,
  EllipsisIcon,
  FileTextIcon,
  MapPinIcon,
  MinusIcon,
  PencilIcon,
  PlusIcon,
  Trash2Icon,
  TruckIcon,
  Undo2Icon,
  XIcon,
} from 'lucide-react'
import { useId, useState, type FormEvent, type ReactNode } from 'react'
import { Link, useLocation } from 'react-router'
import { toast } from 'sonner'

import { BusyButton, ConfirmDialog, LoadingRows, OutLink, Problem } from '@/components/common'
import { FindButton } from '@/components/find-button'
import { PartDataSections } from '@/components/part-data'
import { DatasheetSection, KicadSection, useFiles } from '@/components/part-files'
import { ListTick } from '@/components/part-marks'
import { StatusBadge } from '@/components/project-marks'
import { showDelta, showTime, StockHistory, useUndo } from '@/components/stock-history'
import { Substitutes } from '@/components/substitutes'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Input } from '@/components/ui/input'
import { apiUrl, request } from '@/lib/api'
import { useStored } from '@/lib/hooks'
import { useApp, useChange, usePart, useRestore } from '@/lib/queries'
import { compareUrl, safeUrl } from '@/lib/text'
import type { Part, PartDetails as Loaded, PartProject, StockChange, Substitute } from '@/lib/types'

interface Steps {
  /** The parts before and after this one in the list. */
  previous?: string
  next?: string
  onStep: (id: string) => void
}

export function PartDetails({ id, onClose, previous, next, onStep }: { id: string; onClose: () => void } & Steps) {
  const { data, error } = usePart(id)
  return (
    <div className="flex flex-col gap-6 p-4 pb-10 sm:p-6">
      <div className="-mb-3 flex items-center justify-between gap-2">
        {data ? <Badge variant="secondary">{data.part.component_type}</Badge> : <span />}
        <div className="-mr-2 flex">
          <Button
            variant="ghost"
            size="icon"
            className="pointer-coarse:size-11"
            title="Previous part (←)"
            aria-label="Previous part"
            disabled={!previous}
            onClick={() => previous && onStep(previous)}
          >
            <ChevronLeftIcon />
          </Button>
          <Button
            variant="ghost"
            size="icon"
            className="pointer-coarse:size-11"
            title="Next part (→)"
            aria-label="Next part"
            disabled={!next}
            onClick={() => next && onStep(next)}
          >
            <ChevronRightIcon />
          </Button>
          <Button variant="ghost" size="icon" className="pointer-coarse:size-11" aria-label="Close the details" onClick={onClose}>
            <XIcon />
          </Button>
        </div>
      </div>
      {data ? <Details key={id} part={data.part} changes={data.changes} substitutes={data.substitutes} projects={data.projects} onClose={onClose} /> : error ? <Problem error={error} /> : <LoadingRows label="Loading the part" />}
    </div>
  )
}

interface DetailsProps {
  part: Part
  changes: StockChange[]
  substitutes: Substitute[]
  projects: PartProject[]
  onClose: () => void
}

function Details({ part, changes, substitutes, projects, onClose }: DetailsProps) {
  const { pathname, search } = useLocation()
  const files = useFiles(part)
  const ids = { refill: useId(), library: useId() }
  return (
    <>
      <div className="space-y-1">
        <h2 className="text-lg font-semibold wrap-anywhere">{part.id}</h2>
        <p className="text-sm text-muted-foreground wrap-anywhere">{part.description}</p>
      </div>
      <Stock part={part} last={changes[0]} />
      <Substitutes id={part.id} parts={substitutes} />
      <div className="flex flex-wrap gap-2">
        <Button asChild variant="outline" size="sm" className="pointer-coarse:h-10">
          <Link to={`/parts/edit?${new URLSearchParams({ id: part.id })}`} state={{ back: pathname + search }}>
            <PencilIcon /> Edit part
          </Link>
        </Button>
        <OpenDatasheet part={part} />
        <MoreActions part={part} onDeleted={onClose} />
      </div>
      <div className="space-y-3 text-sm">
        <label htmlFor={ids.refill} className="flex items-center gap-2">
          <ListTick id={ids.refill} part={part} list="refill" /> On the refill list
        </label>
        <label htmlFor={ids.library} className="flex items-center gap-2">
          <ListTick id={ids.library} part={part} list="library" /> In the KiCad library
        </label>
      </div>
      <div className="divide-y border-y">
        <Section title="Specifications">
          <Definitions
            rows={[
              ['Category', part.category_text || '—'],
              ...part.specs,
            ]}
          />
        </Section>
        {(part.component_type === 'LEDs' || part.component_type === 'Others') && <PartDataSections part={part} />}
        <DatasheetSection part={part} files={files} />
        <KicadSection part={part} files={files} />
        <Section title="Custom fields">
          {part.custom_fields.length ? (
            <Definitions rows={part.custom_fields.map((field) => [field.name, field.value])} />
          ) : (
            <p className="text-sm text-muted-foreground">None.</p>
          )}
        </Section>
        {projects.length > 0 && (
          <Section title="Projects">
            <ul className="space-y-2 text-sm">
              {projects.map(({ id, name, status, quantity }) => (
                <li key={id} className="flex items-center justify-between gap-3">
                  <Link to={`/projects/${id}`} className="min-w-0 font-medium underline-offset-4 wrap-anywhere hover:underline">
                    {name}
                  </Link>
                  <span className="flex shrink-0 items-center gap-2 text-muted-foreground">
                    {quantity.toLocaleString('en-US')} per unit <StatusBadge status={status} />
                  </span>
                </li>
              ))}
            </ul>
          </Section>
        )}
        <Section title="Stock history">
          <StockHistory id={part.id} changes={changes} />
        </Section>
      </div>
    </>
  )
}

/** Folds down to its title. A folded section stays folded for every part, and nothing in it is loaded. */
export function Section({ title, children }: { title: string; children: ReactNode }) {
  const [isOpen, setIsOpen] = useStored(`section-open-${title}`, true)
  return (
    <Collapsible asChild open={isOpen} onOpenChange={setIsOpen}>
      <section aria-label={title}>
        <h3 className="text-sm font-semibold">
          <CollapsibleTrigger className="group flex min-h-11 w-full items-center justify-between gap-2 rounded text-left outline-none hover:text-muted-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50">
            {title}
            <ChevronDownIcon
              className="size-4 shrink-0 text-muted-foreground transition-transform group-data-[state=closed]:-rotate-90 motion-reduce:transition-none"
              aria-hidden
            />
          </CollapsibleTrigger>
        </h3>
        <CollapsibleContent className="space-y-3 pt-2 pb-6">{children}</CollapsibleContent>
      </section>
    </Collapsible>
  )
}

export function Definitions({ rows }: { rows: [string, ReactNode][] }) {
  return (
    <dl className="grid gap-y-2 text-sm">
      {rows.map(([label, value], index) => (
        <div key={index} className="grid grid-cols-[minmax(7rem,2fr)_3fr] gap-3">
          <dt className="text-muted-foreground wrap-anywhere">{label}</dt>
          <dd className="wrap-anywhere">
            {typeof value === 'string' && safeUrl(value) ? <OutLink href={value}>{value}</OutLink> : value}
          </dd>
        </div>
      ))}
    </dl>
  )
}

function OpenDatasheet({ part }: { part: Part }) {
  const url = part.has_datasheet ? apiUrl('part/datasheet', { id: part.id }) : safeUrl(part.datasheet_url)
  if (!url) return null
  return (
    <Button asChild variant="outline" size="sm" className="pointer-coarse:h-10">
      <a href={url} target="_blank" rel="noopener noreferrer">
        <FileTextIcon /> Datasheet
      </a>
    </Button>
  )
}

function OnOrder({ part }: { part: Part }) {
  const { suppliers } = useApp()
  const forget = useChange(() => request<{ message: string }>('part/order', { method: 'DELETE', query: { id: part.id } }), {
    onSuccess: ({ message }) => void toast.success(message),
  })
  if (!part.on_order) return null
  const { quantity, supplier, ordered_at } = part.on_order
  return (
    <div className="flex items-center gap-2 text-sm">
      <TruckIcon className="size-4 shrink-0 text-success" aria-hidden />
      <p className="min-w-0 flex-1">
        {quantity.toLocaleString('en-US')} on order at {suppliers.find(({ key }) => key === supplier)?.name ?? supplier}
        <span className="block text-xs text-muted-foreground">
          Since {showTime(ordered_at)}, until you import the order
        </span>
      </p>
      <BusyButton variant="ghost" size="sm" className="pointer-coarse:h-10" busy={forget.isPending} onClick={() => forget.mutate()}>
        Remove mark
      </BusyButton>
    </div>
  )
}

function LastChange({ id, change }: { id: string; change?: StockChange }) {
  const undo = useUndo(id)
  if (!change?.can_undo) return null
  return (
    <div className="flex items-center justify-between gap-2 text-xs text-muted-foreground">
      <p className="min-w-0 truncate">
        Last change: <b className="font-semibold text-foreground">{showDelta(change.delta)}</b>
        {change.note && `, ${change.note}`}
        <span className="block">{showTime(change.changed_at)}</span>
      </p>
      <BusyButton
        variant="ghost"
        size="sm"
        className="pointer-coarse:h-10"
        aria-label="Undo the last change"
        busy={undo.isPending}
        onClick={() => undo.mutate(change.id)}
      >
        <Undo2Icon /> Undo
      </BusyButton>
    </div>
  )
}

function Stock({ part, last }: { part: Part; last?: StockChange }) {
  const client = useQueryClient()
  const amountId = useId()
  const noteId = useId()
  const [amount, setAmount] = useState('1')
  const [note, setNote] = useState('')
  const change = useChange(
    ({ delta, isStep }: { delta: number; isStep?: boolean }) =>
      request<{ quantity: number }>('part/stock', {
        method: 'POST',
        query: { id: part.id },
        body: { delta, note, ...(isStep && { is_step: 'True' }) },
      }),
    {
      // The new number is shown at once, before everything else is loaded again.
      onSuccess: ({ quantity }) =>
        client.setQueryData<Loaded>(['part', part.id], (old) => old && { ...old, part: { ...old.part, quantity } }),
    },
  )
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const isRemoval = ((event.nativeEvent as SubmitEvent).submitter as HTMLButtonElement | null)?.value === 'remove'
    change.mutate({ delta: Number(amount) * (isRemoval ? -1 : 1) })
  }
  const isEmpty = part.quantity === 0
  return (
    <section aria-label="Stock" className="space-y-4 rounded-xl border bg-muted/30 p-4">
      <div className="flex min-h-8 items-center justify-between gap-3">
        <p className={part.location ? 'flex min-w-0 items-center gap-2 text-lg font-semibold' : 'text-sm text-muted-foreground'}>
          {part.location && <MapPinIcon className="size-5 shrink-0 text-primary" aria-hidden />}
          <span className="sr-only">Storage location: </span>
          <span className="wrap-anywhere">{part.location || 'No storage location'}</span>
        </p>
        {part.location && <FindButton id={part.id} location={part.location} />}
      </div>
      <OnOrder part={part} />
      <div className="flex items-center justify-between gap-4">
        <Button
          variant="outline"
          size="icon"
          className="size-12 bg-background"
          aria-label="Remove one piece"
          disabled={isEmpty || change.isPending}
          onClick={() => change.mutate({ delta: -1, isStep: true })}
        >
          <MinusIcon />
        </Button>
        <div className="text-center">
          <p
            role="status"
            aria-label="In stock"
            className={`text-3xl font-semibold tabular-nums ${isEmpty ? 'text-destructive' : part.is_low ? 'text-warning' : ''}`}
          >
            {part.quantity.toLocaleString('en-US')}
          </p>
          <p className="text-xs text-muted-foreground">
            in stock{part.minimum_quantity ? `, ${part.is_low ? 'below the minimum of' : 'minimum'} ${part.minimum_quantity}` : ''}
          </p>
        </div>
        <Button
          variant="outline"
          size="icon"
          className="size-12 bg-background"
          aria-label="Add one piece"
          disabled={change.isPending}
          onClick={() => change.mutate({ delta: 1, isStep: true })}
        >
          <PlusIcon />
        </Button>
      </div>
      <form onSubmit={submit} className="flex items-end gap-2">
        <div className="min-w-0 flex-1 space-y-1.5">
          <label htmlFor={amountId} className="text-xs font-medium">
            Number of pieces
          </label>
          <Input
            id={amountId}
            type="number"
            min={1}
            step={1}
            required
            className="bg-background pointer-coarse:h-11"
            value={amount}
            onChange={(event) => setAmount(event.target.value)}
          />
        </div>
        <BusyButton
          type="submit"
          value="remove"
          variant="outline"
          className="pointer-coarse:h-11"
          busy={change.isPending}
          disabled={isEmpty}
        >
          Remove
        </BusyButton>
        <BusyButton type="submit" value="add" className="pointer-coarse:h-11" busy={change.isPending}>
          Add
        </BusyButton>
      </form>
      <div className="space-y-1.5">
        <label htmlFor={noteId} className="text-xs font-medium">
          Note <span className="font-normal text-muted-foreground">optional</span>
        </label>
        <Input
          id={noteId}
          autoComplete="off"
          maxLength={200}
          placeholder="Such as the project it is for"
          className="bg-background pointer-coarse:h-11"
          value={note}
          onChange={(event) => setNote(event.target.value)}
        />
      </div>
      <LastChange id={part.id} change={last} />
    </section>
  )
}

/** What is needed less often. Delete is not right beside Edit. */
function MoreActions({ part, onDeleted }: { part: Part; onDeleted: () => void }) {
  const { pathname, search } = useLocation()
  const [isAsking, setIsAsking] = useState(false)
  const restore = useRestore()
  const remove = useChange(
    () => request<{ message: string; deleted: number[] }>('part', { method: 'DELETE', query: { id: part.id } }),
    {
      onSuccess: ({ message, deleted }) => {
        toast.success(message, { duration: 15_000, action: { label: 'Undo', onClick: () => restore.mutate(deleted) } })
        onDeleted()
      },
      gone: () => ['part', part.id],
    },
  )
  return (
    <>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button variant="outline" size="sm" className="pointer-coarse:h-10 pointer-coarse:w-11" aria-label="More actions">
            <EllipsisIcon />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end">
          <DropdownMenuItem asChild className="pointer-coarse:py-3">
            <Link to={`/parts/new?${new URLSearchParams({ copy: part.id })}`} state={{ back: pathname + search }}>
              <CopyIcon /> Copy this part
            </Link>
          </DropdownMenuItem>
          <DropdownMenuItem asChild className="pointer-coarse:py-3">
            <Link to={compareUrl([part.id])}>
              <ColumnsIcon /> Compare with others
            </Link>
          </DropdownMenuItem>
          <DropdownMenuItem variant="destructive" className="pointer-coarse:py-3" onSelect={() => setIsAsking(true)}>
            <Trash2Icon /> Delete part
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
      <ConfirmDialog
        open={isAsking}
        title={`Delete ${part.id}?`}
        text="This removes the part with its stock and files. You can bring it back with Undo, or later from Settings."
        action="Delete part"
        busy={remove.isPending}
        onConfirm={() => remove.mutate()}
        onClose={() => setIsAsking(false)}
      />
    </>
  )
}
