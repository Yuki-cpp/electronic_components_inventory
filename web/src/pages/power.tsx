import { cn } from 'cn'
import { ArrowLeftIcon, CheckIcon, PencilIcon, PlugZapIcon, PlusIcon, Trash2Icon, TriangleAlertIcon, ZapIcon } from 'lucide-react'
import { useEffect, useRef, useState, type ComponentProps } from 'react'
import { Link, useParams } from 'react-router'
import { toast } from 'sonner'

import { ConfirmDialog, Empty, LoadingRows, Page, PageHeader, Problem } from '@/components/common'
import { AddParts } from '@/components/project-add'
import { RailForm } from '@/components/rail-form'
import { PartValuesForm } from '@/components/values-form'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select'
import { request } from '@/lib/api'
import {
  currentInput,
  isPassive,
  loadInput,
  railsBelow,
  railTree,
  saveLoad,
  showCurrent,
  showDuration,
  showPower,
  usePower,
  type Load,
  type LoadInput,
  type PowerBudget,
  type Rail,
  type Supply,
} from '@/lib/power'
import { useChange, usePartData } from '@/lib/queries'
import { count, partUrl } from '@/lib/text'

export function PowerPage() {
  const { id = '' } = useParams()
  const { data, error } = usePower(id)
  return (
    <Page>
      <Link to={`/projects/${id}`} className="-mb-3 inline-flex w-fit items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
        <ArrowLeftIcon className="size-4" aria-hidden /> {data?.name ?? 'The project'}
      </Link>
      {data ? <Budget project={id} data={data} /> : error ? <Problem error={error} /> : <LoadingRows label="Loading the power budget" />}
    </Page>
  )
}

function Budget({ project, data }: { project: string; data: PowerBudget }) {
  const { rails, loads } = data
  // A rail to change, or 'new'.
  const [editing, setEditing] = useState<Rail | 'new' | null>(null)
  // The part that makes the new rail.
  const [maker, setMaker] = useState<Load>()
  const sources = rails.filter(({ kind }) => kind === 'source')
  const makeRail = (load: Load) => {
    setMaker(load)
    setEditing('new')
  }
  return (
    <>
      <PageHeader title="Power budget" text="What one unit draws from each supply, and how long a battery lasts. It is an estimate from what you enter.">
        {rails.length > 0 && (
          <Button className="pointer-coarse:h-11" onClick={() => setEditing('new')}>
            <PlusIcon /> Add a rail
          </Button>
        )}
      </PageHeader>
      {rails.length ? (
        <>
          {sources.map((source) => (
            <Figures key={source.id} source={source} isOnly={sources.length === 1} />
          ))}
          <Rails project={project} rails={rails} onEdit={setEditing} />
        </>
      ) : (
        <Empty icon={ZapIcon} title="What powers it?">
          <p className="mb-4">
            Add a battery, a USB port or a regulator to the parts below. With its datasheet values, it makes its supply rail by
            itself. You can also enter a power source without a part.
          </p>
          <Button className="pointer-coarse:h-11" onClick={() => setEditing('new')}>
            <PlusIcon /> Add the power source
          </Button>
        </Empty>
      )}
      <Loads project={project} rails={rails} loads={loads} onMakeRail={makeRail} />
      {editing && (
        <RailForm
          project={project}
          rails={rails}
          loads={loads}
          rail={editing === 'new' ? undefined : editing}
          line={maker}
          onClose={() => {
            setEditing(null)
            setMaker(undefined)
          }}
        />
      )}
    </>
  )
}

function Figures({ source, isOnly }: { source: Rail; isOnly: boolean }) {
  const hours = source.battery_hours
  const lasts = hours !== null ? showDuration(hours) : source.battery_mah ? 'No load yet' : 'No battery'
  const figures = [
    [isOnly ? 'Battery life' : `Battery life, ${source.name}`, lasts, hours !== null && hours >= 48 ? `${Math.round(hours).toLocaleString('en-US')} hours` : ''],
    ['Everything active', showCurrent(source.current_a), `${showPower(source.power_w)} from ${source.name}`],
    ['On average', showCurrent(source.average_a), 'Counts the time asleep'],
  ]
  return (
    <dl aria-label={source.name} className="grid gap-3 sm:grid-cols-3">
      {figures.map(([label, value, note]) => (
        <div key={label} className="rounded-xl border bg-muted/30 p-4">
          <dt className="text-sm text-muted-foreground">{label}</dt>
          <dd className="text-2xl font-semibold tracking-tight">{value}</dd>
          {note && <dd className="text-xs text-muted-foreground wrap-anywhere">{note}</dd>}
        </div>
      ))}
    </dl>
  )
}

const KINDS = { source: 'Power source', linear: 'Linear regulator', switching: 'Switching regulator' }
const STATES = {
  ok: { text: 'text-success', bar: 'bg-success' },
  'nearly-full': { text: 'text-warning', bar: 'bg-warning' },
  over: { text: 'text-destructive', bar: 'bg-destructive' },
  'no-limit': { text: 'text-muted-foreground', bar: '' },
}

function Rails({ project, rails, onEdit }: { project: string; rails: Rail[]; onEdit: (rail: Rail) => void }) {
  const [deleting, setDeleting] = useState<Rail | null>(null)
  const remove = useChange(
    (rail: Rail) => request<{ message: string }>(`projects/${project}/power/rails/${rail.id}`, { method: 'DELETE' }),
    { onSuccess: ({ message }) => void toast.success(message) },
  )
  const feeders = new Set(rails.map(({ fed_by }) => fed_by))
  return (
    <section aria-label="Supply rails" className="space-y-3">
      <h2 className="font-semibold">Supply rails</h2>
      <ul className="divide-y rounded-lg border">
        {railTree(rails).map(({ rail, depth }) => (
          <li key={rail.id} aria-label={rail.name} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 gap-y-2 p-3 pl-4 text-sm md:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)_auto]">
            <div className="min-w-0" style={{ paddingLeft: `${Math.min(depth, 4) * 1.25}rem` }}>
              <p className="font-medium wrap-anywhere">
                {rail.name} {rail.name.replace(/\s/g, '') !== `${rail.voltage_v}V` && <span className="font-normal text-muted-foreground">{rail.voltage_v} V</span>}
              </p>
              <p className="text-xs text-muted-foreground wrap-anywhere">
                {KINDS[rail.kind]}
                {rail.made_by && ` ${rail.made_by}`}
                {rail.fed_by !== null && ` from ${rails.find(({ id }) => id === rail.fed_by)?.name}`}
                {rail.efficiency_percent && `, ${rail.efficiency_percent}% efficient`}
                {rail.battery_mah && `, ${Number(rail.battery_mah).toLocaleString('en-US')} mAh`}
              </p>
            </div>
            <Meter rail={rail} feeder={rails.find(({ id }) => id === rail.fed_by)?.name} />
            {rail.warnings.length > 0 && (
              <ul className="col-span-full space-y-1 text-warning">
                {rail.warnings.map((warning) => (
                  <li key={warning} className="flex items-start gap-1.5">
                    <TriangleAlertIcon className="mt-0.5 size-4 shrink-0" aria-hidden /> {warning}
                  </li>
                ))}
              </ul>
            )}
            <div className="col-start-2 row-start-1 flex md:col-start-3">
              <Button variant="ghost" size="icon" className="pointer-coarse:size-11" aria-label={`Change ${rail.name}`} onClick={() => onEdit(rail)}>
                <PencilIcon />
              </Button>
              <Button
                variant="ghost"
                size="icon"
                className="pointer-coarse:size-11"
                aria-label={`Delete ${rail.name}`}
                title={feeders.has(rail.id) ? 'It feeds another rail' : undefined}
                disabled={feeders.has(rail.id)}
                onClick={() => setDeleting(rail)}
              >
                <Trash2Icon />
              </Button>
            </div>
          </li>
        ))}
      </ul>
      <ConfirmDialog
        open={!!deleting}
        title={`Delete ${deleting?.name}?`}
        text="The parts on it keep their currents, but are on no rail until you choose another one."
        action="Delete rail"
        busy={remove.isPending}
        onConfirm={() => deleting && remove.mutate(deleting, { onSettled: () => setDeleting(null) })}
        onClose={() => setDeleting(null)}
      />
    </section>
  )
}

function Meter({ rail, feeder }: { rail: Rail; feeder?: string }) {
  const { text, bar } = STATES[rail.state]
  const Icon = rail.state === 'ok' ? CheckIcon : TriangleAlertIcon
  const percent = rail.percent === null ? null : Math.round(rail.percent)
  return (
    <div className="col-span-full space-y-1.5 md:col-span-1">
      <div className="flex flex-wrap justify-between gap-x-3">
        <span className="tabular-nums">
          {showCurrent(rail.current_a)}
          {rail.limit_a !== null && <span className="text-muted-foreground"> of {showCurrent(rail.limit_a)}</span>}
        </span>
        <span className={cn('flex items-center gap-1.5', text)}>
          {rail.limit_a === null ? (
            'No limit entered'
          ) : (
            <>
              <Icon className="size-3.5 shrink-0" aria-hidden />
              {percent === null ? `Nothing left on ${feeder}` : rail.state === 'over' ? `Too much: ${percent}%` : rail.state === 'nearly-full' ? `Nearly full: ${percent}%` : `${percent}%`}
            </>
          )}
        </span>
      </div>
      {rail.limit_a !== null && (
        <div className="h-2 overflow-hidden rounded-full bg-muted" aria-hidden>
          <div
            className={cn('h-full rounded-full transition-[width] duration-500 motion-reduce:transition-none', bar)}
            style={{ width: `${Math.min(100, rail.percent ?? 100)}%` }}
          />
        </div>
      )}
      {feeder && rail.limited_by && (
        <p className="text-xs text-muted-foreground">
          {rail.limited_by === 'rating'
            ? 'Limited by the regulator'
            : `Limited by what is left on ${feeder}${rail.max_current_a ? `. The regulator itself can give ${currentInput(rail.max_current_a)}` : ''}`}
        </p>
      )}
      {(rail.heat_w ?? 0) > 0 && rail.current_a > 0 && (
        <p className="text-xs text-muted-foreground">The regulator turns {showPower(rail.heat_w!)} into heat</p>
      )}
    </div>
  )
}

const COLUMNS = 'md:grid-cols-[minmax(0,1fr)_9rem_7rem_7rem_5rem_5.5rem]'

function Loads({ project, rails, loads, onMakeRail }: { project: string; rails: Rail[]; loads: Load[]; onMakeRail: (load: Load) => void }) {
  const passive = loads.filter(isPassive)
  const others = loads.filter((load) => !isPassive(load))
  const blank = others.filter(({ current_a, supply }) => current_a === null && !supply).length
  const lost = loads.filter(({ current_a, rail_id }) => current_a !== null && rail_id === null).length
  const [isOpen, setIsOpen] = useState(() => passive.some(({ current_a }) => current_a !== null))
  const list = (items: Load[], label: string) => (
    <ul aria-label={label} className="divide-y">
      {items.map((load) => (
        <LoadRow key={load.line_id} project={project} rails={rails} load={load} onMakeRail={() => onMakeRail(load)} />
      ))}
    </ul>
  )
  return (
    <section aria-label="What the parts draw" className="space-y-3">
      <div className="space-y-1">
        <h2 className="font-semibold">What each part draws</h2>
        <p className="text-sm text-muted-foreground">
          Per piece, from its datasheet or your own measurement. A number without a unit is in mA. For a part that sleeps, add
          its current asleep and how much of the time it is active.
        </p>
      </div>
      <AddParts project={Number(project)} />
      {rails.length > 0 && (blank > 0 || lost > 0) && (
        <p className="flex items-start gap-1.5 text-sm text-warning">
          <TriangleAlertIcon className="mt-0.5 size-4 shrink-0" aria-hidden />
          {[
            blank > 0 && `${count(blank, 'part')} without a current.`,
            lost > 0 && `${count(lost, 'part')} on no rail, so not counted.`,
          ]
            .filter(Boolean)
            .join(' ')}
        </p>
      )}
      {!loads.length && (
        <Empty icon={ZapIcon} title="No parts yet">
          Add the parts of the project above, or on <Link to={`/projects/${project}`}>its page</Link>.
        </Empty>
      )}
      {others.length > 0 && (
        <div className="rounded-lg border">
          <div aria-hidden className={cn('hidden gap-3 border-b bg-muted/40 py-2 pr-3 pl-4 text-xs text-muted-foreground md:grid', COLUMNS)}>
            <span>Part</span>
            <span>Rail</span>
            <span>Active</span>
            <span>Asleep</span>
            <span>Time active</span>
            <span className="text-right">All pieces</span>
          </div>
          {list(others, 'Parts and their currents')}
        </div>
      )}
      {passive.length > 0 && (
        <details open={isOpen} onToggle={(event) => setIsOpen(event.currentTarget.open)} className="rounded-lg border">
          <summary className="px-4 py-3 text-sm text-muted-foreground">
            {count(passive.length, 'resistor, capacitor or inductor', 'resistors, capacitors and inductors')}, which usually need no current
          </summary>
          <div className="border-t">{list(passive, 'Resistors, capacitors and inductors')}</div>
        </details>
      )}
    </section>
  )
}

function LoadRow({ project, rails, load, onMakeRail }: { project: string; rails: Rail[]; load: Load; onMakeRail: () => void }) {
  // The fields can be filled in faster than they are saved, and a current asleep needs the one while active.
  const change = useChange((values: LoadInput) => saveLoad(project, load.line_id, values), { queue: `load ${load.line_id}` })
  const { known, part_number, supply } = load
  // What gives power has no current of its own to enter: what it takes follows from what it gives.
  const isSupply = !!supply && load.current_a === null
  const made = rails.find(({ id }) => id === supply?.rail_id)
  const isSource = (made?.kind ?? supply?.kind) === 'source'
  // A regulator cannot be on its own rail, nor on one behind it.
  const below = supply?.rail_id ? railsBelow(rails, supply.rail_id) : new Set<number>()
  const label = 'text-xs text-muted-foreground md:hidden'
  return (
    <li className={cn('grid grid-cols-3 items-center gap-3 p-3 pl-4 text-sm', COLUMNS)}>
      <div className="col-span-full min-w-0 md:col-span-1">
        <p className="wrap-anywhere">
          {load.pieces > 1 && <span className="text-muted-foreground">{load.pieces.toLocaleString('en-US')} × </span>}
          {load.component_id ? (
            <Link to={partUrl(load.component_id)} className="font-medium underline-offset-4 hover:underline">
              {part_number}
            </Link>
          ) : load.module_id ? (
            <Link to={`/projects/${load.module_id}`} className="font-medium underline-offset-4 hover:underline">
              {part_number}
            </Link>
          ) : (
            <span className="font-medium">{part_number}</span>
          )}
        </p>
        <p className="truncate text-xs text-muted-foreground">{[load.description, load.note].filter(Boolean).join(' · ')}</p>
        {known && !supply && (
          <Button
            variant="link"
            size="sm"
            className="h-auto justify-start p-0 text-left text-xs whitespace-normal pointer-coarse:py-2"
            aria-label={`Use the current of ${part_number} from ${known.project}`}
            onClick={() => {
              const { rail_id: _rail, ...values } = loadInput({ ...known, rail_id: null })
              change.mutate(values)
            }}
          >
            Use {currentInput(known.current_a)}, as in {known.project}
          </Button>
        )}
      </div>
      {!(isSupply && isSource) && <div className="col-span-2 md:col-span-1">
        <span className={label}>{supply ? 'Fed by' : 'Rail'}</span>
        <NativeSelect
          aria-label={`Rail of ${part_number}`}
          className="pointer-coarse:h-11"
          disabled={!rails.length}
          aria-invalid={(load.current_a !== null || !!supply?.rail_id) && load.rail_id === null}
          value={load.rail_id ?? ''}
          onChange={(event) => change.mutate({ rail_id: event.target.value })}
        >
          <NativeSelectOption value="">Choose…</NativeSelectOption>
          {railTree(rails).filter(({ rail }) => !below.has(rail.id)).map(({ rail }) => (
            <NativeSelectOption key={rail.id} value={rail.id}>
              {rail.name}
            </NativeSelectOption>
          ))}
        </NativeSelect>
      </div>}
      {isSupply ? (
        <SupplyNote
          load={load}
          supply={supply}
          rail={made}
          isSource={isSource}
          onMakeRail={onMakeRail}
          onBringBack={() => change.mutate({ makes_rail: true })}
        />
      ) : <>
      <div className="md:order-last md:text-right">
        <span className={cn(label, 'block')}>All pieces</span>
        <span className="tabular-nums">{load.current_a === null ? '–' : showCurrent(Number(load.current_a) * load.pieces)}</span>
      </div>
      <div>
        <span className={label}>Active</span>
        <SavedInput
          aria-label={`Current of ${part_number}`}
          placeholder="e.g. 20 mA"
          value={currentInput(load.current_a)}
          onSave={(current_a) => change.mutateAsync({ current_a })}
        />
      </div>
      <div>
        <span className={label}>Asleep</span>
        <SavedInput
          aria-label={`Current of ${part_number} asleep`}
          placeholder="0 mA"
          value={currentInput(load.sleep_current_a)}
          onSave={(sleep_current_a) => change.mutateAsync({ sleep_current_a })}
        />
      </div>
      <div>
        <span className={label}>Time active</span>
        <SavedInput
          aria-label={`Percent of the time that ${part_number} is active`}
          placeholder="100%"
          value={load.active_percent === null ? '' : `${load.active_percent}%`}
          onSave={(text) => change.mutateAsync({ active_percent: text.replace(/\s*%$/, '') })}
        />
      </div>
      </>}
    </li>
  )
}

/** What a part gives, or what it still needs to make its rail. */
function SupplyNote({ load, supply, rail, isSource, onMakeRail, onBringBack }: {
  load: Load
  supply: Supply
  rail?: Rail
  isSource: boolean
  onMakeRail: () => void
  onBringBack: () => void
}) {
  const [isFilling, setIsFilling] = useState(false)
  const { part_number, component_id } = load
  const button = (text: string, onClick: () => void) => (
    <Button variant="outline" size="sm" className="h-auto min-h-8 whitespace-normal pointer-coarse:min-h-11" onClick={onClick}>
      <PlugZapIcon /> {text}
    </Button>
  )
  let content
  if (rail) {
    content = (
      <span className="flex items-center gap-1.5 text-muted-foreground">
        <PlugZapIcon className="size-4 shrink-0 text-primary" aria-hidden /> Makes the rail {rail.name}
      </span>
    )
  } else if (!supply.has_values && component_id) {
    content = button(`Fill in what ${part_number} gives`, () => setIsFilling(true))
  } else if (!isSource && load.rail_id === null) {
    content = (
      <span className="text-muted-foreground">
        Choose what feeds it, and it makes {supply.missing.length ? 'a rail' : `a ${supply.rail.name} rail`}.
      </span>
    )
  } else if (supply.missing.length) {
    content = button(`Make the rail of ${part_number}…`, onMakeRail)
  } else {
    content = button(`Make its ${supply.rail.name} rail`, onBringBack)
  }
  return (
    <div className={cn('col-span-full', isSource ? 'md:col-span-5' : 'md:col-span-4')}>
      {content}
      {isFilling && component_id && <FillIn id={component_id} onClose={() => setIsFilling(false)} />}
    </div>
  )
}

function FillIn({ id, onClose }: { id: string; onClose: () => void }) {
  const { data } = usePartData(id)
  // Power sources are never LEDs.
  return data ? <PartValuesForm part={{ id, component_type: 'Others' }} data={data} onClose={onClose} /> : null
}

/** A text that is saved when the field is left or Enter is pressed. It then shows what the app made of it. */
function SavedInput({ value, onSave, ...props }: Omit<ComponentProps<typeof Input>, 'value' | 'onChange'> & { value: string; onSave: (text: string) => Promise<unknown> }) {
  const [text, setText] = useState(value)
  const latest = useRef(value)
  const sent = useRef(value)
  useEffect(() => {
    latest.current = value
    sent.current = value
    setText(value)
  }, [value])
  const save = async () => {
    const wanted = text.trim()
    if (wanted === sent.current) return
    sent.current = wanted
    // What went wrong is shown already. The field goes back to what is saved.
    await onSave(wanted).catch(() => undefined)
    sent.current = latest.current
    setText((now) => (now.trim() === wanted ? latest.current : now))
  }
  return (
    <Input
      {...props}
      autoComplete="off"
      className="pointer-coarse:h-11"
      value={text}
      onChange={(event) => setText(event.target.value)}
      onBlur={() => void save()}
      onKeyDown={(event) => event.key === 'Enter' && void save()}
    />
  )
}
