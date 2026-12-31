/** How wide the trace and how thick the cable of each supply rail must be, on the power page of a project. */
import { CalculatorIcon, RulerIcon, TriangleAlertIcon } from 'lucide-react'
import { useEffect, useRef } from 'react'
import { Link, useLocation } from 'react-router'

import { LoadingRows, Problem } from '@/components/common'
import { WIDTH } from '@/components/conductor-finder'
import { HelpButton } from '@/components/feature-guide'
import { SavedInput } from '@/components/saved-input'
import { Button } from '@/components/ui/button'
import { WidthOptionFields } from '@/components/width-options'
import { request } from '@/lib/api'
import { CHOICES, explainSize, lengthInput, showArea, showLoss, showWidth, useRailWidths, type RailWidth, type WidthOptions } from '@/lib/conductors'
import { showCurrent } from '@/lib/power'
import { usePowerFlow } from '@/lib/power-flow'
import { useChange } from '@/lib/queries'

/** Where the calculators of a project lead to. */
export const WIDTHS_ANCHOR = 'trace-widths'

export function RailWidths({ project }: { project: string }) {
  const { data, error } = useRailWidths(project)
  const { hash } = useLocation()
  const section = useRef<HTMLElement>(null)
  // The diagram above gets its height once it is loaded, and would push this section away.
  const isReady = !usePowerFlow(project, 'active').isPending && !!data
  useEffect(() => {
    if (!isReady || hash !== `#${WIDTHS_ANCHOR}`) return
    // After the app has gone to the top of the new page.
    const frame = requestAnimationFrame(() => section.current?.scrollIntoView())
    return () => cancelAnimationFrame(frame)
  }, [isReady, hash])
  return (
    <section ref={section} id={WIDTHS_ANCHOR} aria-label="Trace and wire width" className="scroll-mt-4 space-y-3">
      <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
      <div className="min-w-0 flex-1 basis-72 space-y-1">
        <h2 className="flex items-center gap-2 font-semibold">
          <RulerIcon className="size-4 shrink-0 text-muted-foreground" aria-hidden /> Trace and wire width
        </h2>
        <p className="text-sm text-muted-foreground">
          What each rail needs with everything on it active at once, up to where it splits. Enter a length to see the voltage lost on the way.
        </p>
      </div>
        <HelpButton feature="widths" project={project} />
      </div>
      <Problem error={error} />
      {!data && !error && <LoadingRows rows={2} label="Working out the widths" />}
      {data && (
        <>
          <Options project={project} options={data.options} />
          <ul className="space-y-2">
            {data.rails.map((rail) => (
              <Rail key={rail.rail_id} project={project} rail={rail} options={data.options} />
            ))}
          </ul>
        </>
      )}
    </section>
  )
}

function Options({ project, options }: { project: string; options: WidthOptions }) {
  const change = useChange((changes: Partial<WidthOptions>) => request(`projects/${project}/power/widths`, { method: 'PATCH', body: changes }), {
    queue: `widths ${project}`,
  })
  const copper = CHOICES.copper_oz.find(({ value }) => value === options.copper_oz)!.label.split(',')[0]
  return (
    <details className="rounded-lg border">
      <summary className="px-4 py-3 text-sm">
        <span className="font-medium">For all rails:</span>{' '}
        <span className="text-muted-foreground">
          {copper} copper, at most {options.rise_c} °C warmer and {options.max_loss_percent}% lost, {options.standard.toUpperCase()}
        </span>
      </summary>
      <div className="grid gap-4 border-t p-4 sm:grid-cols-2 lg:grid-cols-3">
        <WidthOptionFields
          options={options}
          onChoose={(changes) => change.mutate(changes)}
          input={(name, id) => <SavedInput id={id} value={options[name]} onSave={(text) => change.mutateAsync({ [name]: text })} />}
        />
      </div>
    </details>
  )
}

function Rail({ project, rail, options }: { project: string; rail: RailWidth; options: WidthOptions }) {
  const { name, voltage_v, current_a, sizes } = rail
  const change = useChange(
    (lengths: { trace_mm?: string; cable_mm?: string }) => request(`projects/${project}/power/widths/${rail.rail_id}`, { method: 'PATCH', body: lengths }),
    { queue: `widths ${project}` },
  )
  const trace = lengthInput(rail.trace_mm, 'mm')
  const cable = lengthInput(rail.cable_mm, 'cm')
  const query = new URLSearchParams({
    type: WIDTH,
    project,
    // All digits, so that the calculator gives the same.
    current: String(Number(current_a.toPrecision(12))),
    voltage: voltage_v,
    ...(trace && { trace }),
    ...(cable && { cable }),
    ...options,
  })
  return (
    <li>
      <div role="group" aria-label={`Width for ${name}`} className="grid gap-x-6 gap-y-3 rounded-xl border bg-card p-3 pl-4 text-sm md:grid-cols-[minmax(0,1fr)_minmax(0,1.6fr)_minmax(0,1.3fr)]">
      <div className="flex min-w-0 items-start justify-between gap-2 md:block">
        <div className="min-w-0">
          <p className="font-medium wrap-anywhere">{name}</p>
          <p className="text-xs text-muted-foreground tabular-nums">
            {voltage_v} V · {current_a ? showCurrent(current_a) : 'no current yet'}
          </p>
        </div>
        {sizes && (
          <Button asChild variant="link" size="sm" className="h-auto p-0 text-xs has-[>svg]:px-0 md:mt-1.5 pointer-coarse:py-2">
            <Link to={`/calculators?${query}`} aria-label={`Open ${name} in the calculator`}>
              <CalculatorIcon /> Calculator
            </Link>
          </Button>
        )}
      </div>
      {sizes ? (
        <>
          <Way label="Trace" aria={`Length of the trace of ${name}`} placeholder="e.g. 50 mm" value={trace} onSave={(trace_mm) => change.mutateAsync({ trace_mm })}>
            <p className="flex flex-wrap gap-x-4 tabular-nums">
              <span>
                <span className="text-muted-foreground">Outer</span> <b className="font-semibold">{showWidth(sizes.outer.width_mm)}</b>
              </span>
              <span>
                <span className="text-muted-foreground">Inner</span> <b className="font-semibold">{showWidth(sizes.inner.width_mm)}</b>
              </span>
            </p>
            <Note text={explainSize(sizes.outer)} loss={showLoss(sizes.outer)} where=" on an outer layer" />
            {(sizes.outer.is_beyond || sizes.inner.is_beyond) && (
              <p className="flex items-start gap-1.5 text-xs text-warning">
                <TriangleAlertIcon className="mt-px size-3.5 shrink-0" aria-hidden /> More than the curves were made for. Use a copper area.
              </p>
            )}
          </Way>
          <Way label="Cable" aria={`Length of the cable of ${name}`} placeholder="e.g. 30 cm" value={cable} onSave={(cable_mm) => change.mutateAsync({ cable_mm })}>
            {sizes.cable ? (
              <>
                <p className="tabular-nums">
                  <b className="font-semibold">{sizes.cable.awg} AWG</b> <span className="text-muted-foreground">{showArea(sizes.cable.area_mm2)}</span>
                </p>
                <Note text={explainSize(sizes.cable)} loss={showLoss(sizes.cable)} />
              </>
            ) : (
              <p className="text-xs text-warning">Even 10 AWG is too thin. Use several wires.</p>
            )}
          </Way>
        </>
      ) : (
        <p className="text-muted-foreground md:col-span-2">Enter what its parts draw to see its widths.</p>
      )}
      </div>
    </li>
  )
}

function Note({ text, loss, where = '' }: { text: string; loss: string; where?: string }) {
  return <p className="text-xs text-muted-foreground">{loss ? `${text}. Loses ${loss}${where}` : text}</p>
}

/** One way to carry the current, with its length. */
function Way({ label, aria, placeholder, value, onSave, children }: {
  label: string
  aria: string
  placeholder: string
  value: string
  onSave: (text: string) => Promise<unknown>
  children: React.ReactNode
}) {
  return (
    <div className="flex min-w-0 items-start gap-3">
      <label className="grid w-30 shrink-0 gap-1 text-xs text-muted-foreground">
        {label}
        <SavedInput aria-label={aria} className="h-8 text-foreground pointer-coarse:h-11" placeholder={placeholder} value={value} onSave={onSave} />
      </label>
      <div className="min-w-0 space-y-0.5 pt-4">{children}</div>
    </div>
  )
}
