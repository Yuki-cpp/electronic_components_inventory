import { ArrowLeftIcon, MapPinIcon, PackageOpenIcon } from 'lucide-react'
import { cn } from 'cn'
import { useId, useMemo, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { toast } from 'sonner'

import { BusyButton, Empty, LoadingRows, Page, PageHeader, Problem } from '@/components/common'
import { FindButton } from '@/components/find-button'
import { ValueAndSpecs } from '@/components/part-marks'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Input } from '@/components/ui/input'
import { request } from '@/lib/api'
import { groupByLocation } from '@/lib/locations'
import { allParts, listPicks, type Pick } from '@/lib/projects'
import { useChange, useProject } from '@/lib/queries'
import { count } from '@/lib/text'
import type { ProjectDetails } from '@/lib/types'
import { useUndoBuild, useUnits } from './project'

/** The parts to take for a build, drawer by drawer. */
export function BuildPage() {
  const { id = '' } = useParams()
  const [units] = useUnits()
  const { data, error } = useProject(id, units)
  return (
    <Page className="max-w-3xl">
      <Link
        to={`/projects/${id}?units=${units}`}
        className="-mb-3 inline-flex w-fit items-center gap-1 text-sm text-muted-foreground hover:text-foreground"
      >
        <ArrowLeftIcon className="size-4" aria-hidden /> Back to the project
      </Link>
      {data ? <PickList data={data} units={units} /> : error ? <Problem error={error} /> : <LoadingRows label="Loading the parts" />}
    </Page>
  )
}

function PickList({ data, units }: { data: ProjectDetails; units: number }) {
  const { project, lines } = data
  const navigate = useNavigate()
  const noteId = useId()
  const [picked, setPicked] = useState<string[]>([])
  // Only what was changed by hand. Everything else follows the project and the stock.
  const [taken, setTaken] = useState<Record<string, string>>({})
  const [note, setNote] = useState('')
  const picks = useMemo(() => listPicks(lines), [lines])
  const places = useMemo(() => groupByLocation(picks), [picks])
  const unowned = allParts(lines).filter(({ component }) => !component)
  const short = picks.filter(({ needed, available }) => available < needed).length + unowned.length
  const undo = useUndoBuild(project.id)
  const build = useChange(
    () =>
      request<{ message: string; id: number }>(`projects/${project.id}/builds`, {
        method: 'POST',
        body: {
          units,
          note,
          parts: picks.map(({ part, available }) => ({ component_id: part.id, quantity: taken[part.id] ?? available })),
        },
      }),
    {
      quiet: true,
      onSuccess: ({ message, id }) => {
        toast.success(message, { duration: 15_000, action: { label: 'Undo', onClick: () => undo.mutate(id) } })
        void navigate(`/projects/${project.id}?units=${units}`)
      },
    },
  )
  return (
    <>
      <PageHeader
        title={`Build ${count(units, 'unit')} of ${project.name}`}
        text="Collect the parts drawer by drawer and tick them off. The stock changes only when you finish below."
      />
      {short > 0 && (
        <Alert>
          <AlertDescription>
            {count(short, 'part')} {short === 1 ? 'is' : 'are'} short. You can build anyway: only what you have is taken from the stock.
          </AlertDescription>
        </Alert>
      )}
      {!picks.length ? (
        <Empty icon={PackageOpenIcon} title="Nothing to take">
          None of the project's parts are in your inventory.
        </Empty>
      ) : (
        <form
          className="space-y-6"
          onSubmit={(event) => {
            event.preventDefault()
            build.mutate()
          }}
        >
          <div className="space-y-4">
            {places.map(({ name, parts }) => (
              <section key={name} aria-label={name || 'Without a location'} className="overflow-hidden rounded-lg border">
                <header className="flex min-h-12 items-center justify-between gap-3 border-b bg-muted/40 px-4 py-2">
                  <h2 className="flex min-w-0 items-center gap-2 font-semibold wrap-anywhere">
                    {name && <MapPinIcon className="size-4 shrink-0 text-primary" aria-hidden />}
                    {name || 'Without a location'}
                  </h2>
                  {name && <FindButton location={name} />}
                </header>
                <ul className="divide-y">
                  {parts.map((pick) => (
                    <PickRow
                      key={pick.part.id}
                      pick={pick}
                      isPicked={picked.includes(pick.part.id)}
                      onPick={(isOn) => setPicked(isOn ? [...picked, pick.part.id] : picked.filter((id) => id !== pick.part.id))}
                      taken={taken[pick.part.id] ?? String(pick.available)}
                      onTake={(text) => setTaken({ ...taken, [pick.part.id]: text })}
                    />
                  ))}
                </ul>
              </section>
            ))}
          </div>
          {unowned.length > 0 && (
            <section aria-label="Not in your inventory" className="rounded-lg border border-dashed p-4 text-sm">
              <h2 className="font-semibold">Not in your inventory</h2>
              <ul className="mt-1 text-muted-foreground">
                {unowned.map(({ part_number, needed }, index) => (
                  <li key={index} className="wrap-anywhere">
                    {needed.toLocaleString('en-US')} × {part_number}
                  </li>
                ))}
              </ul>
            </section>
          )}
          <div className="space-y-4 rounded-xl border bg-muted/30 p-4">
            <Problem error={build.error} />
            <div className="space-y-1.5">
              <label htmlFor={noteId} className="text-sm font-medium">
                Note <span className="font-normal text-muted-foreground">optional</span>
              </label>
              <Input
                id={noteId}
                autoComplete="off"
                maxLength={200}
                className="bg-background pointer-coarse:h-11"
                value={note}
                onChange={(event) => setNote(event.target.value)}
              />
            </div>
            <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
              <BusyButton type="submit" className="pointer-coarse:h-11" busy={build.isPending}>
                Take the parts from the stock
              </BusyButton>
              <p role="status" className="text-sm text-muted-foreground">
                {picked.length} of {count(picks.length, 'part')} ticked off
              </p>
            </div>
          </div>
        </form>
      )}
    </>
  )
}

function PickRow({
  pick: { part, needed, available, notes },
  isPicked,
  onPick,
  taken,
  onTake,
}: {
  pick: Pick
  isPicked: boolean
  onPick: (isOn: boolean) => void
  taken: string
  onTake: (text: string) => void
}) {
  const id = useId()
  return (
    <li className={cn('flex items-center gap-3 px-4 py-3 text-sm', isPicked && 'bg-success/8')}>
      <input
        id={id}
        type="checkbox"
        className="size-5 shrink-0 accent-primary pointer-coarse:size-6"
        aria-label={`${part.id} is picked`}
        checked={isPicked}
        onChange={(event) => onPick(event.target.checked)}
      />
      <label htmlFor={id} className={cn('min-w-0 flex-1', isPicked && 'opacity-60')}>
        <span className="block wrap-anywhere">
          <ValueAndSpecs part={part} />
        </span>
        <span className="block text-xs wrap-anywhere text-muted-foreground">
          {[part.id, ...notes].join(' · ')}
        </span>
        <span className={cn('block text-xs', available < needed ? 'text-warning' : 'text-muted-foreground')}>
          {needed.toLocaleString('en-US')} needed, {part.quantity.toLocaleString('en-US')} in stock
        </span>
      </label>
      <Input
        type="number"
        min={0}
        max={part.quantity}
        step={1}
        required
        aria-label={`How many of ${part.id} you take`}
        className="w-20 shrink-0 text-right pointer-coarse:h-11"
        value={taken}
        onChange={(event) => onTake(event.target.value)}
      />
    </li>
  )
}
