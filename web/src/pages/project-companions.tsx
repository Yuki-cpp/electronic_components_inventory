/** What the parts of a project need around them, worked out for this project, and adding them to its parts. */
import { useQuery } from '@tanstack/react-query'
import { cn } from 'cn'
import { ArrowLeftIcon, CheckIcon, CircleSlashIcon, PlusIcon, PuzzleIcon, TriangleAlertIcon } from 'lucide-react'
import { useState } from 'react'
import { Link, useLocation, useParams } from 'react-router'
import { toast } from 'sonner'

import { BusyButton, Empty, LoadingRows, Page, PageHeader, Problem, StockNumber } from '@/components/common'
import { FindButton } from '@/components/find-button'
import { ValueAndSpecs } from '@/components/part-marks'
import { ProjectNav } from '@/components/project-nav'
import { Input } from '@/components/ui/input'
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select'
import { request } from '@/lib/api'
import { useDebounced } from '@/lib/hooks'
import { useApp, useChange } from '@/lib/queries'
import { count, partUrl } from '@/lib/text'
import type { Substitute } from '@/lib/types'

interface NeededCompanion {
  /** What tells it from the others of its part. */
  key: string
  /** Short: the project lists too few. Unknown: its value cannot be worked out yet. */
  state: 'covered' | 'short' | 'open' | 'unknown' | 'skipped' | 'not-needed'
  /** How many the project still has to list. */
  short: number
  /** None for one that a script added. */
  id: number | null
  is_from_script: boolean
  type: string
  text: string
  /** The value that its formula gave, before the tolerance. */
  ideal: string | null
  purpose: string
  condition: string
  formula: string
  /** Its condition is true here. */
  is_needed: boolean
  problem: string | null
  quantity: number
  /** For all pieces of its part. */
  needed: number
  choices: Substitute[]
  /** The line of the project that has some already. The ID is empty for one that is still to be bought. */
  covered_by: { line_id: number; part_number: string; component_id: string | null } | null
  search: Record<string, string> | null
}

interface CompanionGroup {
  line_id: number
  part_number: string
  description: string
  pieces: number
  companions: NeededCompanion[]
}

interface Added {
  component_id?: string
  part_number?: string
  description?: string
  quantity: number
  note: string
}

const isMissing = ({ state }: NeededCompanion) => state === 'open' || state === 'short'

/** A part of the inventory, or without one, a part to buy. */
const toAdd = (group: CompanionGroup, companion: NeededCompanion, part?: string): Added => ({
  ...(part
    ? { component_id: part }
    : { part_number: companion.text, description: `${companion.type.replace(/s$/, '').replace('Other', 'Part')} ${companion.text}` }),
  quantity: companion.short,
  note: noteFor(group, companion),
})

const noteFor = (group: CompanionGroup, companion: NeededCompanion) => `${companion.purpose} (${group.part_number})`.slice(0, 200)

export function ProjectCompanionsPage() {
  const { id = '' } = useParams()
  const [size, setSize] = useState('')
  const wanted = useDebounced(size, 400)
  const { data, error } = useQuery({
    queryKey: ['project', id, 'companions', wanted],
    queryFn: () => request<{ parts: CompanionGroup[] }>(`projects/${encodeURIComponent(id)}/companions`, { query: { size: wanted } }),
    placeholderData: (old) => old,
  })
  const name = useQuery({
    queryKey: ['project', id, 'name'],
    queryFn: () => request<{ project: { name: string } }>(`projects/${encodeURIComponent(id)}`),
  })
  const add = useChange((parts: Added[]) => request<{ message: string }>(`projects/${id}/parts`, { method: 'POST', body: { parts } }), {
    onSuccess: ({ message }) => void toast.success(message),
  })
  const skip = useChange((body: { line_id: number; key: string; is_skipped: boolean }) =>
    request<{ message: string }>(`projects/${id}/companions/skipped`, { method: 'PUT', body }),
  )
  const groups = data?.parts ?? []
  const missing = groups.flatMap((group) => group.companions.filter(isMissing).map((companion) => ({ group, companion })))
  const unknown = groups.flatMap(({ companions }) => companions).filter(({ state }) => state === 'unknown').length
  const addAll = () => add.mutate(missing.map(({ group, companion }) => toAdd(group, companion, companion.choices[0]?.id)))
  return (
    <Page>
      <Link to={`/projects/${id}`} className="-mb-3 inline-flex w-fit items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
        <ArrowLeftIcon className="size-4" aria-hidden /> {name.data?.project.name ?? 'The project'}
      </Link>
      <PageHeader
        title={`Companions of ${name.data?.project.name ?? 'the project'}`}
        text="What its parts need around them here: worked out from the rails they are on and what the project chooses, and matched with your stock."
      >
        {missing.length > 0 && (
          <BusyButton className="pointer-coarse:h-11" busy={add.isPending} onClick={addAll}>
            <PlusIcon /> Add the {count(missing.length, 'missing one')}
          </BusyButton>
        )}
      </PageHeader>
      <ProjectNav project={id} counts={{ Companions: missing.length }} />
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <label className="flex items-center gap-2">
          Prefer the size
          <Input className="h-8 w-28 pointer-coarse:h-11" placeholder="e.g. 0603" value={size} onChange={(event) => setSize(event.target.value)} />
        </label>
        {groups.length > 0 && (
          <p className="text-muted-foreground">
            {missing.length
              ? `${count(missing.length, 'companion')} not in the project yet.`
              : unknown
                ? 'Every companion that is known is in the project.'
                : 'Every companion that is needed is in the project.'}
            {unknown > 0 && ` ${count(unknown, 'companion')} cannot be worked out yet.`}
          </p>
        )}
      </div>
      <Problem error={error} />
      {!data && !error && <LoadingRows label="Working out the companions" />}
      {data && !groups.length && (
        <Empty icon={PuzzleIcon} title="No companions to work out">
          None of its parts lists what it needs around it. Add companion parts on the page of a part, such as the capacitors of a regulator, or use a
          template in its power profile.
        </Empty>
      )}
      {groups.map((group) => (
        <section key={group.line_id} aria-label={`Companions of ${group.part_number}`} className="space-y-2 rounded-xl border bg-card p-4">
          <h2 className="font-semibold wrap-anywhere">
            {group.pieces > 1 && <span className="font-normal text-muted-foreground">{group.pieces} × </span>}
            {group.part_number}
            <span className="block text-xs font-normal text-muted-foreground">{group.description}</span>
          </h2>
          <ul className="divide-y">
            {group.companions.map((companion, index) => (
              <Row
                key={`${companion.id ?? 'script'} ${index}`}
                companion={companion}
                busy={add.isPending || skip.isPending}
                onAdd={(part) => add.mutate([toAdd(group, companion, part)])}
                onSkip={(is_skipped) => skip.mutate({ line_id: group.line_id, key: companion.key, is_skipped })}
              />
            ))}
          </ul>
        </section>
      ))}
    </Page>
  )
}

interface RowProps {
  companion: NeededCompanion
  busy: boolean
  onAdd: (part?: string) => void
  onSkip: (isSkipped: boolean) => void
}

function Row({ companion, busy, onAdd, onSkip }: RowProps) {
  const { ready, enabled } = useApp()
  const { pathname, search } = useLocation()
  const [picked, setPicked] = useState<string>()
  const supplier = (ready.length ? ready : enabled).find(({ is_shop }) => is_shop)
  const choice = companion.choices.find(({ id }) => id === picked) ?? companion.choices[0]
  const { state, covered_by } = companion
  const listed = covered_by && (
    <>
      In the project as{' '}
      {covered_by.component_id ? (
        <Link to={partUrl(covered_by.component_id)} className="font-medium underline-offset-4 hover:underline">
          {covered_by.part_number}
        </Link>
      ) : (
        'a part to buy'
      )}
    </>
  )
  return (
    <li className={cn('grid gap-2 py-3 text-sm sm:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]', (state === 'not-needed' || state === 'skipped') && 'opacity-70')}>
      <div className="min-w-0 space-y-0.5">
        <p className="wrap-anywhere">
          {companion.is_needed && <span className="text-muted-foreground">{companion.needed.toLocaleString('en-US')} × </span>}
          <b className="font-semibold">{companion.text}</b>
        </p>
        <p className="text-xs text-muted-foreground wrap-anywhere">
          {companion.purpose}
          {companion.is_from_script && ' · from its script'}
        </p>
        {companion.formula && <p className="font-mono text-[0.7rem] text-muted-foreground wrap-anywhere">= {companion.formula}</p>}
        {companion.problem && (
          <p className="flex items-start gap-1.5 text-xs text-destructive">
            <TriangleAlertIcon className="mt-0.5 size-3.5 shrink-0" aria-hidden /> {companion.problem}
          </p>
        )}
      </div>
      <div className="min-w-0 space-y-1.5">
        {state === 'not-needed' ? (
          <p className="flex items-start gap-1.5 text-muted-foreground">
            <CircleSlashIcon className="mt-0.5 size-4 shrink-0" aria-hidden />
            Not needed here{companion.condition && <>, since this is not true: <code className="font-mono text-xs">{companion.condition}</code></>}
          </p>
        ) : state === 'skipped' ? (
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="flex items-start gap-1.5 text-muted-foreground">
              <CircleSlashIcon className="mt-0.5 size-4 shrink-0" aria-hidden /> This project does without it
            </p>
            <BusyButton variant="outline" size="sm" className="pointer-coarse:h-10" aria-label={`Use ${companion.text} after all`} busy={busy} onClick={() => onSkip(false)}>
              Use it after all
            </BusyButton>
          </div>
        ) : state === 'unknown' ? (
          <p className="text-muted-foreground">It cannot be worked out yet. Connect its part on the power page, or check its parameters.</p>
        ) : state === 'covered' ? (
          <p className="flex items-start gap-1.5 text-success">
            <CheckIcon className="mt-0.5 size-4 shrink-0" aria-hidden /> <span>{listed}</span>
          </p>
        ) : (
          <>
            {state === 'short' && (
              <p className="text-warning">
                {listed}, but {companion.short.toLocaleString('en-US')} more {companion.short === 1 ? 'is' : 'are'} needed
              </p>
            )}
            {choice ? (
              <div className="flex items-center gap-3">
                <span className="min-w-0 flex-1">
                  <Link to={partUrl(choice.id)} className="block wrap-anywhere hover:underline">
                    <ValueAndSpecs part={choice} />
                  </Link>
                  <span className="block text-xs wrap-anywhere text-muted-foreground">
                    {choice.id}
                    {choice.location && ` · ${choice.location}`}
                  </span>
                </span>
                <StockNumber quantity={choice.quantity} isLow={choice.is_low} minimum={choice.minimum_quantity} />
                {choice.location && <FindButton id={choice.id} location={choice.location} />}
              </div>
            ) : (
              <p className="text-warning">
                Not in your stock.{' '}
                {companion.search && supplier && (
                  <Link
                    to={`/supplier-search?${new URLSearchParams({ ...companion.search, supplier: supplier.key })}`}
                    state={{ back: pathname + search }}
                    className="font-medium text-foreground underline underline-offset-4"
                  >
                    Find it on {supplier.name}
                  </Link>
                )}
              </p>
            )}
            {choice && choice.unchecked.length > 0 && <p className="text-xs text-warning">Not filled in, so check: {choice.unchecked.join(', ')}</p>}
            <div className="flex flex-wrap items-center gap-2">
              {companion.choices.length > 1 && (
                <NativeSelect size="sm" aria-label={`Part for ${companion.text}`} value={choice?.id} onChange={(event) => setPicked(event.target.value)}>
                  {companion.choices.map((one) => (
                    <NativeSelectOption key={one.id} value={one.id}>
                      {one.id} ({one.quantity.toLocaleString('en-US')} in stock)
                    </NativeSelectOption>
                  ))}
                </NativeSelect>
              )}
              <BusyButton variant="outline" size="sm" className="pointer-coarse:h-10" busy={busy} onClick={() => onAdd(choice?.id)}>
                <PlusIcon /> {choice ? 'Add to the project' : 'Add it as a part to buy'}
              </BusyButton>
              <BusyButton variant="ghost" size="sm" className="pointer-coarse:h-10" aria-label={`Do without ${companion.text}`} busy={busy} onClick={() => onSkip(true)}>
                Do without
              </BusyButton>
            </div>
          </>
        )}
      </div>
    </li>
  )
}
