import { cn } from 'cn'
import {
  ArrowDownIcon,
  ArrowUpIcon,
  FolderTreeIcon,
  PackageSearchIcon,
  PlusIcon,
  SearchIcon,
  SlidersHorizontalIcon,
  XIcon,
} from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router'

import { BulkBar } from '@/components/bulk-bar'
import { CategoryTree } from '@/components/category-tree'
import { Empty, LoadingRows, Page, Problem, Segmented, Spinner, StockNumber } from '@/components/common'
import { PartDetails } from '@/components/part-details'
import { DatasheetLink, KicadFlags, ListTick, ValueAndSpecs } from '@/components/part-marks'
import { SpecFilters } from '@/components/spec-filters'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from '@/components/ui/sheet'
import { useDebounced, useMedia, useStored, useTitle } from '@/lib/hooks'
import { useApp, usePartList } from '@/lib/queries'
import { sortParts, type Sort } from '@/lib/sort'
import type { ListedPart } from '@/lib/types'

const PAGE = 200
const KICAD = [
  { value: '', label: 'Any files' },
  { value: 'missing', label: 'KiCad missing' },
  { value: 'complete', label: 'KiCad complete' },
]

export function PartsPage() {
  const { counts } = useApp()
  const [parameters, setParameters] = useSearchParams()
  const query = useMemo(() => {
    const all = Object.fromEntries(parameters)
    delete all.selected
    return all
  }, [parameters])
  const selected = parameters.get('selected') ?? ''
  const isLow = query.stock === 'low'
  useTitle(isLow ? 'Running low' : 'Parts')

  const change = (changes: Record<string, string>, replace = false) =>
    setParameters(
      (old) => {
        const next = new URLSearchParams(old)
        for (const [name, value] of Object.entries(changes)) {
          if (value) next.set(name, value)
          else next.delete(name)
        }
        return next
      },
      { replace },
    )

  const list = usePartList(query)
  const [sort, setSort] = useStored<Sort | null>('parts-sort', null)
  const [picked, setPicked] = useState<Set<string>>(new Set())
  const [shown, setShown] = useState(PAGE)
  const [isTreeOpen, setIsTreeOpen] = useState(false)
  const [areFiltersOpen, setAreFiltersOpen] = useState(false)
  // Beside the list only where the whole table still fits. Elsewhere it opens on top of it.
  const isDocked = useMedia('(min-width: 2100px)')
  const hasTable = useMedia('(min-width: 768px)')

  const columns = list.data?.columns
  const listed = list.data?.parts
  const parts = useMemo(() => sortParts(listed ?? [], columns ?? [], sort), [listed, columns, sort])
  const visible = parts.slice(0, shown)
  // Only parts that are still in the list count as ticked, so a change never touches what cannot be seen.
  const chosen = parts.filter((part) => picked.has(part.id)).map((part) => part.id)

  const queryText = JSON.stringify(query)
  useEffect(() => setShown(PAGE), [queryText])

  const pick = (ids: string[], isOn: boolean) => {
    const next = new Set(chosen)
    for (const id of ids) {
      if (isOn) next.add(id)
      else next.delete(id)
    }
    setPicked(next)
  }
  const table = { parts: visible, columns: columns ?? [], picked, pick, selected, open: (id: string) => change({ selected: id }) }
  const hasFilters = Object.keys(query).length > 0
  const clear = () => setParameters(selected && isDocked ? { selected } : {})
  const tree = (
    <CategoryTree
      nodes={list.data?.tree ?? []}
      total={list.data?.total ?? 0}
      group={query.group ?? ''}
      onChoose={(group) => {
        change({ group })
        setIsTreeOpen(false)
      }}
    />
  )

  return (
    <div className="flex min-w-0 flex-1">
      <Page wide className="min-w-0 gap-4">
        <div className="flex flex-wrap items-center gap-3">
          <h1 className="flex items-center gap-2 text-2xl font-semibold tracking-tight">
            {isLow ? 'Running low' : 'Parts'}
            <Badge variant="secondary" className="tabular-nums" aria-label="Parts shown">
              {parts.length.toLocaleString('en-US')}
            </Badge>
          </h1>
          <SearchBox value={query.q ?? ''} onChange={(q) => change({ q }, true)} isBusy={list.isPlaceholderData} />
          <Button asChild className="hidden md:inline-flex">
            <Link to="/parts/new">
              <PlusIcon /> Add a part
            </Link>
          </Button>
        </div>

        {/* One row that scrolls sideways on a phone, so that the parts start higher up. */}
        <div className="flex items-center gap-2 max-md:-mx-4 max-md:overflow-x-auto max-md:px-4 max-md:*:shrink-0 md:flex-wrap">
          <Button variant="outline" size="sm" className="pointer-coarse:h-10 min-[1600px]:hidden" onClick={() => setIsTreeOpen(true)}>
            <FolderTreeIcon /> Groups
          </Button>
          <Button
            variant="outline"
            size="sm"
            className="pointer-coarse:h-10"
            aria-expanded={areFiltersOpen}
            onClick={() => setAreFiltersOpen(!areFiltersOpen)}
          >
            <SlidersHorizontalIcon /> Filter by specs
          </Button>
          {(counts.low > 0 || isLow) && (
            <Segmented
              label="Stock"
              value={isLow ? 'low' : ''}
              options={[
                { value: '', label: 'Any stock' },
                { value: 'low', label: `Running low (${counts.low})` },
              ]}
              onChange={(stock) => change({ stock })}
            />
          )}
          <Segmented label="KiCad files" value={query.kicad ?? ''} options={KICAD} onChange={(kicad) => change({ kicad })} />
        </div>

        {areFiltersOpen && <SpecFilters query={query} onApply={(next) => setParameters(next)} />}
        {hasFilters && (
          <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Active filters">
            {list.data?.filters.map(([label, value]) => (
              <Badge key={label} variant="secondary" className="max-w-full font-normal">
                <span className="truncate">
                  <b className="font-medium">{label}:</b> {value}
                </span>
              </Badge>
            ))}
            <Button variant="ghost" size="sm" onClick={clear}>
              <XIcon /> Clear all
            </Button>
          </div>
        )}
        <Problem error={list.error ?? list.data?.errors} title="Please review your filters." />

        <div className="flex min-w-0 items-start gap-6">
          <aside className="sticky top-6 hidden max-h-[calc(100svh-3rem)] w-60 shrink-0 overflow-y-auto min-[1600px]:block">{tree}</aside>
          <section aria-label="Parts" aria-busy={list.isFetching} className="min-w-0 flex-1 space-y-4">
            {list.isPending ? (
              <LoadingRows rows={10} label="Loading the parts" />
            ) : parts.length === 0 && !list.error ? (
              <Empty icon={PackageSearchIcon} title="No matching parts">
                {hasFilters ? (
                  <>
                    Change the filters, or{' '}
                    <button type="button" className="font-medium underline underline-offset-4" onClick={clear}>
                      clear them
                    </button>
                    .
                  </>
                ) : (
                  <>
                    <Link to="/parts/new">Add a part</Link> or <Link to="/import">import an order</Link> to get started.
                  </>
                )}
              </Empty>
            ) : hasTable ? (
              <PartTable {...table} sort={sort} onSort={setSort} />
            ) : (
              <PartCards {...table} />
            )}
            {parts.length > visible.length && (
              <Button variant="outline" className="w-full" onClick={() => setShown(shown + PAGE)}>
                Show {Math.min(PAGE, parts.length - visible.length)} more
              </Button>
            )}
          </section>
        </div>
        {chosen.length > 0 && <BulkBar ids={chosen} onDone={() => setPicked(new Set())} />}
      </Page>

      <Sheet open={isTreeOpen} onOpenChange={setIsTreeOpen}>
        <SheetContent side="left" className="w-[85vw] gap-0">
          <SheetHeader>
            <SheetTitle>Groups</SheetTitle>
            <SheetDescription>Show only the parts of one group.</SheetDescription>
          </SheetHeader>
          <div className="overflow-y-auto px-3 pb-6">{tree}</div>
        </SheetContent>
      </Sheet>

      {isDocked
        ? selected && (
            <aside
              aria-label="Part details"
              className="sticky top-0 h-svh w-md shrink-0 overflow-y-auto border-l bg-background"
            >
              <PartDetails key={selected} id={selected} onClose={() => change({ selected: '' })} />
            </aside>
          )
        : null}
      {!isDocked && (
        <Sheet open={!!selected} onOpenChange={(isOpen) => !isOpen && change({ selected: '' })}>
          <SheetContent showCloseButton={false} className="w-full gap-0 overflow-y-auto sm:max-w-md">
            <SheetTitle className="sr-only">Part details</SheetTitle>
            <SheetDescription className="sr-only">Stock, specifications and files of {selected}</SheetDescription>
            {selected && <PartDetails key={selected} id={selected} onClose={() => change({ selected: '' })} />}
          </SheetContent>
        </Sheet>
      )}
    </div>
  )
}

function SearchBox({ value, onChange, isBusy }: { value: string; onChange: (value: string) => void; isBusy: boolean }) {
  const [text, setText] = useState(value)
  const settled = useDebounced(text)
  const sent = useRef(value)
  useEffect(() => {
    if (settled !== sent.current) {
      sent.current = settled
      onChange(settled)
    }
    // Only what was typed is sent. `onChange` is new on every render.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [settled])
  useEffect(() => {
    // The address changed in another way, such as Back or "Clear all".
    if (value !== sent.current) {
      sent.current = value
      setText(value)
    }
  }, [value])
  return (
    <div role="search" className="relative min-w-56 flex-1">
      <SearchIcon className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" />
      <Input
        type="search"
        aria-label="Search parts"
        placeholder="Part number, value such as 100nF, location…"
        autoComplete="off"
        className="px-9 pointer-coarse:h-11 [&::-webkit-search-cancel-button]:hidden"
        value={text}
        onChange={(event) => setText(event.target.value)}
      />
      {isBusy ? (
        <Spinner className="absolute top-1/2 right-3 -translate-y-1/2 text-muted-foreground" label="Searching" />
      ) : (
        text && (
          <button
            type="button"
            aria-label="Clear the search"
            onClick={() => setText('')}
            className="absolute top-0 right-0 grid h-full w-9 place-items-center text-muted-foreground hover:text-foreground"
          >
            <XIcon className="size-4" />
          </button>
        )
      )}
    </div>
  )
}

interface ListProps {
  parts: ListedPart[]
  columns: string[]
  picked: Set<string>
  pick: (ids: string[], isOn: boolean) => void
  selected: string
  open: (id: string) => void
}

function PartTable({ parts, columns, picked, pick, selected, open, sort, onSort }: ListProps & { sort: Sort | null; onSort: (sort: Sort | null) => void }) {
  // Parts of one type have a column for each specification.
  const isMixed = columns[0] === 'Type'
  const specs = isMixed ? [] : columns
  const count = parts.filter((part) => picked.has(part.id)).length
  const heading = (label: string, className?: string) => {
    const isSorted = sort?.column === label
    const Arrow = sort?.isDown ? ArrowDownIcon : ArrowUpIcon
    return (
      <th
        key={label}
        scope="col"
        aria-sort={isSorted ? (sort.isDown ? 'descending' : 'ascending') : undefined}
        className={cn('h-10 px-2 text-left font-medium whitespace-nowrap', className)}
      >
        <button
          type="button"
          onClick={() => onSort(!isSorted ? { column: label, isDown: false } : sort.isDown ? null : { ...sort, isDown: true })}
          className="inline-flex items-center gap-1 rounded outline-none hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50"
        >
          {label}
          {isSorted && <Arrow className="size-3.5" aria-hidden />}
        </button>
      </th>
    )
  }
  return (
    <div className="relative overflow-x-auto rounded-lg border">
      <table className="w-full text-sm">
        <thead className="border-b bg-muted/50 text-muted-foreground">
          <tr>
            <th scope="col" className="w-10 pl-3">
              <Checkbox
                aria-label="Select all parts shown"
                checked={count === parts.length ? true : count > 0 ? 'indeterminate' : false}
                onCheckedChange={(checked) => pick(parts.map((part) => part.id), checked === true)}
              />
            </th>
            {heading('Part number')}
            {!specs.length && heading('Value and specs')}
            {specs.map((column) => heading(column))}
            {heading('Stock', 'text-right')}
            {heading('Location')}
            {isMixed && heading('Type')}
            {heading('Refill')}
            {heading('Library')}
            {heading('KiCad')}
            {heading('Datasheet')}
          </tr>
        </thead>
        <tbody>
          {parts.map((part) => (
            <tr
              key={part.id}
              data-state={part.id === selected ? 'selected' : undefined}
              className="cursor-pointer border-b last:border-0 hover:bg-muted/50 data-[state=selected]:bg-sidebar-accent [&_button[data-state=unchecked]]:bg-background"
              onClick={(event) => {
                if (!(event.target as Element).closest('a, button, label')) open(part.id)
              }}
            >
              <td className="pl-3">
                <Checkbox
                  aria-label={`Select ${part.id}`}
                  checked={picked.has(part.id)}
                  onCheckedChange={(checked) => pick([part.id], checked === true)}
                />
              </td>
              <td className="max-w-56 min-w-44 px-2 py-2.5">
                <button
                  type="button"
                  onClick={() => open(part.id)}
                  className="rounded text-left font-medium wrap-anywhere underline-offset-4 outline-none hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/50"
                >
                  {part.id}
                </button>
              </td>
              {!specs.length && (
                <td className="max-w-80 min-w-44 truncate px-2" title={part.description}>
                  <ValueAndSpecs part={part} />
                </td>
              )}
              {specs.map((column, index) => (
                <td key={column} className={cn('px-2 whitespace-nowrap', !index && 'font-semibold')}>
                  {part.cells[index]?.[0]}
                </td>
              ))}
              <td className="px-2 text-right whitespace-nowrap">
                <StockNumber quantity={part.quantity} isLow={part.is_low} minimum={part.minimum_quantity} />
              </td>
              <td className="max-w-40 truncate px-2" title={part.location ?? undefined}>
                {part.location}
              </td>
              {isMixed && <td className="px-2 whitespace-nowrap">{part.cells[0]?.[0]}</td>}
              <td className="px-2">
                <ListTick part={part} list="refill" />
              </td>
              <td className="px-2">
                <ListTick part={part} list="library" />
              </td>
              <td className="px-2">
                <KicadFlags part={part} />
              </td>
              <td className="px-2 pr-3">
                <DatasheetLink part={part} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/** The list on a phone. The ticks for the refill list and the library are in the details. */
function PartCards({ parts, picked, pick, open }: ListProps) {
  return (
    <ul className="divide-y rounded-lg border">
      {parts.map((part) => (
        <li key={part.id} className="flex items-stretch">
          <label className="flex w-11 shrink-0 items-start justify-center pt-4">
            <Checkbox
              aria-label={`Select ${part.id}`}
              checked={picked.has(part.id)}
              onCheckedChange={(checked) => pick([part.id], checked === true)}
            />
          </label>
          <button
            type="button"
            onClick={() => open(part.id)}
            className="flex min-w-0 flex-1 items-start justify-between gap-3 py-3 pr-3 text-left outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
          >
            <span className="min-w-0 space-y-1">
              <span className="block font-medium wrap-anywhere">{part.id}</span>
              <span className="block truncate text-sm text-muted-foreground">{part.description}</span>
              {part.specs.length > 0 && (
                <span className="block text-xs text-muted-foreground">{part.specs.map(([, text]) => text).join(' · ')}</span>
              )}
              <span className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
                <KicadFlags part={part} />
                {part.in_refill && <Badge variant="outline">Refill</Badge>}
              </span>
            </span>
            <span className="shrink-0 text-right">
              <span className="block text-lg leading-tight">
                <StockNumber quantity={part.quantity} isLow={part.is_low} minimum={part.minimum_quantity} />
              </span>
              <span className="block max-w-28 truncate text-xs text-muted-foreground">{part.location}</span>
            </span>
          </button>
        </li>
      ))}
    </ul>
  )
}
