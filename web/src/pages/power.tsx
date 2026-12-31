import { cn } from 'cn'
import {
  ArrowDownRightIcon,
  ArrowLeftIcon,
  ArrowRightIcon,
  BatteryIcon,
  CheckIcon,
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
import { useEffect, useRef, useState, type ComponentProps } from 'react'
import { Link, useParams } from 'react-router'
import { toast } from 'sonner'

import { BusyButton, ConfirmDialog, Empty, LoadingRows, Page, PageHeader, Problem } from '@/components/common'
import { AddParts } from '@/components/project-add'
import { PowerFlowSection } from '@/components/power-flow'
import { ProjectNav } from '@/components/project-nav'
import { RailForm } from '@/components/rail-form'
import { PartValuesForm } from '@/components/values-form'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select'
import { Switch } from '@/components/ui/switch'
import { request } from '@/lib/api'
import {
  currentInput,
  isPassive,
  loadInput,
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
      <PageHeader title={`Power of ${data.name}`} text="What one unit draws from each supply, and how long a battery lasts. Parts with a power profile fill most of it in by themselves.">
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
      {rails.length > 0 && <Connect project={project} loads={loads} />}
      {rails.length > 0 && <Checks checks={data.checks} />}
      {rails.length ? (
        <>
          {sources.map((source) => (
            <Figures key={source.id} source={source} isOnly={sources.length === 1} />
          ))}
          <PowerFlowSection project={project} targets={{ rail: railId, part: partId }} />
          <Rails project={project} rails={rails} loads={loads} onEdit={setEditing} />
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
      <Parts project={project} rails={rails} loads={loads} onMakeRail={makeRail} />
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

const partId = (line: number) => `part-${line}`
const railId = (rail: number) => `rail-${rail}`

function show(id: string) {
  const target = document.getElementById(id)
  target?.scrollIntoView({ block: 'center' })
  target?.focus({ preventScroll: true })
}

/** Everything that needs attention in one place. Each line leads to its part or rail. */
function Checks({ checks }: { checks: Check[] }) {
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
        {checks.map(({ about, text, line_id, rail_id }) => (
          <li key={`${line_id} ${rail_id} ${text}`} className="wrap-anywhere">
            <button
              type="button"
              aria-label={`Show ${about}`}
              className="font-medium underline-offset-4 hover:underline pointer-coarse:py-1.5"
              onClick={() => show(line_id === null ? railId(rail_id!) : partId(line_id))}
            >
              {about}
            </button>
            : <span className="text-muted-foreground">{text}</span>
          </li>
        ))}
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

function Rails({ project, rails, loads, onEdit }: { project: string; rails: Rail[]; loads: Load[]; onEdit: (rail: Rail) => void }) {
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
              className="relative rounded-xl border bg-card p-3 pl-4 text-sm"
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
                    <li key={`${load.line_id} ${input.key}`} className="rounded-md bg-muted px-2 py-0.5 text-xs">
                      <span className="font-medium">{load.part_number}</span>
                      {input.key && load.inputs.length > 1 && <span className="text-muted-foreground"> {input.label}</span>}
                      <span className="text-muted-foreground tabular-nums"> · {current ? showCurrent(current) : 'no current'}</span>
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

function Parts({ project, rails, loads, onMakeRail }: { project: string; rails: Rail[]; loads: Load[]; onMakeRail: (load: Load) => void }) {
  const passive = loads.filter((load) => isPassive(load) && !load.profile.is_own)
  const others = loads.filter((load) => !passive.includes(load))
  const blank = others.filter((load) => !load.supply && load.inputs.every(({ effective }) => effective.current_a === null)).length
  const [isOpen, setIsOpen] = useState(() => passive.some(({ inputs }) => inputs.some(({ effective }) => effective.current_a !== null)))
  const list = (items: Load[], label: string) => (
    <ul aria-label={label} className="space-y-3">
      {items.map((load) => (
        <PartPower key={load.line_id} project={project} rails={rails} load={load} onMakeRail={() => onMakeRail(load)} />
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
      {!loads.length && (
        <Empty icon={ZapIcon} title="No parts yet">
          Add the parts of the project above, or on <Link to={`/projects/${project}`}>its page</Link>.
        </Empty>
      )}
      {others.length > 0 && list(others, 'Parts and their currents')}
      {passive.length > 0 && (
        <details open={isOpen} onToggle={(event) => setIsOpen(event.currentTarget.open)} className="rounded-lg border">
          <summary className="px-4 py-3 text-sm text-muted-foreground">
            {count(passive.length, 'resistor, capacitor or inductor', 'resistors, capacitors and inductors')}, which usually need no current
          </summary>
          <div className="border-t p-3">{list(passive, 'Resistors, capacitors and inductors')}</div>
        </details>
      )}
    </section>
  )
}

function PartPower({ project, rails, load, onMakeRail }: { project: string; rails: Rail[]; load: Load; onMakeRail: () => void }) {
  const { part_number, supply, profile, inputs, outputs, params } = load
  const isSource = supply?.kind === 'source' && !profile.is_own ? true : outputs.length > 0 && outputs.every(({ kind }) => kind === 'source') && !inputs.some(({ key }) => key)
  const back = `/projects/${project}/power`
  const profileUrl = load.component_id
    ? `/parts/profile?${new URLSearchParams({ id: load.component_id, back })}`
    : load.module_id
      ? `/projects/${load.module_id}/profile?${new URLSearchParams({ back })}`
      : null
  return (
    <li id={partId(load.line_id)} tabIndex={-1} aria-label={part_number} className="space-y-3 rounded-xl border bg-card p-3 pl-4 text-sm">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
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
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          {profile.is_own ? (
            <Badge variant="secondary">{profile.has_script ? 'Profile with a script' : 'Own profile'}</Badge>
          ) : (
            profile.has_values && <Badge variant="outline">From datasheet values</Badge>
          )}
          {profileUrl && (
            <Button asChild variant="ghost" size="sm" className="h-7 pointer-coarse:h-10">
              <Link to={profileUrl} aria-label={`Power profile of ${part_number}`}>
                <SlidersHorizontalIcon /> Power profile
              </Link>
            </Button>
          )}
        </div>
      </div>
      {params.length > 0 && <Params project={project} load={load} />}
      {!isSource && (
        <ul aria-label={`Inputs of ${part_number}`} className="space-y-2">
          {inputs.map((input, index) => (
            <InputRow key={input.key || 'main'} project={project} rails={rails} load={load} input={input} isMain={index === 0} />
          ))}
        </ul>
      )}
      <Outputs project={project} rails={rails} load={load} onMakeRail={onMakeRail} />
      {[...load.problems.map((text) => ['problem', text]), ...load.warnings.map((text) => ['warning', text])].map(([kind, text]) => (
        <p key={text} className={cn('flex items-start gap-1.5', kind === 'problem' ? 'text-destructive' : 'text-warning')}>
          <TriangleAlertIcon className="mt-0.5 size-4 shrink-0" aria-hidden /> {text}
        </p>
      ))}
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

function InputRow({ project, rails, load, input, isMain }: { project: string; rails: Rail[]; load: Load; input: LineInput; isMain: boolean }) {
  // The fields can be filled in faster than they are saved, and a current asleep needs the one while active.
  const change = useChange((values: LoadInput) => saveLoad(project, load.line_id, values, isMain ? '' : input.key), { queue: `load ${load.line_id}` })
  const { part_number, known } = load
  // A regulator cannot be on a rail that it makes, nor on one behind it.
  const made = load.outputs.filter(({ from, rail_id }) => rail_id !== null && (from === input.key || (!from && isMain)))
  const below = new Set(made.flatMap(({ rail_id }) => [...railsBelow(rails, rail_id!)]))
  const name = input.key && load.inputs.length > 1 ? `${input.label} of ${part_number}` : part_number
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
            aria-label={`Use the current of ${part_number} from ${known.project}`}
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

/** A text that is saved when the field is left or Enter is pressed. It then shows what the app made of it. */
function SavedInput({ value, onSave, className, ...props }: Omit<ComponentProps<typeof Input>, 'value' | 'onChange'> & { value: string; onSave: (text: string) => Promise<unknown> }) {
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
      className={cn('pointer-coarse:h-11', className)}
      value={text}
      onChange={(event) => setText(event.target.value)}
      onBlur={() => void save()}
      onKeyDown={(event) => event.key === 'Enter' && void save()}
    />
  )
}
