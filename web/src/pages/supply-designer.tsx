/** The supply designer: from a power source and the voltages that a project needs to a few ways to make them, side by side. */
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { cn } from 'cn'
import { ArrowLeftIcon, CheckIcon, CopyIcon, InfoIcon, PlusIcon, ReceiptTextIcon, TriangleAlertIcon, WaypointsIcon, XIcon, ZapIcon } from 'lucide-react'
import { useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { toast } from 'sonner'

import { BusyButton, ConfirmDialog, Empty, LoadingRows, OutLink, Page, PageHeader, Problem, Spinner } from '@/components/common'
import { HelpButton, MissingNotice } from '@/components/feature-guide'
import { LabeledField } from '@/components/part-fields'
import { ProjectForm } from '@/components/project-form'
import { colorsOf, SupplyTree, TinyTree } from '@/components/supply-tree'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select'
import { request } from '@/lib/api'
import { useDebounced, useStored } from '@/lib/hooks'
import { showCurrent, showDuration, showPower } from '@/lib/power'
import { useApp, useChange } from '@/lib/queries'
import {
  bestOf,
  fromPart,
  fromPreset,
  fromRail,
  isComplete,
  toNeeds,
  toQuestion,
  volts,
  type Design,
  type DesignPrices,
  type Designs,
  type NeedForm,
  type SourceForm,
  type Start,
} from '@/lib/supply-designer'
import { count, joinNames, partUrl } from '@/lib/text'

export function SupplyDesignerPage() {
  const { id } = useParams()
  const { data, error, refetch } = useQuery({
    queryKey: ['supply-designer', 'start', id ?? ''],
    queryFn: ({ signal }) => request<Start>('supply-designer', { query: { project: id }, signal }),
    // What was typed since must not be replaced when the window gets the focus again.
    staleTime: Infinity,
    gcTime: 0,
  })
  const [version, setVersion] = useState(0)
  // Values that were just filled in can say which voltages the project needs.
  const takeOver = async () => {
    const found = await refetch()
    if (found.data !== data) setVersion((old) => old + 1)
  }
  const back = id ? { to: `/projects/${id}/power`, text: `Power of ${data?.project?.name ?? 'the project'}` } : { to: '/projects', text: 'Projects' }
  return (
    <Page>
      <Link to={back.to} className="-mb-3 inline-flex w-fit items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
        <ArrowLeftIcon className="size-4" aria-hidden /> {back.text}
      </Link>
      <PageHeader
        title="Supply designer"
        text="Say what powers it and which voltages you need. The app draws several ways to make them, with your own regulators first, and compares heat, battery life and cost."
      >
        <HelpButton feature="supply" project={id} />
      </PageHeader>
      <MissingNotice feature="supply" project={id} onFilled={takeOver} />
      <Problem error={error} />
      {!data && !error && <LoadingRows rows={4} label="Loading the supply designer" />}
      {data && <Designer key={`${id ?? ''} ${version}`} project={id} start={data} />}
    </Page>
  )
}

const newNeed = (needs: NeedForm[]): NeedForm => ({ id: Math.max(-1, ...needs.map(({ id }) => id)) + 1, voltage: '', current: '', average: '', uses: [] })

function firstForm(start: Start) {
  const found = start.project
  const source = found?.sources.length ? fromRail(found.sources[0]) : fromPreset(start.presets[0])
  const needs = toNeeds(found?.sources[0]?.needs ?? found?.needs ?? [])
  // What is at the voltage of the source needs no regulator, but the source has to supply it too.
  return { source, needs: needs.length ? needs : [{ ...newNeed([]), voltage: '3.3 V', current: '200 mA' }] }
}

function Designer({ project, start }: { project?: string; start: Start }) {
  const [first] = useState(() => firstForm(start))
  const [stored, setStored] = useStored('supply-designer', first)
  const [typed, setTyped] = useState(first)
  // Without a project, what was entered is kept in the browser.
  const [form, setForm] = project ? [typed, setTyped] : [stored, setStored]
  const { source, needs } = form
  const question = useDebounced(toQuestion(project, source, needs), 300)
  const key = JSON.stringify(question)
  const isReady = isComplete(source, needs)
  const { data, error, isFetching, isPlaceholderData } = useQuery({
    queryKey: ['supply-designer', 'designs', key],
    queryFn: ({ signal }) => request<Designs>('supply-designer', { method: 'POST', body: JSON.parse(key), signal }),
    enabled: isReady,
    placeholderData: keepPreviousData,
    retry: false,
  })
  const current = JSON.stringify(toQuestion(project, source, needs)) === key
  return (
    <>
      <Problem error={start.project?.problem} />
      <Entry start={start} form={form} range={current && !isPlaceholderData ? data?.source : undefined} onChange={setForm} />
      {error && isReady ? (
        <Problem error={error} />
      ) : !isReady ? (
        <Empty icon={WaypointsIcon} title="What do you need?">
          Enter the voltage of the source, and a voltage and its current. The designs then show here.
        </Empty>
      ) : !data ? (
        <LoadingRows rows={4} label="Finding designs" />
      ) : (
        <Results data={data} project={project} start={start} form={form} question={question} isOld={isFetching || isPlaceholderData || !current} />
      )}
    </>
  )
}

interface Form {
  source: SourceForm
  needs: NeedForm[]
}

function Entry({ start, form, range, onChange }: { start: Start; form: Form; range?: Designs['source']; onChange: (form: Form) => void }) {
  const { source, needs } = form
  const sources = start.project?.sources ?? []
  const setSource = (changes: Partial<SourceForm>) => onChange({ ...form, source: { ...source, ...changes } })
  const setNeed = (id: number, changes: Partial<NeedForm>) =>
    onChange({ ...form, needs: needs.map((need) => (need.id === id ? { ...need, ...changes } : need)) })
  const choose = (choice: string) => {
    const rail = sources.find(({ rail_id }) => choice === `rail:${rail_id}`)
    const part = start.own_sources.find(({ component_id }) => choice === `part:${component_id}`)
    const preset = start.presets.find(({ key }) => choice === `preset:${key}`)
    if (rail && sources.length > 1) onChange({ source: fromRail(rail), needs: toNeeds(rail.needs) })
    else if (rail) setSource(fromRail(rail))
    else if (part) setSource(fromPart(part))
    else if (preset) setSource(fromPreset(preset))
    else setSource({ choice: '', name: '', component_id: null, rail_id: null })
  }
  const field = (name: 'voltage' | 'lowest' | 'highest' | 'max_current' | 'battery' | 'usable', label: string, placeholder: string, optional = true) => (
    <LabeledField label={label} optional={optional}>
      {(id) => (
        <Input id={id} autoComplete="off" placeholder={placeholder} value={source[name]} onChange={(event) => setSource({ [name]: event.target.value })} />
      )}
    </LabeledField>
  )
  const unknown = start.project?.unknown ?? []
  return (
    <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
      <section aria-labelledby="designer-source" className="space-y-4 rounded-xl border bg-card p-4">
        <h2 id="designer-source" className="font-semibold">
          What powers it
        </h2>
        <LabeledField label="Power source">
          {(id) => (
            <NativeSelect id={id} value={source.choice} onChange={(event) => choose(event.target.value)}>
              {sources.length > 0 && (
                <optgroup label="In this project">
                  {sources.map(({ rail_id, name, part }) => (
                    <NativeSelectOption key={rail_id} value={`rail:${rail_id}`}>
                      {part ? `${name} (${part})` : name}
                    </NativeSelectOption>
                  ))}
                </optgroup>
              )}
              {start.own_sources.length > 0 && (
                <optgroup label="Your parts">
                  {start.own_sources.map(({ component_id, voltage_v }) => (
                    <NativeSelectOption key={component_id} value={`part:${component_id}`}>
                      {component_id}, {volts(voltage_v)}
                    </NativeSelectOption>
                  ))}
                </optgroup>
              )}
              <optgroup label="Usual sources">
                {start.presets.map(({ key, name }) => (
                  <NativeSelectOption key={key} value={`preset:${key}`}>
                    {name}
                  </NativeSelectOption>
                ))}
              </optgroup>
              <NativeSelectOption value="">Something else</NativeSelectOption>
            </NativeSelect>
          )}
        </LabeledField>
        <div className="grid grid-cols-2 items-end gap-4">
          {field('voltage', 'Voltage', 'e.g. 5 V', false)}
          {field('max_current', 'Most current', 'e.g. 500 mA')}
          {field('lowest', 'Lowest', range ? volts(range.min_v) : 'As usual')}
          {field('highest', 'Highest', range ? volts(range.max_v) : 'As usual')}
          {field('battery', 'Battery', 'e.g. 2000 mAh')}
          {source.battery.trim() && field('usable', 'Usable (%)', '100')}
        </div>
      </section>
      <section aria-labelledby="designer-needs" className="space-y-3 rounded-xl border bg-card p-4">
        <h2 id="designer-needs" className="font-semibold">
          What it needs
        </h2>
        <p className="text-sm text-muted-foreground">
          {start.project
            ? 'From the parts of the project. Change it as you like: this only counts here.'
            : 'The most that is drawn at each voltage, and on average if it sleeps some of the time.'}{' '}
          A number without a unit is in mA.
        </p>
        <ul aria-label="Voltages" className="space-y-3">
          {needs.map((need, index) => (
            <li key={need.id} className="space-y-1.5">
              <div className="grid grid-cols-[1fr_1fr_1fr_auto] items-end gap-2">
                {(
                  [
                    ['voltage', 'Voltage', '3.3 V'],
                    ['current', 'Most current', '200 mA'],
                    ['average', 'On average', 'same'],
                  ] as const
                ).map(([name, label, placeholder]) => (
                  <label key={name} className="min-w-0 space-y-1 text-xs text-muted-foreground">
                    <span className={cn('block', index > 0 && 'sr-only')}>{label}</span>
                    <Input
                      aria-label={`${label} ${index + 1}`}
                      autoComplete="off"
                      placeholder={placeholder}
                      value={need[name]}
                      onChange={(event) => setNeed(need.id, { [name]: event.target.value })}
                    />
                  </label>
                ))}
                <Button
                  variant="ghost"
                  size="icon"
                  className="pointer-coarse:size-11"
                  aria-label={`Remove voltage ${index + 1}`}
                  disabled={needs.length === 1}
                  onClick={() => onChange({ ...form, needs: needs.filter(({ id }) => id !== need.id) })}
                >
                  <XIcon />
                </Button>
              </div>
              {need.uses.length > 0 && (
                <p className="text-xs text-muted-foreground wrap-anywhere">
                  {need.uses.map(({ name, current_a, is_new }, at) => (
                    <span key={`${name} ${at}`}>
                      {at > 0 && ', '}
                      <span className="text-foreground">{name}</span> {current_a ? showCurrent(current_a) : 'without a current'}
                      {is_new && ' (on no rail yet)'}
                    </span>
                  ))}
                </p>
              )}
            </li>
          ))}
        </ul>
        <Button
          variant="outline"
          size="sm"
          className="pointer-coarse:h-11"
          disabled={needs.length >= start.max_needs}
          onClick={() => onChange({ ...form, needs: [...needs, newNeed(needs)] })}
        >
          <PlusIcon /> Add a voltage
        </Button>
        {unknown.length > 0 && (
          <p className="flex items-start gap-1.5 text-sm text-warning">
            <TriangleAlertIcon className="mt-0.5 size-4 shrink-0" aria-hidden />
            <span className="min-w-0 wrap-anywhere">
              Not counted, because the app does not know the voltage: {joinNames(unknown)}. Choose a rail for it on the power page, or add its current above.
            </span>
          </p>
        )}
      </section>
    </div>
  )
}

interface ResultsProps {
  data: Designs
  project?: string
  start: Start
  form: Form
  question: ReturnType<typeof toQuestion>
  /** While what is shown is for an older question. */
  isOld: boolean
}

function Results({ data, project, start, form, question, isOld }: ResultsProps) {
  const { enabled } = useApp()
  const [chosenKey, setChosenKey] = useState('')
  const [prices, setPrices] = useState<{ keys: string; data: DesignPrices } | null>(null)
  const { designs, goals } = data
  const keys = designs.map(({ key }) => key).join()
  // Prices that arrive after the designs changed are for others.
  const shownKeys = useRef(keys)
  shownKeys.current = keys
  const price = useChange(
    (_keys: string) =>
      request<DesignPrices>('supply-designer/prices', {
        method: 'POST',
        body: { designs: Object.fromEntries(designs.map(({ key, to_buy }) => [key, to_buy])) },
      }),
    { quiet: true, onSuccess: (found, asked) => asked === shownKeys.current && setPrices({ keys: asked, data: found }) },
  )
  const known = prices?.keys === keys ? prices.data : null
  const chosen = designs.find(({ key }) => key === chosenKey) ?? designs[0]
  const colorOf = colorsOf(designs)
  const canPrice = enabled.some(({ key }) => key === 'digikey' || key === 'mouser') && designs.some(({ to_buy }) => to_buy.length)
  return (
    <>
      {data.problems.length > 0 && <Problem error={data.problems} title="That is not possible as it is." />}
      {data.incomplete.length > 0 && (
        <p className="flex items-start gap-1.5 text-sm text-muted-foreground">
          <InfoIcon className="mt-0.5 size-4 shrink-0" aria-hidden />
          <span className="min-w-0 wrap-anywhere">
            Left out, because their datasheet values are not filled in:{' '}
            {data.incomplete.slice(0, 5).map((id, index) => (
              <span key={id}>
                {index > 0 && ', '}
                <Link to={partUrl(id)} className="font-medium text-foreground underline-offset-4 hover:underline">
                  {id}
                </Link>
              </span>
            ))}
            {data.incomplete.length > 5 && ` and ${data.incomplete.length - 5} more`}.
          </span>
        </p>
      )}
      {chosen && (
        <>
          <section aria-labelledby="designs" className={cn('space-y-3 transition-opacity', isOld && 'opacity-60')} aria-busy={isOld}>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <h2 id="designs" className="flex items-center gap-2 font-semibold">
                {count(designs.length, 'way')} to power it {isOld && <Spinner label="Updating the designs" />}
              </h2>
              {canPrice && (
                <BusyButton variant="outline" size="sm" className="pointer-coarse:h-11" busy={price.isPending} onClick={() => price.mutate(keys)}>
                  <ReceiptTextIcon /> Look up what they cost
                </BusyButton>
              )}
            </div>
            <Problem error={price.error} />
            <Problem error={known?.problem} />
            <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
              {designs.map((design) => (
                <DesignCard
                  key={design.key}
                  design={design}
                  designs={designs}
                  goals={goals}
                  prices={known}
                  colorOf={colorOf}
                  isChosen={design.key === chosen.key}
                  onChoose={() => setChosenKey(design.key)}
                />
              ))}
            </ul>
          </section>
          <Details design={chosen} goals={goals} prices={known} form={form} colorOf={colorOf}>
            <Actions key={chosen.key} design={chosen} project={project} start={start} form={form} question={question} disabled={isOld} />
          </Details>
        </>
      )}
    </>
  )
}

function DesignCard({
  design,
  designs,
  goals,
  prices,
  colorOf,
  isChosen,
  onChoose,
}: {
  design: Design
  designs: Design[]
  goals: Designs['goals']
  prices: DesignPrices | null
  colorOf: ReturnType<typeof colorsOf>
  isChosen: boolean
  onChoose: () => void
}) {
  const [main, ...others] = design.goals
  const pieces = design.to_buy.reduce((sum, { quantity }) => sum + quantity, 0)
  const price = prices?.designs[design.key]
  const mostHeat = Math.max(...designs.map(({ heat_w }) => heat_w))
  const longest = Math.max(...designs.map(({ battery_hours }) => battery_hours ?? 0))
  const hasRegulators = design.own + pieces > 0
  return (
    <li
      className={cn(
        'relative flex flex-col gap-3 rounded-xl border bg-card p-4 transition-colors',
        isChosen ? 'border-primary ring-1 ring-primary' : 'hover:border-primary/50',
      )}
    >
      <div className="space-y-1.5">
        <button
          type="button"
          aria-pressed={isChosen}
          aria-label={`Show ${goals[main].label}`}
          className="text-left font-semibold outline-none after:absolute after:inset-0 after:rounded-xl focus-visible:after:ring-[3px] focus-visible:after:ring-ring/50"
          onClick={onChoose}
        >
          {goals[main].label}
        </button>
        {others.length > 0 && (
          <p className="flex flex-wrap gap-1">
            {others.map((goal) => (
              <Badge key={goal} variant="secondary">
                {goals[goal].label}
              </Badge>
            ))}
          </p>
        )}
      </div>
      <div className="flex min-h-24 flex-1 items-center">
        <TinyTree design={design} colorOf={colorOf} />
      </div>
      <dl className="space-y-2 text-sm">
        {design.battery_hours !== null && (
          <Figure
            label="Battery life"
            value={showDuration(design.battery_hours)}
            share={longest ? design.battery_hours / longest : 0}
            isBest={design.battery_hours === bestOf(designs, ({ battery_hours }) => battery_hours, true)}
          />
        )}
        <Figure
          label="Heat"
          value={showPower(design.heat_w)}
          share={mostHeat ? design.heat_w / mostHeat : 0}
          isBest={design.heat_w === bestOf(designs, ({ heat_w }) => heat_w)}
        />
        <Figure
          label="Cost"
          value={
            price?.total && !price.missing.length
              ? price.total
              : pieces
                ? `${count(pieces, 'regulator')} to buy`
                : hasRegulators
                  ? 'Nothing to buy'
                  : 'No regulator'
          }
          isBest={
            prices ? prices.cheapest.includes(design.key) : pieces === bestOf(designs, ({ to_buy }) => to_buy.reduce((sum, { quantity }) => sum + quantity, 0))
          }
        />
      </dl>
      {design.is_over && (
        <p className="flex items-center gap-1.5 text-sm text-destructive">
          <TriangleAlertIcon className="size-4 shrink-0" aria-hidden /> Needs more than there is
        </p>
      )}
    </li>
  )
}

function Figure({ label, value, share, isBest }: { label: string; value: string; share?: number; isBest: boolean }) {
  return (
    <div className="grid grid-cols-[5.5rem_minmax(0,1fr)] items-center gap-x-2">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="flex items-center justify-between gap-2 font-medium tabular-nums">
        {value}
        {isBest && (
          <span className="flex items-center gap-1 text-xs font-normal text-success">
            <CheckIcon className="size-3.5" aria-hidden /> Best
          </span>
        )}
      </dd>
      {share !== undefined && (
        <dd aria-hidden className="col-start-2 mt-1 h-1.5 overflow-hidden rounded-full bg-muted">
          <div
            className="h-full rounded-full bg-primary/70 transition-[width] duration-500 motion-reduce:transition-none"
            style={{ width: `${Math.max(share * 100, 2)}%` }}
          />
        </dd>
      )}
    </div>
  )
}

function Details({
  design,
  goals,
  prices,
  form,
  colorOf,
  children,
}: {
  design: Design
  goals: Designs['goals']
  prices: DesignPrices | null
  form: Form
  colorOf: ReturnType<typeof colorsOf>
  children: React.ReactNode
}) {
  // As they were asked: rows that are still empty do not count.
  const needs = form.needs.filter(({ voltage, current }) => voltage.trim() || current.trim())
  const notes = [
    ...design.notes.map((text) => ({ about: '', text })),
    ...design.rails.flatMap((rail) =>
      rail.notes.map((text) => ({ about: `${volts(rail.voltage_v)}${rail.regulator ? `, ${rail.regulator.part_number}` : ''}`, text })),
    ),
  ]
  const guessed = design.rails.filter(({ regulator }) => regulator?.is_guess)
  const own = design.rails.filter(({ regulator }) => regulator?.is_own && regulator.location)
  const missing = prices?.designs[design.key]?.missing ?? []
  return (
    <section aria-labelledby="design" className="space-y-4 rounded-xl border bg-card p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1 basis-72 space-y-1">
          <h2 id="design" className="font-semibold">
            {goals[design.goals[0]].label}
          </h2>
          <p className="text-sm text-muted-foreground">{design.goals.map((goal) => goals[goal].text).join(' ')}</p>
        </div>
        {children}
      </div>
      <SupplyTree design={design} source={form.source} needs={needs} colorOf={colorOf} />
      <p className="text-sm">
        The source gives {showPower(design.source_power_w)} with everything active
        {design.efficiency_percent !== null && <>, and {Math.round(design.efficiency_percent)}% of that reaches the parts</>}. On average it gives{' '}
        {showCurrent(design.source_average_a)}.
      </p>
      {notes.length > 0 && (
        <ul aria-label="What to look out for" className="space-y-1.5 text-sm">
          {notes.map(({ about, text }) => (
            <li key={`${about} ${text}`} className="flex items-start gap-1.5">
              <TriangleAlertIcon className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden />
              <span className="min-w-0 wrap-anywhere">
                {about && <span className="font-medium">{about}: </span>}
                {text}
              </span>
            </li>
          ))}
        </ul>
      )}
      {design.to_buy.length > 0 && (
        <ul aria-label="To buy" className="space-y-1 text-sm">
          {design.to_buy.map(({ part_number, quantity }) => {
            const offer = prices?.parts[part_number]
            const rail = design.rails.find(({ regulator }) => regulator?.part_number === part_number)
            return (
              <li key={part_number} className="wrap-anywhere">
                {quantity} × {offer ? <OutLink href={offer.url}>{part_number}</OutLink> : <span className="font-medium">{part_number}</span>}
                <span className="text-muted-foreground">
                  {' '}
                  · {rail?.regulator?.description}
                  {offer && ` · ${offer.unit} each at ${offer.supplier}`}
                  {missing.includes(part_number) && ' · no price found'}
                </span>
              </li>
            )
          })}
        </ul>
      )}
      {own.length > 0 && (
        <p className="text-sm text-muted-foreground wrap-anywhere">
          In your stock:{' '}
          {own.map(({ regulator, node }, index) => (
            <span key={node}>
              {index > 0 && ', '}
              <span className="text-foreground">{regulator!.part_number}</span> in {regulator!.location}
            </span>
          ))}
          .
        </p>
      )}
      <p className="text-xs text-muted-foreground">
        These are estimates.{' '}
        {guessed.length > 0 &&
          `The efficiency of ${joinNames([...new Set(guessed.map(({ regulator }) => `${regulator!.part_number} (${regulator!.efficiency_percent}%)`))])} is a guess, because their datasheets only show curves or it is not filled in. `}
        The cost leaves out inductors, capacitors and other parts around the regulators. Check the datasheets before you order.
      </p>
    </section>
  )
}

interface ActionsProps {
  design: Design
  project?: string
  start: Start
  form: Form
  question: ReturnType<typeof toQuestion>
  disabled: boolean
}

function Actions({ design, project, start, form, question, disabled }: ActionsProps) {
  const navigate = useNavigate()
  const [isNaming, setIsNaming] = useState(false)
  const [replaced, setReplaced] = useState<string[] | null>(null)
  const sources = start.project?.sources ?? []
  // Another source takes the place of the one that the needs are from.
  const [oldSource] = useState(
    () =>
      sources.find(({ needs }) => needs.some(({ uses }) => uses.some((use) => form.needs.some((need) => need.uses.includes(use)))))?.rail_id ??
      sources[0]?.rail_id,
  )
  const replaces = form.source.rail_id ?? oldSource
  const use = useChange(
    ({ id, as_copy }: { id: string | number; as_copy: boolean }) =>
      request<{ id: number; message: string }>('supply-designer/use', {
        method: 'POST',
        body: { ...question, project: id, design: design.key, replaces, as_copy },
      }),
    {
      onSuccess: ({ id, message }) => {
        toast.success(message)
        void navigate(`/projects/${id}/power`)
      },
    },
  )
  const ask = useChange(() =>
    request<{ parts: string[] }>('supply-designer/replaced', { query: { project, source: replaces, keeps_source: form.source.rail_id === null ? '' : 'yes' } }),
  )
  if (!project)
    return (
      <>
        <BusyButton className="pointer-coarse:h-11" busy={use.isPending} disabled={disabled || design.is_over} onClick={() => setIsNaming(true)}>
          <ZapIcon /> Start a project with it
        </BusyButton>
        {isNaming && (
          <ProjectForm
            onSaved={(id) => {
              setIsNaming(false)
              use.mutate({ id, as_copy: false })
            }}
            onClose={() => setIsNaming(false)}
          />
        )}
      </>
    )
  const start_use = () => {
    if (replaces === undefined) use.mutate({ id: project, as_copy: false })
    else ask.mutate(undefined, { onSuccess: ({ parts }) => (parts.length ? setReplaced(parts) : use.mutate({ id: project, as_copy: false })) })
  }
  return (
    <div className="flex flex-wrap gap-2">
      <BusyButton
        variant="outline"
        className="pointer-coarse:h-11"
        busy={use.isPending && !!use.variables?.as_copy}
        disabled={disabled || use.isPending}
        onClick={() => use.mutate({ id: project, as_copy: true })}
      >
        <CopyIcon /> Try it in a copy
      </BusyButton>
      <BusyButton
        className="pointer-coarse:h-11"
        busy={ask.isPending || (use.isPending && !use.variables?.as_copy)}
        disabled={disabled || use.isPending}
        onClick={start_use}
      >
        <ZapIcon /> Use it in the project
      </BusyButton>
      <ConfirmDialog
        open={replaced !== null}
        title={`Replace the supply of ${start.project?.name}?`}
        text={`This takes the place of ${joinNames(replaced ?? [])}, unless the new design uses the same part. The other parts move to the new rails and keep their currents. To keep the old supply, try the new one in a copy instead.`}
        action="Replace the supply"
        busy={use.isPending}
        onConfirm={() => use.mutate({ id: project, as_copy: false }, { onSettled: () => setReplaced(null) })}
        onClose={() => setReplaced(null)}
      />
    </div>
  )
}
