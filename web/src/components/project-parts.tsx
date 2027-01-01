/** The parts of a project, and whether the stock is enough for them. */
import { cn } from 'cn'
import { ArrowRightLeftIcon, CheckIcon, FolderKanbanIcon, HammerIcon, ShoppingCartIcon, TriangleAlertIcon, XIcon, ZapIcon } from 'lucide-react'
import { useEffect, useId, useState } from 'react'
import { Link } from 'react-router'
import { toast } from 'sonner'

import { BusyButton } from '@/components/common'
import { ValueAndSpecs } from '@/components/part-marks'
import { QuantityInput } from '@/components/quantity-input'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { request } from '@/lib/api'
import { loadInput, partId, powerUrl, saveLoad, type SavedLoad } from '@/lib/power'
import { allParts, MAX_PER_UNIT, MAX_UNITS } from '@/lib/projects'
import { useChange } from '@/lib/queries'
import { count, partUrl } from '@/lib/text'
import type { ProjectDetails, ProjectLine } from '@/lib/types'

const show = (number: number) => number.toLocaleString('en-US')

/** How many units, whether that is possible, and what to do next. */
export function CanBuild({ data, units, isLoading, onUnits }: { data: ProjectDetails; units: number; isLoading: boolean; onUnits: (units: number) => void }) {
  const id = useId()
  const { project } = data
  const lines = allParts(data.lines)
  const ready = lines.filter(({ missing }) => !missing).length
  const isEnough = ready === lines.length
  const refill = useChange(
    () => request<{ message: string }>(`projects/${project.id}/refill`, { method: 'POST', body: { units } }),
    { onSuccess: ({ message }) => void toast.success(message) },
  )
  return (
    <section aria-label="Can I build it?" className="space-y-4 rounded-xl border bg-muted/30 p-4">
      <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
        <div className="flex items-center gap-2 text-sm">
          <label htmlFor={id} className="font-medium">
            Units to build
          </label>
          <QuantityInput id={id} className="w-20 bg-background pointer-coarse:h-11" value={units} max={MAX_UNITS} onSave={onUnits} />
        </div>
        <p role="status" className={cn('flex items-center gap-2 text-sm font-medium', isEnough ? 'text-success' : 'text-warning', isLoading && 'opacity-60')}>
          {isEnough ? <CheckIcon className="size-4" aria-hidden /> : <TriangleAlertIcon className="size-4" aria-hidden />}
          {isEnough ? 'You have all the parts' : `${count(lines.length - ready, 'part')} short`}
        </p>
        <p className="text-sm text-muted-foreground">Your stock is enough for {count(project.buildable ?? 0, 'unit')}.</p>
      </div>
      <div className="h-2 overflow-hidden rounded-full bg-muted" aria-hidden>
        <div
          className={cn('h-full rounded-full transition-[width] duration-500 motion-reduce:transition-none', isEnough ? 'bg-success' : 'bg-warning')}
          style={{ width: `${(100 * ready) / lines.length}%` }}
        />
      </div>
      <div className="flex flex-wrap gap-2">
        <Button asChild className="pointer-coarse:h-11">
          <Link to={`/projects/${project.id}/build?units=${units}`}>
            <HammerIcon /> Build {count(units, 'unit')}…
          </Link>
        </Button>
        {!isEnough && (
          <BusyButton variant="outline" className="bg-background pointer-coarse:h-11" busy={refill.isPending} disabled={isLoading} onClick={() => refill.mutate()}>
            <ShoppingCartIcon /> Add what is missing to the refill list
          </BusyButton>
        )}
      </div>
    </section>
  )
}

/** What goes along with a part that is removed, for Undo. */
interface Removed {
  load: SavedLoad | null
  /** The rail it made, if that has stayed. */
  made_rail: number | null
  /** Its other inputs, the rails of all its outputs and what the project chose for it. */
  restore?: unknown
}

/** Removes a part from the project, with an Undo that also brings back its power and its place in the diagram. */
export function useRemoveLine(project: number) {
  const bringBack = useChange(async ({ line, load, made_rail, restore }: { line: ProjectLine } & Removed) => {
    const { component, module, part_number, description, note, quantity } = line
    const part = module ? { module_id: module.id } : component ? { component_id: component.id } : { part_number, description }
    const { ids } = await request<{ ids: number[] }>(`projects/${project}/parts`, {
      method: 'POST',
      body: { parts: [{ ...part, note, quantity, ...(restore ? { restore } : { made_rail }) }] },
    })
    if (load) await saveLoad(project, ids[0], loadInput(load))
  })
  const remove = useChange((line: ProjectLine) =>
    request<{ message: string } & Removed>(`projects/${project}/parts/${line.id}`, { method: 'DELETE' }),
  )
  return (line: ProjectLine) =>
    remove.mutate(line, {
      onSuccess: ({ message, load, made_rail, restore }) =>
        void toast.success(message, {
          duration: 15_000,
          action: { label: 'Undo', onClick: () => bringBack.mutate({ line, load, made_rail, restore }) },
        }),
    })
}

export function ProjectParts({ data }: { data: ProjectDetails }) {
  const { project, lines, units } = data
  const change = useChange(({ id, ...body }: { id: number; quantity?: number; note?: string; component_id?: string }) =>
    request(`projects/${project.id}/parts/${id}`, { method: 'PATCH', body }),
  )
  const remove = useRemoveLine(project.id)
  return (
    <ul aria-label="Parts of the project" className="divide-y rounded-lg border">
      {lines.map((line) => (
        <Line
          key={line.id}
          project={project.id}
          line={line}
          units={units}
          onQuantity={(quantity) => change.mutate({ id: line.id, quantity })}
          onNote={(note) => change.mutate({ id: line.id, note })}
          onReplace={(component_id) =>
            change.mutate(
              { id: line.id, component_id },
              {
                onSuccess: () =>
                  void toast.success(`${component_id} takes the place of ${line.part_number}.`, {
                    duration: 15_000,
                    action: { label: 'Undo', onClick: () => change.mutate({ id: line.id, component_id: line.part_number }) },
                  }),
              },
            )
          }
          onRemove={() => remove(line)}
        />
      ))}
    </ul>
  )
}

function Line({
  project,
  line,
  units,
  onQuantity,
  onNote,
  onReplace,
  onRemove,
}: {
  project: number
  line: ProjectLine
  units: number
  onQuantity: (quantity: number) => void
  onNote: (note: string) => void
  onReplace: (id: string) => void
  onRemove: () => void
}) {
  const { component, module, part_number, description, missing, needed, substitutes } = line
  const [substitute] = substitutes
  return (
    <li className="grid grid-cols-[1fr_auto] gap-x-4 gap-y-2 p-3 pl-4 text-sm sm:grid-cols-[minmax(0,1fr)_8.5rem_9rem_auto] sm:items-center">
      <div className="min-w-0">
        {component ? (
          <Link to={partUrl(component.id)} className="underline-offset-4 wrap-anywhere hover:underline">
            <ValueAndSpecs part={component} />
          </Link>
        ) : module ? (
          <Link to={`/projects/${module.id}`} className="inline-flex items-center gap-1.5 font-medium underline-offset-4 wrap-anywhere hover:underline">
            <FolderKanbanIcon className="size-4 shrink-0 text-primary" aria-hidden /> {module.name}
          </Link>
        ) : (
          <span className="font-medium wrap-anywhere">{description || part_number}</span>
        )}
        <p className="text-xs text-muted-foreground wrap-anywhere">
          {module ? ['Your project', description].filter(Boolean).join(' · ') : (component || description) && part_number}
          {component?.location && ` · ${component.location}`}
        </p>
        <NoteInput part={part_number} note={line.note} onSave={onNote} />
      </div>
      {/* On a phone the two are side by side, and otherwise each is a column. */}
      <div className="col-span-full flex items-center gap-5 sm:contents">
        <div className="flex shrink-0 items-center gap-2 sm:col-start-2">
          <QuantityInput className="h-8 w-20 pointer-coarse:h-10" aria-label={`Quantity of ${part_number} per unit`} value={line.quantity} max={MAX_PER_UNIT} onSave={onQuantity} />
          <span className="text-xs text-muted-foreground">per unit</span>
        </div>
        <div className="min-w-0 sm:col-start-3">
          <p className={cn('flex items-center gap-1.5 font-medium', !missing ? 'text-success' : component || module ? 'text-warning' : 'text-destructive')}>
            {missing ? <TriangleAlertIcon className="size-3.5 shrink-0" aria-hidden /> : <CheckIcon className="size-3.5 shrink-0" aria-hidden />}
            {module && missing ? `${count(missing, 'part')} short` : missing ? `${show(missing)} missing` : 'Enough'}
          </p>
          <p className="text-xs text-muted-foreground tabular-nums">
            {component ? `${show(component.quantity)} in stock` : module ? `Has ${count(line.parts.length, 'part')}` : 'Not in your inventory'}
            {units > 1 && `, ${show(needed)} needed`}
            {component?.on_order && `, ${show(component.on_order.quantity)} on order`}
          </p>
        </div>
      </div>
      <div className="col-start-2 row-start-1 flex self-start sm:col-start-4 sm:self-center">
        <Button asChild variant="ghost" size="icon" className="pointer-coarse:size-11">
          <Link to={powerUrl(project, partId(line.id))} aria-label={`Power settings of ${part_number}`} title="Power settings">
            <ZapIcon />
          </Link>
        </Button>
        <Button variant="ghost" size="icon" className="pointer-coarse:size-11" aria-label={`Remove ${part_number} from the project`} onClick={onRemove}>
          <XIcon />
        </Button>
      </div>
      {substitute && (
        <div className="col-span-full flex flex-wrap items-center gap-x-3 gap-y-2 rounded-lg bg-muted/50 px-3 py-2 text-xs">
          <ArrowRightLeftIcon className="size-3.5 shrink-0 text-primary" aria-hidden />
          <span className="min-w-0 flex-1 basis-48">
            You have enough of{' '}
            <Link to={partUrl(substitute.id)} className="font-medium underline-offset-4 wrap-anywhere hover:underline">
              {substitute.id}
            </Link>{' '}
            ({show(substitute.quantity)} in stock): same value and size, equal or better ratings.
            {substitute.unchecked.length > 0 && (
              <span className="block text-warning">Not filled in, so check: {substitute.unchecked.join(', ')}</span>
            )}
          </span>
          <Button size="sm" variant="outline" className="h-7 bg-background pointer-coarse:h-10" aria-label={`Use ${substitute.id} instead of ${part_number}`} onClick={() => onReplace(substitute.id)}>
            Use it instead
          </Button>
        </div>
      )}
    </li>
  )
}

/** What the part is for. It looks like text until it is used. */
function NoteInput({ part, note, onSave }: { part: string; note: string; onSave: (note: string) => void }) {
  const [text, setText] = useState(note)
  useEffect(() => setText(note), [note])
  return (
    <Input
      aria-label={`Note for ${part}`}
      placeholder="Add a note, such as R1–R4"
      autoComplete="off"
      maxLength={200}
      className="-ml-2 h-7 border-transparent bg-transparent px-2 text-xs shadow-none placeholder:text-muted-foreground/70 hover:border-input md:text-xs dark:bg-transparent"
      value={text}
      onChange={(event) => setText(event.target.value)}
      onBlur={() => text.trim() !== note && onSave(text.trim())}
      onKeyDown={(event) => event.key === 'Enter' && event.currentTarget.blur()}
    />
  )
}
