/** Figures about the whole inventory, and the latest changes of the stock of all parts. */
import { useQuery } from '@tanstack/react-query'
import { Undo2Icon } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { toast } from 'sonner'

import { LoadingRows, Page, PageHeader, Problem } from '@/components/common'
import { showDelta, showTime } from '@/components/stock-history'
import { Button } from '@/components/ui/button'
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select'
import { request } from '@/lib/api'
import { useChange } from '@/lib/queries'
import { count, partUrl } from '@/lib/text'

interface Statistics {
  parts: number
  pieces: number
  by_type: { type: string; parts: number; pieces: number }[]
  categories: number
  locations: number
  tags: number
  out_of_stock: number
  running_low: number
  favorites: number
  need_review: number
  missing: Record<'location' | 'category' | 'datasheet' | 'footprint' | 'minimum', number>
  projects: { total: number; by_status: Record<string, number> }
  most_used: { id: string; description: string; projects: number }[]
  largest_stock: { id: string; description: string; quantity: number }[]
  locations_with_most: { location: string; parts: number; pieces: number }[]
  months: { month: string; added: number; taken: number }[]
}

interface Activity {
  changes: {
    id: number
    component_id: string
    description: string
    changed_at: string
    delta: number
    quantity: number
    reason: string
    note: string
    is_undone: boolean
    can_undo: boolean
  }[]
  total: number
}

const REASONS: Record<string, string> = {
  '': 'All changes',
  added: 'Part added',
  step: 'One piece at a time',
  change: 'Changed in the details',
  edit: 'Changed in the form',
  order: 'Order imported',
  build: 'Project built',
  agent: 'By an agent',
  import: 'Added from a file',
  undo: 'Undone',
}

const numbers = new Intl.NumberFormat('en-US')

export function StatisticsPage() {
  const { data, error } = useQuery({ queryKey: ['statistics'], queryFn: ({ signal }) => request<Statistics>('statistics', { signal }) })
  return (
    <Page>
      <PageHeader title="Statistics" text="What is in the inventory, what its parts still lack, and how the stock changed." />
      {data ? <Figures data={data} /> : error ? <Problem error={error} /> : <LoadingRows label="Loading the statistics" />}
      <ActivityList />
    </Page>
  )
}

function Tile({ label, value, to, note }: { label: string; value: number; to?: string; note?: string }) {
  const body = (
    <>
      <dt className="text-sm text-muted-foreground">{label}</dt>
      <dd className="text-2xl font-semibold tracking-tight tabular-nums">{numbers.format(value)}</dd>
      {note && <dd className="text-xs text-muted-foreground">{note}</dd>}
    </>
  )
  return to ? (
    <Link to={to} className="block rounded-xl border bg-card p-4 hover:bg-muted/40">
      {body}
    </Link>
  ) : (
    <div className="rounded-xl border bg-card p-4">{body}</div>
  )
}

function Figures({ data }: { data: Statistics }) {
  const most = Math.max(...data.by_type.map(({ parts }) => parts), 1)
  const missing = [
    ['location', 'Without a storage location', undefined],
    ['category', 'Without a category', undefined],
    ['datasheet', 'Without a datasheet', undefined],
    ['footprint', 'Without a footprint', '/parts?kicad=missing'],
    ['minimum', 'Without a minimum stock', undefined],
  ] as const
  return (
    <>
      <dl aria-label="The inventory in figures" className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Tile label="Parts" value={data.parts} to="/parts" note={`${count(data.categories, 'category', 'categories')}, ${count(data.locations, 'location')}`} />
        <Tile label="Pieces in stock" value={data.pieces} />
        <Tile label="Running low" value={data.running_low} to="/parts?stock=low" note={`${data.out_of_stock} out of stock`} />
        <Tile label="Projects" value={data.projects.total} to="/projects" note={`${data.projects.by_status.building ?? 0} being built`} />
      </dl>
      <div className="grid grid-cols-1 items-start gap-4 lg:grid-cols-2">
        <section aria-labelledby="by-type" className="space-y-3 rounded-xl border bg-card p-4">
          <h2 id="by-type" className="font-semibold">
            Parts by type
          </h2>
          <ul className="space-y-2 text-sm">
            {data.by_type.map(({ type, parts, pieces }) => (
              <li key={type} className="grid grid-cols-[7rem_minmax(0,1fr)_auto] items-center gap-3">
                <Link to={`/parts?${new URLSearchParams({ component_type: type })}`} className="hover:underline">
                  {type}
                </Link>
                <span className="h-2 rounded-full bg-muted" aria-hidden>
                  <span className="block h-2 rounded-full bg-primary" style={{ width: `${(parts / most) * 100}%` }} />
                </span>
                <span className="text-right text-muted-foreground tabular-nums">
                  {count(parts, 'part')}, {numbers.format(pieces)} pieces
                </span>
              </li>
            ))}
          </ul>
        </section>
        <section aria-labelledby="to-fill" className="space-y-3 rounded-xl border bg-card p-4">
          <h2 id="to-fill" className="font-semibold">
            Still to fill in
          </h2>
          <ul className="space-y-1.5 text-sm">
            {missing.map(([key, label, to]) => (
              <li key={key} className="flex justify-between gap-3">
                {to ? (
                  <Link to={to} className="hover:underline">
                    {label}
                  </Link>
                ) : (
                  <span>{label}</span>
                )}
                <span className="tabular-nums">{numbers.format(data.missing[key])}</span>
              </li>
            ))}
            <li className="flex justify-between gap-3">
              <Link to="/parts?review=yes" className="hover:underline">
                Marked to review
              </Link>
              <span className="tabular-nums">{numbers.format(data.need_review)}</span>
            </li>
          </ul>
        </section>
      </div>
      <Months months={data.months} />
      <div className="grid grid-cols-1 items-start gap-4 lg:grid-cols-3">
        <TopList title="Used in most projects" rows={data.most_used.map(({ id, description, projects }) => [id, description, count(projects, 'project')])} empty="No part is in a project yet." />
        <TopList title="Largest stock" rows={data.largest_stock.map(({ id, description, quantity }) => [id, description, `${numbers.format(quantity)} pieces`])} empty="No parts yet." />
        <section aria-labelledby="fullest" className="space-y-2 rounded-xl border bg-card p-4 text-sm">
          <h2 id="fullest" className="font-semibold">
            Fullest storage locations
          </h2>
          {data.locations_with_most.length ? (
            <ol className="space-y-1">
              {data.locations_with_most.map(({ location, parts }) => (
                <li key={location} className="flex justify-between gap-3">
                  <Link to={`/parts?${new URLSearchParams({ place: location })}`} className="truncate hover:underline">
                    {location}
                  </Link>
                  <span className="text-muted-foreground tabular-nums">{count(parts, 'part')}</span>
                </li>
              ))}
            </ol>
          ) : (
            <p className="text-muted-foreground">No part has a location yet.</p>
          )}
        </section>
      </div>
    </>
  )
}

function TopList({ title, rows, empty }: { title: string; rows: [string, string, string][]; empty: string }) {
  return (
    <section aria-label={title} className="space-y-2 rounded-xl border bg-card p-4 text-sm">
      <h2 className="font-semibold">{title}</h2>
      {rows.length ? (
        <ol className="space-y-1">
          {rows.map(([id, description, figure]) => (
            <li key={id} className="flex justify-between gap-3">
              <Link to={partUrl(id)} title={description} className="truncate hover:underline">
                {id}
              </Link>
              <span className="shrink-0 text-muted-foreground tabular-nums">{figure}</span>
            </li>
          ))}
        </ol>
      ) : (
        <p className="text-muted-foreground">{empty}</p>
      )}
    </section>
  )
}

/** The pieces that came and went in each month, as two bars side by side. */
function Months({ months }: { months: Statistics['months'] }) {
  const most = Math.max(...months.flatMap(({ added, taken }) => [added, taken]), 1)
  const [shown, setShown] = useState<string | null>(null)
  const label = (month: string) => new Date(`${month}-01T12:00:00`).toLocaleString('en-US', { month: 'short' })
  return (
    <section aria-labelledby="months" className="power-flow space-y-3 rounded-xl border bg-card p-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id="months" className="font-semibold">
          Pieces added and taken, by month
        </h2>
        <p className="flex gap-4 text-xs text-muted-foreground">
          <span className="flex items-center gap-1.5">
            <span className="size-2.5 rounded-sm bg-(--flow-1)" aria-hidden /> Added
          </span>
          <span className="flex items-center gap-1.5">
            <span className="size-2.5 rounded-sm bg-(--flow-2)" aria-hidden /> Taken
          </span>
        </p>
      </div>
      <div className="grid h-36 grid-cols-12 items-end gap-2" onPointerLeave={() => setShown(null)}>
        {months.map(({ month, added, taken }) => (
          <div key={month} className="flex h-full flex-col justify-end gap-1" onPointerEnter={() => setShown(month)}>
            <div className="flex flex-1 items-end justify-center gap-0.5" role="img" aria-label={`${label(month)}: ${numbers.format(added)} added, ${numbers.format(taken)} taken`}>
              <span className="w-1/3 max-w-3 rounded-t-sm bg-(--flow-1)" style={{ height: `${(added / most) * 100}%`, minHeight: added ? 2 : 0 }} />
              <span className="w-1/3 max-w-3 rounded-t-sm bg-(--flow-2)" style={{ height: `${(taken / most) * 100}%`, minHeight: taken ? 2 : 0 }} />
            </div>
            <span className={`text-center text-[11px] ${shown === month ? 'text-foreground' : 'text-muted-foreground'}`}>{label(month)}</span>
          </div>
        ))}
      </div>
      <p className="h-4 text-xs text-muted-foreground" aria-live="polite">
        {shown && (() => {
          const row = months.find(({ month }) => month === shown)!
          return `${new Date(`${shown}-01T12:00:00`).toLocaleString('en-US', { month: 'long', year: 'numeric' })}: ${numbers.format(row.added)} added, ${numbers.format(row.taken)} taken`
        })()}
      </p>
    </section>
  )
}

const PAGE = 50

function ActivityList() {
  const [reason, setReason] = useState('')
  const [limit, setLimit] = useState(PAGE)
  const { data, error } = useQuery({
    queryKey: ['activity', reason, limit],
    queryFn: ({ signal }) => request<Activity>('activity', { query: { reason, limit }, signal }),
  })
  const undo = useChange(
    ({ part, change }: { part: string; change: number }) =>
      request<{ message: string }>('part/stock/undo', { method: 'POST', query: { id: part }, body: { change } }),
    { onSuccess: ({ message }) => void toast.success(message) },
  )
  return (
    <section aria-labelledby="activity" className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id="activity" className="font-semibold">
          Latest changes of the stock
        </h2>
        <div className="w-56">
          <NativeSelect size="sm" aria-label="Kind of change" value={reason} onChange={(event) => setReason(event.target.value)}>
            {Object.entries(REASONS).map(([key, text]) => (
              <NativeSelectOption key={key} value={key}>
                {text}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </div>
      </div>
      <Problem error={error} />
      {data && !data.changes.length && <p className="text-sm text-muted-foreground">No changes yet.</p>}
      {data && data.changes.length > 0 && (
        <div className="relative overflow-x-auto rounded-xl border">
          <table className="w-full text-sm">
            <thead className="bg-muted/40 text-left text-muted-foreground">
              <tr>
                <th className="px-3 py-2 font-medium">When</th>
                <th className="px-3 py-2 font-medium">Part</th>
                <th className="px-3 py-2 text-right font-medium">Change</th>
                <th className="px-3 py-2 text-right font-medium">Stock after</th>
                <th className="px-3 py-2 font-medium">Why</th>
                <th className="px-3 py-2">
                  <span className="sr-only">Undo</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {data.changes.map((change) => (
                <tr key={change.id} className="border-t align-top">
                  <td className="px-3 py-2 whitespace-nowrap text-muted-foreground">{showTime(change.changed_at)}</td>
                  <td className="max-w-64 px-3 py-2">
                    <Link to={partUrl(change.component_id)} className="font-medium wrap-anywhere hover:underline">
                      {change.component_id}
                    </Link>
                    <span className="block truncate text-xs text-muted-foreground">{change.description}</span>
                  </td>
                  <td className={`px-3 py-2 text-right tabular-nums ${change.is_undone ? 'text-muted-foreground line-through' : ''}`}>{showDelta(change.delta)}</td>
                  <td className="px-3 py-2 text-right tabular-nums">{numbers.format(change.quantity)}</td>
                  <td className="px-3 py-2 wrap-anywhere">{[REASONS[change.reason] ?? '', change.note].filter(Boolean).join(': ')}</td>
                  <td className="px-3 py-2 text-right">
                    {change.can_undo && (
                      <Button variant="ghost" size="sm" aria-label={`Undo the change of ${change.component_id}`} onClick={() => undo.mutate({ part: change.component_id, change: change.id })}>
                        <Undo2Icon /> Undo
                      </Button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {data && data.total > data.changes.length && (
        <Button variant="outline" onClick={() => setLimit(Math.min(limit + PAGE, 200))} disabled={limit >= 200}>
          {limit >= 200 ? 'The 200 latest changes are shown' : 'Show older changes'}
        </Button>
      )}
    </section>
  )
}
