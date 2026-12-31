/** The calculators that the parts of a project call for, opened with what the project already knows, such as the voltage of a rail. */
import { ArrowLeftIcon, ArrowRightIcon, CalculatorIcon } from 'lucide-react'
import { Link, useParams } from 'react-router'

import { Empty, LoadingRows, Page, PageHeader, Problem } from '@/components/common'
import { HelpButton } from '@/components/feature-guide'
import { ProjectNav } from '@/components/project-nav'
import { WIDTHS_ANCHOR } from '@/components/rail-widths'
import { usePower, type Load, type PowerBudget } from '@/lib/power'
import { useUsableParts } from '@/lib/queries'
import { joinNames } from '@/lib/text'
import type { CalculatorKind, UsablePart } from '@/lib/types'
import { KINDS, WIDTH_CALCULATOR } from './calculators'

interface Suggestion {
  load: Load
  kind: CalculatorKind
  /** What the calculator is opened with. */
  given: Record<string, string>
  /** What the project gave, in words. */
  from: string[]
}

/** What a calculator can take from the project for one of its parts. */
function suggest(load: Load, usable: UsablePart | undefined, power: PowerBudget): Suggestion | null {
  const kind = usable?.calculator
  if (!kind) return null
  const given: Record<string, string> = {}
  const from: string[] = []
  const rail = power.rails.find(({ id }) => id === load.inputs[0]?.rail_id)
  if (rail && (kind === 'led' || kind === 'divider')) {
    given[kind === 'led' ? 'supply' : 'vin'] = rail.voltage_v
    from.push(`${rail.voltage_v} V from ${rail.name}`)
  }
  const vout = load.params.find(({ key }) => key === 'vout')?.value
  if (vout && kind === 'feedback') {
    given.vout = vout
    from.push(`the output of ${vout} V that the project chose`)
  }
  return { load, kind, given, from }
}

export function ProjectCalculatorsPage() {
  const { id = '' } = useParams()
  const power = usePower(id)
  const usable = useUsableParts()
  const parts = new Map((usable.data?.parts ?? []).map((part) => [part.part.id, part]))
  const suggestions = power.data
    ? power.data.loads.flatMap((load) => {
        const found = load.component_id ? suggest(load, parts.get(load.component_id), power.data) : null
        return found ? [found] : []
      })
    : []
  const isLoading = !power.data || !usable.data
  return (
    <Page>
      <Link to={`/projects/${id}`} className="-mb-3 inline-flex w-fit items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
        <ArrowLeftIcon className="size-4" aria-hidden /> {power.data?.name ?? 'The project'}
      </Link>
      <PageHeader
        title={`Calculators for ${power.data?.name ?? 'the project'}`}
        text="The parts of this project that need a value worked out, with what the project already knows filled in."
      >
        <HelpButton feature="calculators" project={id} />
      </PageHeader>
      <ProjectNav project={id} />
      <Problem error={power.error ?? usable.error} />
      {isLoading && !power.error && !usable.error && <LoadingRows label="Looking at its parts" />}
      {!isLoading && !suggestions.length && (
        <Empty icon={CalculatorIcon} title="No part here calls for a calculator">
          LEDs, adjustable regulators and crystals do, once their datasheet values are filled in. The calculators below work for any part.
        </Empty>
      )}
      {suggestions.length > 0 && (
        <ul className="grid gap-3 sm:grid-cols-2">
          {suggestions.map(({ load, kind, given, from }) => {
            const calculator = KINDS.find(({ value }) => value === kind)!
            const query = new URLSearchParams({
              type: kind,
              part: load.component_id ?? '',
              project: id,
              ...given,
            })
            return (
              <li key={load.line_id}>
                <Link
                  to={`/calculators?${query}`}
                  className="group flex h-full flex-col gap-1 rounded-xl border bg-card p-4 outline-none hover:border-primary/50 focus-visible:ring-[3px] focus-visible:ring-ring/50"
                >
                  <span className="text-xs font-medium tracking-wide text-muted-foreground uppercase">{calculator.label}</span>
                  <span className="font-semibold wrap-anywhere">
                    {load.pieces > 1 && <span className="font-normal text-muted-foreground">{load.pieces} × </span>}
                    {load.part_number}
                  </span>
                  <span className="text-sm text-muted-foreground">{from.length ? `Opens with ${from.join(' and ')}.` : calculator.text}</span>
                  <span className="mt-auto inline-flex items-center gap-1 pt-2 text-sm text-primary">
                    Work it out <ArrowRightIcon className="size-4 transition-transform group-hover:translate-x-0.5" aria-hidden />
                  </span>
                </Link>
              </li>
            )
          })}
        </ul>
      )}
      {!!power.data?.rails.length && (
        <Link
          to={`/projects/${id}/power#${WIDTHS_ANCHOR}`}
          className="group flex flex-col gap-1 rounded-xl border bg-card p-4 outline-none hover:border-primary/50 focus-visible:ring-[3px] focus-visible:ring-ring/50"
        >
          <span className="text-xs font-medium tracking-wide text-muted-foreground uppercase">{WIDTH_CALCULATOR.label}</span>
          <span className="font-semibold wrap-anywhere">{joinNames(power.data.rails.map(({ name }) => name))}</span>
          <span className="inline-flex items-center gap-1 text-sm text-primary">
            See the width for each rail <ArrowRightIcon className="size-4 transition-transform group-hover:translate-x-0.5" aria-hidden />
          </span>
        </Link>
      )}
      <section aria-label="Every calculator" className="space-y-2">
        <h2 className="font-semibold">Every calculator</h2>
        <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {[...KINDS, WIDTH_CALCULATOR].map(({ value, label, text }) => (
            <li key={value}>
              <Link
                to={`/calculators?${new URLSearchParams({ type: value, project: id })}`}
                className="block h-full rounded-lg border p-3 text-sm outline-none hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50"
              >
                <span className="font-medium">{label}</span>
                <span className="block text-muted-foreground">{text}</span>
              </Link>
            </li>
          ))}
        </ul>
      </section>
    </Page>
  )
}
