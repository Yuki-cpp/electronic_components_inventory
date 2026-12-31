import { useQueryClient } from '@tanstack/react-query'
import {
  ChevronLeftIcon,
  ChevronRightIcon,
  ColumnsIcon,
  CopyIcon,
  EllipsisIcon,
  DownloadIcon,
  FileDownIcon,
  FileTextIcon,
  MapPinIcon,
  MinusIcon,
  PlusIcon,
  Trash2Icon,
  TruckIcon,
  Undo2Icon,
  XIcon,
} from 'lucide-react'
import { cn } from 'cn'
import { lazy, Suspense, useId, useState, type FormEvent, type ReactNode } from 'react'
import { Link, useLocation } from 'react-router'
import { toast } from 'sonner'

import { BusyButton, ConfirmDialog, LoadingRows, Problem } from '@/components/common'
import { FindButton } from '@/components/find-button'
import { DatasheetDrop, UploadDatasheet, useDatasheetFetch, useFetchFiles } from '@/components/part-files'
import { ListTick } from '@/components/part-marks'
import { showDelta, showTime, useUndo } from '@/components/stock-history'
import { Badge } from '@/components/ui/badge'
import { FavoriteButton, MarkIcons } from '@/components/part-tags'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Input } from '@/components/ui/input'
import { apiUrl, request } from '@/lib/api'
import { summarize } from '@/lib/cad-sites'
import { useApp, useChange, usePart, useRestore } from '@/lib/queries'
import { compareUrl, detailsUrl, safeUrl } from '@/lib/text'
import type { Part, PartDetails as Loaded, StockChange } from '@/lib/types'

// Loaded apart, so that opening a part does not wait for it.
const DrawingPreview = lazy(() => import('./previews/drawing-preview'))

interface Steps {
  /** The parts before and after this one in the list. */
  previous?: string
  next?: string
  onStep: (id: string) => void
}

export function StepButtons({ previous, next, onStep }: Steps) {
  return (
    <>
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
    </>
  )
}

/** The panel beside the list, with what is needed most. The rest is on the page of the part. */
export function PartDetails({ id, onClose, ...steps }: { id: string; onClose: () => void } & Steps) {
  const { data, error } = usePart(id)
  return (
    <div className="flex flex-col gap-5 p-4 pb-10 sm:p-6">
      <div className="-mb-2 flex items-center justify-between gap-2">
        {data ? <Badge variant="secondary">{data.part.component_type}</Badge> : <span />}
        <div className="-mr-2 flex">
          <StepButtons {...steps} />
          <Button variant="ghost" size="icon" className="pointer-coarse:size-11" aria-label="Close the details" onClick={onClose}>
            <XIcon />
          </Button>
        </div>
      </div>
      {data ? <Summary key={id} part={data.part} last={data.changes[0]} photo={data.files?.find(({ is_photo }) => is_photo)?.id} /> : error ? <Problem error={error} /> : <LoadingRows label="Loading the part" />}
    </div>
  )
}

function Summary({ part, last, photo }: { part: Part; last?: StockChange; photo?: number }) {
  const { search } = useLocation()
  const used = part.cad_sources.find((source) => source.is_used)
  return (
    <DatasheetDrop part={part} className="flex flex-col gap-5">
      <div className="space-y-1">
        <div className="flex items-start gap-1">
          <h2 className="min-w-0 flex-1 text-lg font-semibold wrap-anywhere">{part.id}</h2>
          <FavoriteButton part={part} className="-mt-0.5" />
        </div>
        <p className="text-sm text-muted-foreground wrap-anywhere">{part.description}</p>
        <MarkIcons part={part} />
      </div>
      {photo !== undefined && (
        <img src={apiUrl(`part/attachments/${photo}`, { id: part.id })} alt={`Photo of ${part.id}`} className="max-h-40 w-fit rounded-lg border object-contain" />
      )}
      {part.specs.length > 0 && <MainValues specs={part.specs} />}
      <div className="flex flex-wrap gap-2">
        <Button asChild size="sm" className="pointer-coarse:h-10">
          <Link to={detailsUrl(part.id, search)}>
            Details
          </Link>
        </Button>
        <DatasheetButton part={part} />
        {!part.has_datasheet && <UploadDatasheet part={part} label="Upload datasheet" />}
        {!part.cad.footprint && <GetFootprint part={part} />}
      </div>
      <Stock part={part} last={last} />
      {part.cad.symbol && (
        <section aria-label="Symbol" className="space-y-2">
          <h3 className="text-sm font-semibold">Symbol</h3>
          {/* Starts over with another source, whose symbol is another one. */}
          <div key={used?.name} className="h-56 overflow-hidden rounded-lg border">
            <Suspense>
              <DrawingPreview part={part} kind="symbol" />
            </Suspense>
          </div>
        </section>
      )}
    </DatasheetDrop>
  )
}

export function MainValues({ specs }: { specs: Part['specs'] }) {
  return (
    <dl aria-label="Main values" className="grid grid-cols-[repeat(auto-fill,minmax(8rem,1fr))] gap-x-4 gap-y-3">
      {specs.map(([label, value]) => (
        <div key={label} className="min-w-0">
          <dt className="text-xs text-muted-foreground">{label}</dt>
          <dd className="font-semibold wrap-anywhere">{value}</dd>
        </div>
      ))}
    </dl>
  )
}

/** A card with a title, on the page of a part. */
export function Section({ title, className, children }: { title: string; className?: string; children: ReactNode }) {
  return (
    <section aria-label={title} data-slot="section" className={cn('min-w-0 rounded-xl border bg-card p-5', className)}>
      <h2 className="text-sm font-semibold">{title}</h2>
      <div data-slot="section-content" className="space-y-3 pt-3">
        {children}
      </div>
    </section>
  )
}

/** Opens the datasheet, or gets it when there is none yet. */
export function DatasheetButton({ part }: { part: Part }) {
  const { ready } = useApp()
  const { fetchIt, sources } = useDatasheetFetch(part)
  const url = part.has_datasheet ? apiUrl('part/datasheet', { id: part.id }) : safeUrl(part.datasheet_url)
  if (url) {
    return (
      <Button asChild variant="outline" size="sm" className="pointer-coarse:h-10">
        <a href={url} target="_blank" rel="noopener noreferrer">
          <FileTextIcon /> Datasheet
        </a>
      </Button>
    )
  }
  // Nobody to ask for one.
  if (!ready.length) return null
  const button = (
    <BusyButton
      variant="outline"
      size="sm"
      className="pointer-coarse:h-10"
      busy={fetchIt.isPending}
      onClick={sources.length === 1 ? () => fetchIt.mutate(sources[0].key) : undefined}
    >
      <FileDownIcon /> Get datasheet
    </BusyButton>
  )
  if (sources.length === 1) return button
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>{button}</DropdownMenuTrigger>
      <DropdownMenuContent align="start">
        {sources.map(({ key, label }) => (
          <DropdownMenuItem key={key} className="pointer-coarse:py-3" onSelect={() => fetchIt.mutate(key)}>
            {label}
          </DropdownMenuItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

export function GetFootprint({ part }: { part: Part }) {
  const fetchThem = useFetchFiles(part, {
    onSuccess: ({ sites }) => {
      const text = sites.map(summarize).join(' ')
      if (sites.some(({ added }) => added.length)) toast.success(text)
      else toast.info(text, { duration: 10_000 })
    },
  })
  return (
    <BusyButton
      variant="outline"
      size="sm"
      className="pointer-coarse:h-10"
      title="Looks for the KiCad files on PartReel and EasyEDA"
      busy={fetchThem.isPending}
      onClick={() => fetchThem.mutate()}
    >
      <DownloadIcon /> Get footprint
    </BusyButton>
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

export function Stock({ part, last }: { part: Part; last?: StockChange }) {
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
      <label className="flex w-fit items-center gap-2 text-sm">
        <ListTick part={part} list="refill" /> On the refill list
      </label>
    </section>
  )
}

/** What is needed less often. Delete is not right beside Edit. */
export function MoreActions({ part, onDeleted }: { part: Part; onDeleted: () => void }) {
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
