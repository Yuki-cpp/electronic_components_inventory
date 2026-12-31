/** Two projects beside each other, such as two versions of a board: their parts, cost, heat and battery life. */
import { useQuery } from '@tanstack/react-query'
import { cn } from 'cn'
import { ArrowDownRightIcon, ArrowLeftIcon, ArrowLeftRightIcon, ArrowUpRightIcon, ColumnsIcon, EqualIcon, TriangleAlertIcon, type LucideIcon } from 'lucide-react'
import { useId, type ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router'

import { Empty, LoadingRows, Page, PageHeader, Problem, Spinner } from '@/components/common'
import { HelpButton } from '@/components/feature-guide'
import { StatusBadge } from '@/components/project-marks'
import { QuantityInput } from '@/components/quantity-input'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select'
import { Switch } from '@/components/ui/switch'
import { request } from '@/lib/api'
import { useStored } from '@/lib/hooks'
import { showCurrent, showDuration, showPower } from '@/lib/power'
import {
  comparisonQuery,
  costOf,
  describeDifference,
  isCostOpen,
  SIDES,
  type Both,
  type Change,
  type ComparedCosts,
  type ComparedPart,
  type ComparedProject,
  type ComparedRail,
  type Difference,
  type Draw,
  type PartRow,
  type ProjectComparison,
  type ProjectCost,
  type Side,
} from '@/lib/project-compare'
import { MAX_UNITS } from '@/lib/projects'
import { useApp, useProjects } from '@/lib/queries'
import { count, joinNames, partUrl } from '@/lib/text'

const readId = (text: string | null) => (/^\d{1,9}$/.test(text ?? '') ? Number(text) : 0)

export function ProjectComparePage() {
  const [parameters, setParameters] = useSearchParams()
  const typed = { first: readId(parameters.get('first')), second: readId(parameters.get('second')) }
  const units = Math.min(Math.max(readId(parameters.get('units')), 1), MAX_UNITS)
  const projects = useProjects()
  // From the page of a project, only that one is known. The app looks for the other version of it.
  const other = useQuery({
    queryKey: ['project', String(typed.first), 'other-version'],
    queryFn: ({ signal }) => request<Both<number | null>>(`projects/${typed.first}/other-version`, { signal }),
    enabled: !!typed.first && !typed.second,
  })
  const found = typed.first && !typed.second ? other.data : undefined
  const ids = { first: found?.first ?? typed.first, second: found?.second ?? typed.second }
  const comparison = useQuery(comparisonQuery(ids.first, ids.second))
  // Replaces the address, so that Back leaves the page.
  const show = (next: Partial<Both<number> & { units: number }>) => {
    const values = { ...ids, units, ...next }
    setParameters(
      Object.entries(values).flatMap(([name, value]): [string, string][] => (value && !(name === 'units' && value === 1) ? [[name, String(value)]] : [])),
      { replace: true },
    )
  }
  const { data } = comparison
  const names = projects.data?.projects ?? []
  return (
    <Page>
      <Link to="/projects" className="-mb-3 inline-flex w-fit items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
        <ArrowLeftIcon className="size-4" aria-hidden /> All projects
      </Link>
      <PageHeader title="Compare projects" text="Two versions of a project, or any two projects, side by side: their parts, cost, heat and battery life.">
        <HelpButton feature="compare" />
      </PageHeader>
      <Problem error={projects.error ?? other.error} />
      {projects.data && names.length < 2 ? (
        <Empty icon={ColumnsIcon} title="There is only one project to compare">
          Make a copy of it on <Link to="/projects">its page</Link>, change the copy, and see here what that does.
        </Empty>
      ) : (
        <div className="flex flex-wrap items-end gap-3">
          {SIDES.map((side, index) => (
            <div key={side} className="contents">
              {index > 0 && (
                <Button
                  variant="outline"
                  size="icon"
                  className="pointer-coarse:size-11"
                  aria-label="Swap the two projects"
                  title="Swap the two projects"
                  disabled={!ids.first || !ids.second}
                  onClick={() => show({ first: ids.second, second: ids.first })}
                >
                  <ArrowLeftRightIcon />
                </Button>
              )}
              <label className="min-w-0 flex-1 basis-52 space-y-1 text-sm">
                <span className="flex items-center gap-2 font-medium">
                  <Swatch side={side} /> {index ? 'After' : 'Before'}
                </span>
                <NativeSelect className="w-full pointer-coarse:h-11" value={ids[side] || ''} onChange={(event) => show({ [side]: Number(event.target.value) })}>
                  <NativeSelectOption value="" disabled>
                    Choose a project
                  </NativeSelectOption>
                  {names.map(({ id, name }) => (
                    <NativeSelectOption key={id} value={id} disabled={id === ids[SIDES[1 - index]]}>
                      {name}
                    </NativeSelectOption>
                  ))}
                </NativeSelect>
              </label>
            </div>
          ))}
        </div>
      )}
      {found && !found.second && names.length > 1 && (
        <p className="text-sm text-muted-foreground">No other project looks like a version of this one. Choose the one to compare it with.</p>
      )}
      <Problem error={comparison.error} />
      {comparison.isLoading && <LoadingRows label="Comparing the projects" />}
      {data && <Comparison data={data} units={units} onUnits={(next) => show({ units: next })} />}
    </Page>
  )
}

/** The color of a project in the bars, next to its name. */
const Swatch = ({ side }: { side: Side }) => (
  <span className={cn('inline-block size-2.5 shrink-0 rounded-[3px]', BAR[side])} aria-hidden />
)

const BAR: Both<string> = { first: 'bg-muted-foreground/55', second: 'bg-primary' }

function Comparison({ data, units, onUnits }: { data: ProjectComparison; units: number; onUnits: (units: number) => void }) {
  const [onlyDifferent, setOnlyDifferent] = useStored('compare-projects-only-different', true)
  const switchId = useId()
  const { ready } = useApp()
  const ids = [data.first.id, data.second.id]
  const costs = useQuery({
    // With the parts, because prices are not loaded again after every change.
    queryKey: ['prices', 'projects', ...ids, units, ready.map(({ key }) => key), data.parts.map(({ first, second }) => [first, second].map((part) => part && [part.part_number, part.quantity]))],
    queryFn: ({ signal }) => request<ComparedCosts>('projects/compare/prices', { query: { first: ids[0], second: ids[1], units }, signal }),
    enabled: ready.length > 0,
    staleTime: 60_000,
    retry: false,
  })
  const cost = costs.data
  const parts = onlyDifferent ? data.parts.filter(({ change }) => change !== 'same') : data.parts
  const modules = onlyDifferent ? data.modules.filter(({ change }) => change !== 'same') : data.modules
  const rails = onlyDifferent ? data.rails.filter(({ is_same }) => !is_same) : data.rails
  const draws = onlyDifferent ? data.draws.filter(({ is_same }) => !is_same) : data.draws
  const same = data.parts.filter(({ change }) => change === 'same').length
  const hasPower = data.rails.length > 0
  return (
    <>
      <Figures data={data} costs={cost} isPricing={costs.isFetching} canPrice={ready.length > 0} units={units} onUnits={onUnits} />
      <Problem error={costs.error ?? (cost?.problem ? [cost.problem] : null)} title="Not all prices could be looked up." />
      <Numbers data={data} />
      <label htmlFor={switchId} className="flex w-fit items-center gap-2 text-sm pointer-coarse:min-h-11">
        <Switch id={switchId} checked={onlyDifferent} onCheckedChange={setOnlyDifferent} /> Only differences
      </label>
      <Section title="Parts for one unit" text={describeParts(data.parts)}>
        {parts.length > 0 && <PartsTable data={data} rows={parts} costs={cost} units={units} />}
        {onlyDifferent && same > 0 && <p className="text-sm text-muted-foreground">{count(same, 'part')} the same in both, left out here.</p>}
      </Section>
      {modules.length > 0 && (
        <Section title="Projects inside them" text="Their parts are in the list above.">
          <PartsTable data={data} rows={modules} units={units} />
        </Section>
      )}
      {hasPower && (
        <Section title="Supply rails" text={rails.length ? 'With everything active at once.' : 'All rails have the same load in both.'}>
          {rails.length > 0 && (
            <SideTable data={data} caption="Supply rails" rows={rails}>
              {(rail: ComparedRail) => <RailCell rail={rail} />}
            </SideTable>
          )}
        </Section>
      )}
      {data.draws.length > 0 && (
        <Section title="What the parts draw" text={draws.length ? 'All pieces of a part together, on the rail it is on.' : 'Every part draws the same in both.'}>
          {draws.length > 0 && (
            <SideTable data={data} caption="What the parts draw" rows={draws}>
              {(draw: Draw) => <DrawCell draw={draw} />}
            </SideTable>
          )}
        </Section>
      )}
    </>
  )
}

const Section = ({ title, text, children }: { title: string; text: string; children: ReactNode }) => (
  <section aria-label={title} className="space-y-3">
    <div>
      <h2 className="font-semibold">{title}</h2>
      <p className="text-sm text-muted-foreground">{text}</p>
    </div>
    {children}
  </section>
)

const CHANGES: Record<Change, { label: string; color: string }> = {
  replaced: { label: 'Replaced', color: 'bg-primary/12 text-primary' },
  added: { label: 'Added', color: 'bg-success/15 text-success' },
  removed: { label: 'Removed', color: 'bg-destructive/13 text-destructive' },
  quantity: { label: 'Quantity', color: 'bg-warning/16 text-warning' },
  same: { label: 'Same', color: 'bg-muted text-muted-foreground' },
}

/** Such as "1 replaced, 2 added". */
function describeParts(rows: PartRow[]) {
  const texts = (['replaced', 'added', 'removed', 'quantity'] as const).flatMap((change) => {
    const number = rows.filter((row) => row.change === change).length
    if (!number) return []
    return change === 'quantity' ? `${number} with another quantity` : `${number} ${change}`
  })
  if (texts.length) return `${texts.join(', ')}.`
  return rows.length ? 'Both have the same parts.' : 'Neither has any parts yet.'
}

interface FiguresProps {
  data: ProjectComparison
  costs?: ComparedCosts
  isPricing: boolean
  canPrice: boolean
  units: number
  onUnits: (units: number) => void
}

/** The four figures that matter most, each with a bar for both projects. */
function Figures({ data, costs, isPricing, canPrice, units, onUnits }: FiguresProps) {
  const { first, second } = data
  const pick = (name: 'battery_hours' | 'heat_w' | 'pieces') => ({ first: first[name], second: second[name] })
  const [life, heat, pieces] = [pick('battery_hours'), pick('heat_w'), pick('pieces')]
  const isUnknown = (values: Both<number | null>) => SIDES.some((side) => values[side] === null)
  const difference = costs?.difference
  const isOpen = !!costs && isCostOpen(costs)
  const unpriced = costs ? [...new Set(SIDES.flatMap((side) => costs[side].unpriced))] : []
  return (
    <section aria-label="The most important differences" className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
      <Figure
        data={data}
        title="Cost of all parts"
        values={{ first: costs?.first.amount ?? null, second: costs?.second.amount ?? null }}
        texts={{ first: costs?.first.total, second: costs?.second.total }}
        difference={
          difference
            ? describeDifference(costs.first.amount, costs.second.amount, { show: () => difference.text, more: 'more', less: 'less', better: isOpen ? 'neither' : 'less' })
            : undefined
        }
        note={
          !canPrice ? (
            <>
              Connect to a supplier in <Link to="/settings">Settings</Link> to see the cost.
            </>
          ) : unpriced.length ? (
            `Without ${unpriced.length > 3 ? count(unpriced.length, 'part') : joinNames(unpriced)}, which ${unpriced.length > 1 ? 'have' : 'has'} no price${isOpen ? ', so the real difference is not known yet' : ''}.`
          ) : (
            'As if you had none of them, without shipping and taxes.'
          )
        }
      >
        {canPrice && (
          <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
            {isPricing && <Spinner label="Getting prices" />}
            for
            <QuantityInput aria-label="Units to price" className="h-7 w-16 px-2 text-xs text-foreground pointer-coarse:h-10" value={units} max={MAX_UNITS} onSave={onUnits} />
            {units === 1 ? 'unit' : 'units'}
          </span>
        )}
      </Figure>
      <Figure
        data={data}
        title="Battery life"
        values={life}
        show={showDuration}
        difference={describeDifference(life.first, life.second, { show: showDuration, more: 'longer', less: 'shorter', times: 'long', better: 'more' })}
        note={isUnknown(life) && 'It needs a battery with its capacity in the power budget, and parts that draw from it.'}
      />
      <Figure
        data={data}
        title="Heat in the regulators"
        values={heat}
        show={showPower}
        difference={describeDifference(heat.first, heat.second, { show: showPower, more: 'more', less: 'less', better: 'less' })}
        note={isUnknown(heat) ? 'It needs a power budget.' : 'With everything active at once.'}
      />
      <Figure
        data={data}
        title="Pieces on the board"
        values={pieces}
        show={(value) => value.toLocaleString('en-US')}
        difference={describeDifference(pieces.first, pieces.second, { show: (value) => value.toLocaleString('en-US'), more: 'more', less: 'fewer', better: 'neither' })}
        note={`${count(first.different_parts, 'different part')} before, ${second.different_parts.toLocaleString('en-US')} after.`}
      />
    </section>
  )
}

const VERDICTS: Record<Difference['verdict'], string> = {
  better: 'text-success',
  worse: 'text-warning',
  same: 'text-muted-foreground',
  unknown: 'text-muted-foreground',
}

function Figure({
  data,
  title,
  values,
  texts,
  show,
  difference,
  note,
  children,
}: {
  data: ProjectComparison
  title: string
  values: Both<number | null>
  /** What to show instead of the number, such as amounts in two currencies. */
  texts?: Both<string | undefined>
  show?: (value: number) => string
  difference?: Difference
  note?: ReactNode
  children?: ReactNode
}) {
  const most = Math.max(values.first ?? 0, values.second ?? 0)
  const isMore = (values.second ?? 0) > (values.first ?? 0)
  const Icon: LucideIcon = difference?.text === 'No difference' ? EqualIcon : isMore ? ArrowUpRightIcon : ArrowDownRightIcon
  return (
    <section aria-label={title} className="flex flex-col gap-3 rounded-xl border bg-card p-4">
      <div className="flex min-h-7 flex-wrap items-center justify-between gap-x-3 gap-y-1">
        <h2 className="text-sm font-medium text-muted-foreground">{title}</h2>
        {children}
      </div>
      <dl className="space-y-2.5">
        {SIDES.map((side) => {
          const value = values[side]
          const text = texts?.[side] || (value === null || !show ? '' : show(value))
          return (
            <div key={side} className="space-y-1">
              <div className="flex items-baseline justify-between gap-3">
                <dt className="min-w-0 truncate text-xs text-muted-foreground" title={data[side].name}>
                  {data[side].name}
                </dt>
                <dd className={cn('shrink-0 tabular-nums', text ? 'text-lg font-semibold' : 'text-sm text-muted-foreground')}>{text || 'Not known'}</dd>
              </div>
              <div className="h-1.5 overflow-hidden rounded-r-[4px] bg-muted" aria-hidden>
                {value !== null && most > 0 && (
                  <div className={cn('h-full rounded-r-[4px] transition-[width] duration-500 motion-reduce:transition-none', BAR[side])} style={{ width: `${(value / most) * 100}%` }} />
                )}
              </div>
            </div>
          )
        })}
      </dl>
      <div className="mt-auto space-y-1">
        {difference?.text && (
          <p className={cn('flex items-center gap-1.5 text-sm font-medium', VERDICTS[difference.verdict])}>
            <Icon className="size-4 shrink-0" aria-hidden /> {difference.text}
          </p>
        )}
        {note && <p className="text-xs text-muted-foreground wrap-anywhere">{note}</p>}
      </div>
    </section>
  )
}

/** What else is worth knowing about each project as a whole. */
function Numbers({ data }: { data: ProjectComparison }) {
  const rows: { label: string; show: (project: ComparedProject) => ReactNode }[] = [
    { label: 'Status', show: ({ status }) => <StatusBadge status={status} /> },
    {
      label: 'Stock',
      show: ({ buildable, missing }) =>
        buildable === null ? null : missing ? <span className="text-warning">{count(missing, 'part')} short for one unit</span> : `Enough for ${count(buildable, 'unit')}`,
    },
    { label: 'Power, everything active', show: ({ power_w }) => (power_w === null ? null : showPower(power_w)) },
    { label: 'Power on average', show: ({ average_w }) => (average_w === null ? null : showPower(average_w)) },
    {
      label: 'Power budget',
      show: ({ id, power_w, overloaded, open_checks, problems }) => (
        <span className="space-y-1">
          {overloaded.length > 0 && (
            <span className="flex items-start gap-1.5 text-destructive">
              <TriangleAlertIcon className="mt-0.5 size-4 shrink-0" aria-hidden /> Too much load on {joinNames(overloaded)}
            </span>
          )}
          {problems.map((problem) => (
            <span key={problem} className="block text-destructive">
              {problem}
            </span>
          ))}
          <Link to={`/projects/${id}/power`} className="underline underline-offset-4">
            {open_checks ? count(open_checks, 'thing needs', 'things need') + ' attention' : power_w === null ? 'Plan the power' : 'Open the power budget'}
          </Link>
        </span>
      ),
    },
  ]
  return (
    <div className="overflow-x-auto rounded-lg border">
      <table className="w-full table-fixed text-sm">
        <caption className="sr-only">The projects as a whole</caption>
        <SideHead data={data} corner="" />
        <tbody>
          {rows.map(({ label, show }) => (
            <tr key={label} className="border-b align-top last:border-0">
              <th scope="row" className="px-3 py-2.5 text-left font-medium text-muted-foreground wrap-anywhere">
                {label}
              </th>
              {SIDES.map((side) => (
                <td key={side} className="px-3 py-2.5 wrap-anywhere">
                  {show(data[side]) ?? <Nothing />}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

const Nothing = ({ children = 'Not known' }: { children?: string }) => (
  <span className="text-muted-foreground">
    <span aria-hidden>—</span>
    <span className="sr-only">{children}</span>
  </span>
)

/** The names of both projects over their columns, after a first column if there is a text for it. */
function SideHead({ data, corner }: { data: ProjectComparison; corner?: string }) {
  return (
    <thead className="bg-muted/40 text-left">
      <tr className="border-b">
        {corner !== undefined && <td className="w-24 sm:w-52">{corner}</td>}
        {SIDES.map((side) => (
          <th key={side} scope="col" className="px-3 py-2 font-medium wrap-anywhere">
            <span className="flex items-center gap-2">
              <Swatch side={side} />
              <Link to={`/projects/${data[side].id}`} className="min-w-0 underline-offset-4 hover:underline">
                {data[side].name}
              </Link>
            </span>
          </th>
        ))}
      </tr>
    </thead>
  )
}

const TINTS: Partial<Record<Change, Partial<Both<string>>>> = {
  replaced: { first: 'bg-destructive/5', second: 'bg-success/7' },
  added: { second: 'bg-success/7' },
  removed: { first: 'bg-destructive/5' },
}

/** Each part of one project beside what the other has in its place. On a phone, what changed stands above both. */
function PartsTable({ data, rows, costs, units }: { data: ProjectComparison; rows: PartRow[]; costs?: ComparedCosts; units: number }) {
  return (
    <div className="overflow-x-auto rounded-lg border">
      <table className="w-full table-fixed text-sm">
        <caption className="sr-only">The parts beside each other</caption>
        <SideHead data={data} />
        <tbody>
          {rows.map((row) => {
            const { change, first, second } = row
            const { label, color } = CHANGES[change]
            const known = (first ?? second)!
            return (
              <tr key={`${first?.project_id ?? first?.part_number}>${second?.project_id ?? second?.part_number}`} aria-label={`${label}: ${known.part_number}`} className="border-b align-top last:border-0">
                {SIDES.map((side) => {
                  const part = row[side]
                  return (
                    <td key={side} className={cn('px-3 py-2.5 wrap-anywhere', TINTS[change]?.[side])}>
                      {part ? (
                        <PartCell part={part} cost={costs?.[side]} units={units} isChanged={change === 'quantity'}>
                          {(side === 'second' || !second) && change !== 'same' && <Badge className={cn('shrink-0', color)}>{label}</Badge>}
                        </PartCell>
                      ) : (
                        <Nothing>Not in this project</Nothing>
                      )}
                    </td>
                  )
                })}
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

function PartCell({ part, cost, units, isChanged, children }: { part: ComparedPart; cost?: ProjectCost; units: number; isChanged: boolean; children: ReactNode }) {
  const price = costOf(cost, part)
  const url = part.project_id ? `/projects/${part.project_id}` : part.component_id ? partUrl(part.component_id) : ''
  return (
    <div className="space-y-0.5">
      <div className="flex flex-wrap items-start justify-between gap-x-3 gap-y-1">
        <span className="min-w-0">
          <span className={cn('tabular-nums', isChanged ? 'font-semibold' : 'text-muted-foreground')}>{part.quantity.toLocaleString('en-US')} ×</span>{' '}
          {url ? (
            <Link to={url} className="font-medium underline-offset-4 hover:underline">
              {part.part_number}
            </Link>
          ) : (
            <span className="font-medium">{part.part_number}</span>
          )}
        </span>
        {children}
      </div>
      {part.description && <p className="text-muted-foreground">{part.description}</p>}
      <p className="flex flex-wrap gap-x-3 text-xs text-muted-foreground">
        {part.note && <span>{part.note}</span>}
        {!!part.missing && <span className="text-warning">{part.missing.toLocaleString('en-US')} missing from your stock</span>}
        {price && (
          <span className="tabular-nums" title={price.note || undefined}>
            {price.total}
            {units > 1 && ` for ${units.toLocaleString('en-US')} units`}
          </span>
        )}
      </p>
    </div>
  )
}

function SideTable<Value>({ data, caption, rows, children }: { data: ProjectComparison; caption: string; rows: Both<Value | null>[]; children: (value: Value) => ReactNode }) {
  return (
    <div className="overflow-x-auto rounded-lg border">
      <table className="w-full table-fixed text-sm">
        <caption className="sr-only">{caption}</caption>
        <SideHead data={data} />
        <tbody>
          {rows.map((row, index) => (
            <tr key={index} className="border-b align-top last:border-0">
              {SIDES.map((side) => {
                const value = row[side]
                return (
                  <td key={side} className="px-3 py-2.5 wrap-anywhere">
                    {value === null ? <Nothing>Not in this project</Nothing> : children(value)}
                  </td>
                )
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function RailCell({ rail }: { rail: ComparedRail }) {
  const { name, voltage_v, made_by, current_a, limit_a, percent, heat_w, battery_hours, state } = rail
  return (
    <div className="space-y-0.5">
      <p>
        <span className="font-medium">{name}</span> {name !== `${voltage_v} V` && <span className="text-muted-foreground">{voltage_v} V</span>}
      </p>
      {made_by && <p className="text-xs text-muted-foreground">from {made_by}</p>}
      <p className={cn('tabular-nums', state === 'over' && 'text-destructive', state === 'nearly-full' && 'text-warning')}>
        {showCurrent(current_a)}
        {limit_a !== null && ` of ${showCurrent(limit_a)}`}
        {percent !== null && ` (${Math.round(percent)}%)`}
        {state === 'over' && ', too much'}
      </p>
      {!!heat_w && heat_w > 0 && <p className="text-xs text-muted-foreground tabular-nums">{showPower(heat_w)} of heat</p>}
      {battery_hours !== null && <p className="text-xs text-muted-foreground tabular-nums">lasts {showDuration(battery_hours)}</p>}
    </div>
  )
}

const DrawCell = ({ draw: { part_number, active_a, average_a } }: { draw: Draw }) => (
  <div className="space-y-0.5">
    <p className="font-medium">{part_number}</p>
    <p className="tabular-nums">
      {showCurrent(active_a)} <span className="text-muted-foreground">active</span>
    </p>
    <p className="text-xs text-muted-foreground tabular-nums">{showCurrent(average_a)} on average</p>
  </div>
)
