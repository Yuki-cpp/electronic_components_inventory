import { cn } from 'cn'
import {
  ArrowDownRightIcon,
  ArrowLeftIcon,
  ArrowRightIcon,
  BatteryIcon,
  CheckIcon,
  ChevronDownIcon,
  ChevronsDownUpIcon,
  ChevronsUpDownIcon,
  PencilIcon,
  PlugZapIcon,
  PlusIcon,
  SlidersHorizontalIcon,
  Trash2Icon,
  TriangleAlertIcon,
  WavesIcon,
  WaypointsIcon,
  ZapIcon,
} from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { Link, useLocation, useParams } from 'react-router'
import { toast } from 'sonner'

import { BusyButton, ConfirmDialog, Empty, LoadingRows, Page, PageHeader, Problem } from '@/components/common'
import { Combobox } from '@/components/combobox'
import { AddParts } from '@/components/project-add'
import { HelpButton, MissingNotice } from '@/components/feature-guide'
import { PowerFlowSection } from '@/components/power-flow'
import { ProjectNav } from '@/components/project-nav'
import { RailForm } from '@/components/rail-form'
import { RailWidths } from '@/components/rail-widths'
import { SavedInput } from '@/components/saved-input'
import { JoinButton, SplitButton } from '@/components/split-part'
import { PartValuesForm } from '@/components/values-form'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select'
import { Switch } from '@/components/ui/switch'
import { request } from '@/lib/api'
import { useStored } from '@/lib/hooks'
import {
  currentInput,
  isPassive,
  loadInput,
  nameLoads,
  partId,
  railId,
  railsBelow,
  railTree,
  saveLoad,
  saveParams,
  showCurrent,
  showDuration,
  showPower,
  usePower,
  type Check,
  type LineInput,
  type Load,
  type LoadInput,
  type NamedLoad,
  type PowerBudget,
  type Rail,
  type RailKind,
} from '@/lib/power'
import { useChange, usePartData } from '@/lib/queries'
import { count, joinNames, partUrl } from '@/lib/text'

export function PowerPage() {
  const { id = '' } = useParams()
  const { data, error } = usePower(id)
  return (
    <Page>
      <Link to={`/projects/${id}`} className="-mb-3 inline-flex w-fit items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
        <ArrowLeftIcon className="size-4" aria-hidden /> {data?.name ?? 'The project'}
      </Link>
      {data ? <Budget key={id} project={id} data={data} /> : error ? <Problem error={error} /> : <LoadingRows label="Loading the power budget" />}
    </Page>
  )
}

/** How long the page can take to load everything after it opened. */
const SETTLES_MS = 3000

function Budget({ project, data }: { project: string; data: PowerBudget }) {
  const { rails, loads } = data
  // A rail to change, or 'new'.
  const [editing, setEditing] = useState<Rail | 'new' | null>(null)
  // The part that makes the new rail.
  const [maker, setMaker] = useState<Load>()
  const sources = rails.filter(({ kind }) => kind === 'source')
  const named = useMemo(() => nameLoads(loads), [loads])
  const names = useMemo(() => new Map(named.map(({ load, name }) => [load.line_id, name])), [named])
  // The parts whose panel only shows its title.
  const [minimized, setMinimized] = useStored<number[]>(`power-minimized-${project}`, [])
  const [showsPassive, setShowsPassive] = useState(() => loads.some((load) => isFoldedAway(load) && load.inputs.some(({ effective }) => effective.current_a !== null)))
  // Where to go once the page shows it. Each is a new object, so that going to the same part twice works.
  const [target, setTarget] = useState<{ id: string } | null>(null)
  const goToRail = (rail: number) => setTarget({ id: railId(rail) })
  const goToPart = (line: number) => {
    if (minimized.includes(line)) setMinimized(minimized.filter((one) => one !== line))
    const load = loads.find(({ line_id }) => line_id === line)
    if (load && isFoldedAway(load)) setShowsPassive(true)
    setTarget({ id: partId(line) })
  }
  useEffect(() => {
    if (!target) return
    // After the page went to its top, as it does when it opens.
    const frame = requestAnimationFrame(() => show(target.id))
    // What loads later above it, such as the flow, moves it away again. The first touch of the user ends this.
    const observer = new ResizeObserver(() => document.getElementById(target.id)?.scrollIntoView({ block: 'start' }))
    observer.observe(document.body)
    const stop = () => observer.disconnect()
    const timer = setTimeout(stop, SETTLES_MS)
    const events = ['wheel', 'touchstart', 'pointerdown', 'keydown'] as const
    for (const event of events) window.addEventListener(event, stop, { passive: true })
    return () => {
      cancelAnimationFrame(frame)
      clearTimeout(timer)
      stop()
      for (const event of events) window.removeEventListener(event, stop)
    }
  }, [target])
  // A link such as from the block diagram or the parts list ends with the part or rail.
  const { hash, key } = useLocation()
  useEffect(() => {
    const [, kind, number] = /^#(part|rail)-(\d+)$/.exec(hash) ?? []
    if (kind === 'part') goToPart(Number(number))
    else if (kind === 'rail') goToRail(Number(number))
    // Only when such a link is followed, not when the data changes.
  }, [hash, key])
  const makeRail = (load: Load) => {
    setMaker(load)
    setEditing('new')
  }
  return (
    <>
      <PageHeader title={`Power of ${data.name}`} text="What one unit draws from each supply, and how long a battery lasts. Parts with a power profile fill most of it in by themselves.">
        <HelpButton feature="power" project={project} />
        <Button asChild variant="outline" className="pointer-coarse:h-11">
          <Link to={`/projects/${project}/supply-designer`}>
            <WaypointsIcon /> Design the supply
          </Link>
        </Button>
        {rails.length > 0 && (
          <Button className="pointer-coarse:h-11" onClick={() => setEditing('new')}>
            <PlusIcon /> Add a rail
          </Button>
        )}
      </PageHeader>
      <ProjectNav project={project} counts={{ Power: data.checks.length }} />
      <Problem error={data.problems.length ? data.problems : null} />
      <MissingNotice feature="power" project={project} />
      {loads.length > 0 && (
        <FindPart
          named={named}
          minimized={minimized}
          onGo={goToPart}
          onMinimizeAll={(isOn) => setMinimized(isOn ? loads.map(({ line_id }) => line_id) : [])}
        />
      )}
      {rails.length > 0 && <Connect project={project} loads={loads} />}
      {rails.length > 0 && <Checks checks={data.checks} names={names} onRail={goToRail} onPart={goToPart} />}
      {rails.length ? (
        <>
          {sources.map((source) => (
            <Figures key={source.id} source={source} isOnly={sources.length === 1} />
          ))}
          <PowerFlowSection project={project} targets={{ rail: goToRail, part: goToPart }} />
          <Rails project={project} rails={rails} loads={loads} names={names} onEdit={setEditing} onPart={goToPart} />
          <RailWidths project={project} />
        </>
      ) : (
        <Empty icon={ZapIcon} title="What powers it?">
          <p className="mb-4">
            Add a battery, a USB port or a regulator to the parts below. With its datasheet values or a power profile, it makes its supply rail by
            itself. You can also enter a power source without a part, or let the app design the supply from what the parts need.
          </p>
          <Button className="pointer-coarse:h-11" onClick={() => setEditing('new')}>
            <PlusIcon /> Add the power source
          </Button>
        </Empty>
      )}
      <Parts
        project={project}
        rails={rails}
        named={named}
        minimized={minimized}
        showsPassive={showsPassive}
        onShowPassive={setShowsPassive}
        onMinimize={(line, isOn) => setMinimized(isOn ? [...minimized, line] : minimized.filter((one) => one !== line))}
        onGo={goToPart}
        onMakeRail={makeRail}
      />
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

/** Puts the inputs on the rails that suit them, where there is no choice to make. */
function Connect({ project, loads }: { project: string; loads: Load[] }) {
  const connect = useChange(() => request<{ message: string }>(`projects/${project}/power/connect`, { method: 'POST' }), {
    onSuccess: ({ message }) => void toast.success(message),
  })
  const ready = loads.filter(({ inputs }) => inputs.some(({ rail_id, fitting }) => rail_id === null && fitting.length === 1))
  if (!ready.length) return null
  return (
    <section aria-label="Connect the power" className="flex flex-wrap items-center justify-between gap-3 rounded-xl border bg-card p-4 text-sm">
      <p className="min-w-0 flex-1 basis-64 wrap-anywhere">
        Only one rail suits the voltage of {joinNames(ready.map(({ part_number }) => part_number))}.
        <span className="block text-muted-foreground">The app can choose it for you. Regulators then make their rails, which can suit more parts.</span>
      </p>
      <BusyButton className="pointer-coarse:h-11" busy={connect.isPending} onClick={() => connect.mutate(undefined)}>
        <PlugZapIcon /> Connect what fits
      </BusyButton>
    </section>
  )
}

function show(id: string) {
  const target = document.getElementById(id)
  // The panels leave room for what stays at the top of the page, in their scroll margin.
  target?.scrollIntoView({ block: 'start' })
  target?.focus({ preventScroll: true })
}

/** What marks the panel that the page just went to. */
const TARGET = 'scroll-mt-36 outline-none focus:border-primary focus:ring-[3px] focus:ring-ring/50 md:scroll-mt-20'

/** Stays at the top of the page, to go to any part from anywhere. */
function FindPart({ named, minimized, onGo, onMinimizeAll }: { named: NamedLoad[]; minimized: number[]; onGo: (line: number) => void; onMinimizeAll: (isOn: boolean) => void }) {
  const [text, setText] = useState('')
  const options = named.map(({ load, name }) => ({ line: load.line_id, text: [load.pieces > 1 ? `${load.pieces} × ${name}` : name, load.description].filter(Boolean).join(' · ') }))
  const go = (line: number) => {
    setText('')
    onGo(line)
  }
  const areAll = named.every(({ load }) => minimized.includes(load.line_id))
  return (
    <div role="group" aria-label="The parts on this page" className="sticky top-14 z-10 -mx-2 flex items-center gap-2 bg-background px-2 py-2 md:top-0">
      <Combobox
        aria-label="Go to a part"
        placeholder="Go to a part…"
        className="max-w-md min-w-0 flex-1"
        value={text}
        options={options.map((option) => option.text)}
        onChange={(next) => {
          const chosen = options.find((option) => option.text === next)
          if (chosen) go(chosen.line)
          else setText(next)
        }}
        onKeyDown={(event) => {
          if (event.key !== 'Enter') return
          const words = text.toLowerCase().split(/\s+/).filter(Boolean)
          const first = words.length ? options.find((option) => words.every((word) => option.text.toLowerCase().includes(word))) : undefined
          if (first) go(first.line)
        }}
      />
      <Button variant="outline" className="pointer-coarse:h-11" onClick={() => onMinimizeAll(!areAll)}>
        {areAll ? <ChevronsUpDownIcon /> : <ChevronsDownUpIcon />} {areAll ? 'Expand all' : 'Minimize all'}
      </Button>
    </div>
  )
}

/** Everything that needs attention in one place. Each line leads to its part or rail. */
function Checks({ checks, names, onRail, onPart }: { checks: Check[]; names: Map<number, string>; onRail: (rail: number) => void; onPart: (line: number) => void }) {
  if (!checks.length)
    return (
      <p className="flex items-center gap-1.5 text-sm text-success">
        <CheckIcon className="size-4 shrink-0" aria-hidden /> No problems found with the rails and voltages.
      </p>
    )
  return (
    <section aria-label="What needs attention" className="rounded-xl border border-warning/40 bg-warning/8 p-4 text-sm">
      <h2 className="flex items-center gap-2 font-semibold">
        <TriangleAlertIcon className="size-4 shrink-0 text-warning" aria-hidden /> What needs attention
      </h2>
      <ul className="mt-2 space-y-1.5">
        {checks.map(({ about, text, line_id, rail_id }) => {
          const name = (line_id !== null && names.get(line_id)) || about
          return (
            <li key={`${line_id} ${rail_id} ${text}`} className="wrap-anywhere">
              <button
                type="button"
                aria-label={`Show ${name}`}
                className="font-medium underline-offset-4 hover:underline pointer-coarse:py-1.5"
                onClick={() => (line_id === null ? onRail(rail_id!) : onPart(line_id))}
              >
                {name}
              </button>
              : <span className="text-muted-foreground">{text}</span>
            </li>
          )
        })}
      </ul>
    </section>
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

const KINDS = { source: 'Power source', linear: 'Linear regulator', switching: 'Switching regulator', passthrough: 'Passed on by' }
const STATES = {
  ok: { text: 'text-success', bar: 'bg-success' },
  'nearly-full': { text: 'text-warning', bar: 'bg-warning' },
  over: { text: 'text-destructive', bar: 'bg-destructive' },
  'no-limit': { text: 'text-muted-foreground', bar: '' },
}

/** What is on a rail: the inputs of the parts, with what they draw. */
function onRail(rail: Rail, rails: Rail[], loads: Load[]) {
  return loads.flatMap((load) =>
    load.inputs
      .filter(({ rail_id }) => rail_id === rail.id)
      .map((input) => {
        // What a regulator or a pin gives to others, it takes from here too.
        const made = load.outputs.filter(({ from }) => from === input.key || (!from && input === load.inputs[0]))
        const passed = made.reduce((sum, { rail_id }) => sum + (rails.find(({ id }) => id === rail_id)?.taken_a ?? 0), 0)
        return { load, input, current: Number(input.effective.current_a ?? 0) * load.pieces + passed }
      }),
  )
}

interface RailsProps {
  project: string
  rails: Rail[]
  loads: Load[]
  names: Map<number, string>
  onEdit: (rail: Rail) => void
  onPart: (line: number) => void
}

function Rails({ project, rails, loads, names, onEdit, onPart }: RailsProps) {
  const [deleting, setDeleting] = useState<Rail | null>(null)
  const remove = useChange(
    (rail: Rail) => request<{ message: string }>(`projects/${project}/power/rails/${rail.id}`, { method: 'DELETE' }),
    { onSuccess: ({ message }) => void toast.success(message) },
  )
  const feeders = new Set(rails.map(({ fed_by }) => fed_by))
  return (
    <section aria-label="Supply rails" className="space-y-3">
      <h2 className="font-semibold">Supply rails</h2>
      <ul className="space-y-2">
        {railTree(rails).map(({ rail, depth }) => {
          const users = onRail(rail, rails, loads)
          return (
            <li
              key={rail.id}
              id={railId(rail.id)}
              tabIndex={-1}
              aria-label={rail.name}
              className={cn('relative rounded-xl border bg-card p-3 pl-4 text-sm', TARGET)}
              style={{ marginLeft: `${Math.min(depth, 4) * 1.5}rem` }}
            >
              {depth > 0 && <span aria-hidden className="absolute top-1/2 -left-4 h-px w-3 bg-border" />}
              <div className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 gap-y-2 md:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)_auto]">
                <div className="min-w-0">
                  <p className="flex items-center gap-2 font-medium wrap-anywhere">
                    <RailIcon kind={rail.kind} />
                    {rail.name} {rail.name.replace(/\s/g, '') !== `${rail.voltage_v}V` && <span className="font-normal text-muted-foreground">{rail.voltage_v} V</span>}
                  </p>
                  <p className="text-xs text-muted-foreground wrap-anywhere">
                    {rail.kind === 'passthrough' && !rail.made_by ? 'Passed on' : KINDS[rail.kind]}
                    {rail.made_by && ` ${rail.made_by}`}
                    {rail.fed_by !== null && ` from ${rails.find(({ id }) => id === rail.fed_by)?.name}`}
                    {rail.efficiency_percent && `, ${rail.efficiency_percent}% efficient`}
                    {rail.battery_mah && `, ${Number(rail.battery_mah).toLocaleString('en-US')} mAh`}
                  </p>
                </div>
                <Meter rail={rail} feeder={rails.find(({ id }) => id === rail.fed_by)?.name} />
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
              </div>
              {rail.warnings.length > 0 && (
                <ul className="mt-2 space-y-1 text-warning">
                  {rail.warnings.map((warning) => (
                    <li key={warning} className="flex items-start gap-1.5">
                      <TriangleAlertIcon className="mt-0.5 size-4 shrink-0" aria-hidden /> {warning}
                    </li>
                  ))}
                </ul>
              )}
              {users.length > 0 && (
                <ul aria-label={`On ${rail.name}`} className="mt-2 flex flex-wrap gap-1.5">
                  {users.map(({ load, input, current }) => (
                    <li key={`${load.line_id} ${input.key}`}>
                      <button
                        type="button"
                        title="Go to its power settings"
                        className="rounded-md bg-muted px-2 py-0.5 text-left text-xs outline-none wrap-anywhere hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50 pointer-coarse:py-2"
                        onClick={() => onPart(load.line_id)}
                      >
                        {load.pieces > 1 && <span className="text-muted-foreground">{load.pieces.toLocaleString('en-US')} × </span>}
                        <span className="font-medium">{names.get(load.line_id)}</span>
                        {input.key && load.inputs.length > 1 && <span className="text-muted-foreground"> {input.label}</span>}
                        <span className="text-muted-foreground tabular-nums"> · {current ? showCurrent(current) : 'no current'}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </li>
          )
        })}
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

function RailIcon({ kind }: { kind: RailKind }) {
  const Icon = kind === 'source' ? BatteryIcon : kind === 'switching' ? WavesIcon : kind === 'passthrough' ? ArrowRightIcon : ArrowDownRightIcon
  return <Icon className="size-4 shrink-0 text-primary" aria-hidden />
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
            ? `Limited by ${rail.kind === 'passthrough' ? 'what makes it' : 'the regulator'}`
            : `Limited by what is left on ${feeder}${rail.max_current_a ? `. ${rail.kind === 'passthrough' ? 'What makes it' : 'The regulator itself'} can give ${currentInput(rail.max_current_a)}` : ''}`}
        </p>
      )}
      {(rail.heat_w ?? 0) > 0 && rail.current_a > 0 && (
        <p className="text-xs text-muted-foreground">{rail.kind === 'passthrough' ? 'It' : 'The regulator'} turns {showPower(rail.heat_w!)} into heat</p>
      )}
    </div>
  )
}

/** Whether a part is among those at the end, which usually need no current. */
const isFoldedAway = (load: Load) => isPassive(load) && !load.profile.is_own

interface PartsProps {
  project: string
  rails: Rail[]
  named: NamedLoad[]
  minimized: number[]
  showsPassive: boolean
  onShowPassive: (isOpen: boolean) => void
  onMinimize: (line: number, isOn: boolean) => void
  onGo: (line: number) => void
  onMakeRail: (load: Load) => void
}

function Parts({ project, rails, named, minimized, showsPassive, onShowPassive, onMinimize, onGo, onMakeRail }: PartsProps) {
  const passive = named.filter(({ load }) => isFoldedAway(load))
  const others = named.filter(({ load }) => !isFoldedAway(load))
  const blank = others.filter(({ load }) => !load.supply && load.inputs.every(({ effective }) => effective.current_a === null)).length
  const list = (items: NamedLoad[], label: string) => (
    <ul aria-label={label} className="space-y-3">
      {items.map((one) => (
        <PartPower
          key={one.load.line_id}
          {...one}
          project={project}
          rails={rails}
          isMinimized={minimized.includes(one.load.line_id)}
          onMinimize={(isOn) => onMinimize(one.load.line_id, isOn)}
          onGo={onGo}
          onMakeRail={() => onMakeRail(one.load)}
        />
      ))}
    </ul>
  )
  return (
    <section aria-label="What the parts draw" className="space-y-3">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1 basis-80 space-y-1">
          <h2 className="font-semibold">The parts</h2>
          <p className="text-sm text-muted-foreground">
            Choose the rail of each input. What a part draws comes from its power profile, or from what you type, per piece. A number without a unit is in mA.
          </p>
        </div>
        <AddParts project={Number(project)} />
      </div>
      {rails.length > 0 && blank > 0 && (
        <p className="flex items-start gap-1.5 text-sm text-warning">
          <TriangleAlertIcon className="mt-0.5 size-4 shrink-0" aria-hidden />
          {count(blank, 'part')} without a current.
        </p>
      )}
      {!named.length && (
        <Empty icon={ZapIcon} title="No parts yet">
          Add the parts of the project above, or on <Link to={`/projects/${project}`}>its page</Link>.
        </Empty>
      )}
      {others.length > 0 && list(others, 'Parts and their currents')}
      {passive.length > 0 && (
        <details open={showsPassive} onToggle={(event) => onShowPassive(event.currentTarget.open)} className="rounded-lg border">
          <summary className="px-4 py-3 text-sm text-muted-foreground">
            {count(passive.length, 'resistor, capacitor or inductor', 'resistors, capacitors and inductors')}, which usually need no current
          </summary>
          <div className="border-t p-3">{list(passive, 'Resistors, capacitors and inductors')}</div>
        </details>
      )}
    </section>
  )
}

interface PartProps extends NamedLoad {
  project: string
  rails: Rail[]
  isMinimized: boolean
  onMinimize: (isOn: boolean) => void
  onGo: (line: number) => void
  onMakeRail: () => void
}

/** What a minimized panel still tells: its rails with what is drawn there, and the rails it makes. */
function inShort({ inputs, outputs, pieces }: Load, rails: Rail[], isSource: boolean) {
  const nameOf = (rail: number | null) => rails.find(({ id }) => id === rail)?.name
  const taken = inputs.map(({ rail_id, effective }) => {
    const current = Number(effective.current_a ?? 0) * pieces
    return [nameOf(rail_id) ?? 'On no rail', current ? showCurrent(current) : ''].filter(Boolean).join(': ')
  })
  const made = outputs.flatMap(({ rail_id }) => nameOf(rail_id) ?? [])
  return [...(isSource ? [] : taken), made.length ? `makes ${joinNames(made)}` : ''].filter(Boolean).join(' · ')
}

function PartPower({ project, rails, load, name, first, isMinimized, onMinimize, onGo, onMakeRail }: PartProps) {
  const { part_number, supply, profile, inputs, outputs, params } = load
  const isSource = supply?.kind === 'source' && !profile.is_own ? true : outputs.length > 0 && outputs.every(({ kind }) => kind === 'source') && !inputs.some(({ key }) => key)
  const back = `/projects/${project}/power`
  const profileUrl = load.component_id
    ? `/parts/profile?${new URLSearchParams({ id: load.component_id, back })}`
    : load.module_id
      ? `/projects/${load.module_id}/profile?${new URLSearchParams({ back })}`
      : null
  return (
    <li id={partId(load.line_id)} tabIndex={-1} aria-label={name} className={cn('space-y-3 rounded-xl border bg-card p-3 text-sm', TARGET)}>
      <div className="flex flex-wrap items-start gap-2">
        <Button
          variant="ghost"
          size="icon-sm"
          className="pointer-coarse:size-10"
          aria-expanded={!isMinimized}
          aria-label={`Settings of ${name}`}
          title={isMinimized ? 'Expand' : 'Minimize'}
          onClick={() => onMinimize(!isMinimized)}
        >
          <ChevronDownIcon className={cn('transition-transform motion-reduce:transition-none', isMinimized && '-rotate-90')} />
        </Button>
        <div className="min-w-0 flex-1 basis-40">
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
            {name !== part_number && <span className="text-muted-foreground">{name.slice(part_number.length)}</span>}
          </p>
          <p className={cn('text-xs text-muted-foreground', isMinimized ? 'wrap-anywhere tabular-nums' : 'truncate')}>
            {isMinimized ? inShort(load, rails, isSource) : [load.description, load.note].filter(Boolean).join(' · ')}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          {profile.is_own ? (
            <Badge variant="secondary">{profile.has_script ? 'Profile with a script' : 'Own profile'}</Badge>
          ) : (
            profile.has_values && <Badge variant="outline">From datasheet values</Badge>
          )}
          {isMinimized && load.problems.length + load.warnings.length > 0 && (
            <span className="flex items-center gap-1 text-xs text-warning">
              <TriangleAlertIcon className="size-4 shrink-0" aria-hidden /> {count(load.problems.length + load.warnings.length, 'warning')}
            </span>
          )}
          {load.pieces > 1 && <SplitButton project={project} rails={rails} load={load} name={name} hasInput={!isSource} onDone={onGo} />}
          {first && <JoinButton project={project} load={load} name={name} first={first} onDone={onGo} />}
          {profileUrl && (
            <Button asChild variant="ghost" size="sm" className="h-7 pointer-coarse:h-10">
              <Link to={profileUrl} aria-label={`Power profile of ${part_number}`}>
                <SlidersHorizontalIcon /> Power profile
              </Link>
            </Button>
          )}
        </div>
      </div>
      {!isMinimized && (
        <>
          {params.length > 0 && <Params project={project} load={load} />}
          {!isSource && (
            <ul aria-label={`Inputs of ${part_number}`} className="space-y-2">
              {inputs.map((input, index) => (
                <InputRow key={input.key || 'main'} project={project} rails={rails} load={load} partName={name} input={input} isMain={index === 0} />
              ))}
            </ul>
          )}
          <Outputs project={project} rails={rails} load={load} onMakeRail={onMakeRail} />
          {[...load.problems.map((text) => ['problem', text]), ...load.warnings.map((text) => ['warning', text])].map(([kind, text]) => (
            <p key={text} className={cn('flex items-start gap-1.5', kind === 'problem' ? 'text-destructive' : 'text-warning')}>
              <TriangleAlertIcon className="mt-0.5 size-4 shrink-0" aria-hidden /> {text}
            </p>
          ))}
        </>
      )}
    </li>
  )
}

/** What this project chooses for the parameters of a part. */
function Params({ project, load }: { project: string; load: Load }) {
  const change = useChange((params: Record<string, string>) => saveParams(project, load.line_id, params), { queue: `params ${load.line_id}` })
  // Only the one that changed, because the others may still be on their way. An empty one goes back to its default.
  const save = (key: string, value: string) => change.mutateAsync({ [key]: value })
  return (
    <div className="flex flex-wrap gap-3 rounded-lg bg-muted/40 p-2.5">
      {load.params.map((param) => (
        <label key={param.key} className="grid min-w-36 flex-1 basis-36 gap-1 text-xs text-muted-foreground" title={param.hint || undefined}>
          {param.label || param.key}
          {param.kind === 'choice' ? (
            <NativeSelect className="h-8 py-1 pointer-coarse:h-11" value={param.value || param.default || param.choices[0]} onChange={(event) => void save(param.key, event.target.value)}>
              {param.choices.map((choice) => (
                <NativeSelectOption key={choice} value={choice}>
                  {choice}
                </NativeSelectOption>
              ))}
            </NativeSelect>
          ) : param.kind === 'flag' ? (
            <span className="flex h-8 items-center gap-2 text-sm text-foreground pointer-coarse:h-11">
              <Switch
                aria-label={param.label || param.key}
                checked={['yes', 'true', 'on', '1'].includes((param.value || param.default).toLowerCase())}
                onCheckedChange={(checked) => void save(param.key, checked ? 'yes' : 'no')}
              />
              {['yes', 'true', 'on', '1'].includes((param.value || param.default).toLowerCase()) ? 'Yes' : 'No'}
            </span>
          ) : (
            <SavedInput
              aria-label={`${param.label || param.key} of ${load.part_number}`}
              className="h-8 pointer-coarse:h-11"
              placeholder={param.default ? `${param.default}, the default` : param.hint || 'Enter a value'}
              value={param.value}
              onSave={(text) => save(param.key, text)}
            />
          )}
        </label>
      ))}
    </div>
  )
}

const INPUT_GRID = 'grid grid-cols-2 items-end gap-2 sm:grid-cols-[minmax(0,1.2fr)_minmax(0,1.3fr)_repeat(3,minmax(0,1fr))]'

function InputRow({ project, rails, load, partName, input, isMain }: { project: string; rails: Rail[]; load: Load; partName: string; input: LineInput; isMain: boolean }) {
  // The fields can be filled in faster than they are saved, and a current asleep needs the one while active.
  const change = useChange((values: LoadInput) => saveLoad(project, load.line_id, values, isMain ? '' : input.key), { queue: `load ${load.line_id}` })
  const { known } = load
  // A regulator cannot be on a rail that it makes, nor on one behind it.
  const made = load.outputs.filter(({ from, rail_id }) => rail_id !== null && (from === input.key || (!from && isMain)))
  const below = new Set(made.flatMap(({ rail_id }) => [...railsBelow(rails, rail_id!)]))
  const name = input.key && load.inputs.length > 1 ? `${input.label} of ${partName}` : partName
  const fromProfile = input.profile.current_a
  const label = 'text-xs text-muted-foreground'
  const range = input.min_v || input.max_v ? `${input.min_v ?? '…'} to ${input.max_v ?? '…'} V` : ''
  return (
    <li className="rounded-lg border p-2.5">
      <div className={INPUT_GRID}>
        <div className="col-span-2 min-w-0 sm:col-span-1">
          <p className="font-medium wrap-anywhere">{input.key ? input.label : 'Supply'}</p>
          <p className="text-xs text-muted-foreground">
            {[input.key && input.key !== input.label && input.key, range].filter(Boolean).join(' · ') || (isMain ? 'Its main input' : '')}
          </p>
        </div>
        <label className={cn('col-span-2 grid gap-1 sm:col-span-1', label)}>
          From the rail
          <NativeSelect
            aria-label={`Rail of ${name}`}
            className="h-8 py-1 pointer-coarse:h-11"
            disabled={!rails.length}
            aria-invalid={(input.effective.current_a !== null || made.length > 0) && input.rail_id === null}
            value={input.rail_id ?? ''}
            onChange={(event) => change.mutate({ rail_id: event.target.value })}
          >
            <NativeSelectOption value="">Choose…</NativeSelectOption>
            {railTree(rails)
              .filter(({ rail }) => !below.has(rail.id))
              .map(({ rail }) => (
                <NativeSelectOption key={rail.id} value={rail.id}>
                  {rail.name}
                </NativeSelectOption>
              ))}
          </NativeSelect>
        </label>
        <label className={cn('grid gap-1', label)}>
          Active
          <SavedInput
            aria-label={`Current of ${name}`}
            className="h-8 pointer-coarse:h-11"
            placeholder={fromProfile ? currentInput(fromProfile) : 'e.g. 20 mA'}
            value={currentInput(input.typed.current_a)}
            onSave={(current_a) => change.mutateAsync({ current_a })}
          />
        </label>
        <label className={cn('grid gap-1', label)}>
          Asleep
          <SavedInput
            aria-label={`Current of ${name} asleep`}
            className="h-8 pointer-coarse:h-11"
            placeholder={input.profile.sleep_current_a ? currentInput(input.profile.sleep_current_a) : '0 mA'}
            value={currentInput(input.typed.sleep_current_a)}
            onSave={(sleep_current_a) => change.mutateAsync({ sleep_current_a })}
          />
        </label>
        <label className={cn('grid gap-1', label)}>
          Time active
          <SavedInput
            aria-label={`Percent of the time that ${name} is active`}
            className="h-8 pointer-coarse:h-11"
            placeholder={input.profile.active_percent ? `${input.profile.active_percent}%` : '100%'}
            value={input.typed.active_percent === null ? '' : `${input.typed.active_percent}%`}
            onSave={(text) => change.mutateAsync({ active_percent: text.replace(/\s*%$/, '') })}
          />
        </label>
      </div>
      <p className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
        <span className="tabular-nums">
          All pieces: {input.effective.current_a === null ? '–' : showCurrent(Number(input.effective.current_a) * load.pieces)}
        </span>
        {input.is_typed && fromProfile && (
          <Button
            variant="link"
            size="sm"
            className="h-auto p-0 text-xs pointer-coarse:py-2"
            onClick={() => change.mutate({ current_a: '', sleep_current_a: '', active_percent: '' })}
          >
            Use {currentInput(fromProfile)} from its profile
          </Button>
        )}
        {!input.is_typed && fromProfile && <span>From its profile</span>}
        {isMain && known && !fromProfile && input.typed.current_a === null && (
          <Button
            variant="link"
            size="sm"
            className="h-auto justify-start p-0 text-left text-xs whitespace-normal pointer-coarse:py-2"
            aria-label={`Use the current of ${partName} from ${known.project}`}
            onClick={() => {
              const { rail_id: _rail, ...values } = loadInput({ ...known, rail_id: null })
              change.mutate(values)
            }}
          >
            Use {currentInput(known.current_a)}, as in {known.project}
          </Button>
        )}
      </p>
    </li>
  )
}

/** The rails that a part makes, or what it still needs for that. */
function Outputs({ project, rails, load, onMakeRail }: { project: string; rails: Rail[]; load: Load; onMakeRail: () => void }) {
  const change = useChange((values: LoadInput) => saveLoad(project, load.line_id, values), { queue: `load ${load.line_id}` })
  const [isFilling, setIsFilling] = useState(false)
  const { part_number, component_id, supply, outputs } = load
  const button = (text: string, onClick: () => void) => (
    <Button variant="outline" size="sm" className="h-auto min-h-8 whitespace-normal pointer-coarse:min-h-11" onClick={onClick}>
      <PlugZapIcon /> {text}
    </Button>
  )
  const rows = outputs.map((output, index) => {
    // Of several, only those that this project uses.
    if (outputs.length > 1 && !output.is_used) return null
    const made = rails.find(({ id }) => id === output.rail_id)
    const fromInput = load.inputs.find(({ key }) => key === output.from) ?? load.inputs[0]
    let content
    if (made) {
      content = (
        <span className="flex items-center gap-1.5">
          <PlugZapIcon className="size-4 shrink-0 text-primary" aria-hidden /> Makes the rail <b className="font-medium">{made.name}</b>
        </span>
      )
    } else if (output.kind !== 'source' && fromInput && fromInput.rail_id === null) {
      const what = output.missing.length ? 'a rail' : `a ${output.rail.name} rail`
      content = (
        <span className="text-muted-foreground">
          {fromInput === load.inputs[0]
            ? `Choose what feeds it, and it makes ${what}.`
            : `Choose the rail of ${fromInput.label || fromInput.key}, and it makes ${what}.`}
        </span>
      )
    } else if (output.missing.length) {
      content = (
        <span className="flex flex-wrap items-center gap-2">
          <span className="text-muted-foreground">To make its rail, it needs: {joinNames(output.missing).toLowerCase()}.</span>
          {index === 0 && button(`Make the rail of ${part_number} by hand…`, onMakeRail)}
        </span>
      )
    } else {
      content = button(`Make its ${output.rail.name} rail`, () => change.mutate({ makes_rail: true, output_key: output.key }))
    }
    return (
      <li key={output.key} className="flex flex-wrap items-center gap-2">
        {outputs.length > 1 && output.label !== made?.name && <span className="text-xs font-medium text-muted-foreground">{output.label}:</span>}
        {content}
      </li>
    )
  })
  if (!outputs.length && supply && !supply.has_values && component_id) {
    return (
      <div className="flex flex-wrap gap-2">
        {button(`Fill in what ${part_number} gives`, () => setIsFilling(true))}
        {isFilling && <FillIn id={component_id} onClose={() => setIsFilling(false)} />}
      </div>
    )
  }
  if (!rows.length) return null
  return (
    <div className="space-y-2.5">
      {outputs.length > 1 && <UsedOutputs project={project} load={load} />}
      {rows.some(Boolean) && (
        <ul aria-label={`Outputs of ${part_number}`} className="space-y-1.5">
          {rows}
        </ul>
      )}
    </div>
  )
}

/** Which of its outputs this project uses. The others make no rail, and are left out of the page. */
function UsedOutputs({ project, load }: { project: string; load: Load }) {
  const change = useChange(
    (keys: string[]) => request(`projects/${project}/power/outputs/${load.line_id}`, { method: 'PUT', body: { outputs: keys } }),
    { queue: `load ${load.line_id}` },
  )
  const saved = load.outputs.filter(({ is_used }) => is_used).map(({ key }) => key)
  // Shown at once, so that several can be ticked in a row.
  const [ticked, setTicked] = useState<string[] | null>(null)
  const used = ticked ?? saved
  const choose = (keys: string[]) => {
    setTicked(keys)
    change.mutate(keys, { onSettled: () => setTicked(null) })
  }
  return (
    <fieldset className="rounded-lg border p-2.5">
      <legend className="px-1 text-xs text-muted-foreground">
        Outputs that this project uses, {used.length} of {load.outputs.length}
      </legend>
      <div className="flex flex-wrap gap-1.5">
        {load.outputs.map(({ key, label }) => (
          <label
            key={key}
            className="flex min-h-8 cursor-pointer items-center gap-2 rounded-md border px-2.5 py-1 text-xs has-checked:border-primary has-checked:bg-primary/8 has-focus-visible:ring-[3px] has-focus-visible:ring-ring/50 pointer-coarse:min-h-11"
          >
            <input
              type="checkbox"
              className="size-3.5 accent-primary"
              aria-label={`Use ${label} of ${load.part_number}`}
              checked={used.includes(key)}
              onChange={(event) => choose(event.target.checked ? [...used, key] : used.filter((one) => one !== key))}
            />
            <span className="wrap-anywhere">{label}</span>
          </label>
        ))}
      </div>
    </fieldset>
  )
}

function FillIn({ id, onClose }: { id: string; onClose: () => void }) {
  const { data } = usePartData(id)
  // Power sources are never LEDs.
  return data ? <PartValuesForm part={{ id, component_type: 'Others' }} data={data} onClose={onClose} /> : null
}
