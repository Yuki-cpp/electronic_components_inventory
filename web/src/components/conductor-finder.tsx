/** The calculator for the width of a trace and the gauge of a cable. */
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { TriangleAlertIcon } from 'lucide-react'
import { useEffect } from 'react'
import { useSearchParams } from 'react-router'

import { LoadingRows, Problem } from '@/components/common'
import { LabeledField } from '@/components/part-fields'
import { Input } from '@/components/ui/input'
import { WidthOptionFields } from '@/components/width-options'
import { request } from '@/lib/api'
import { DEFAULT_OPTIONS, drawingScale, explainSize, showArea, showLoss, showWidth, type Sizes, type WidthOptions } from '@/lib/conductors'
import { useDebounced, useStored } from '@/lib/hooks'
import { showCurrent, showPower } from '@/lib/power'

export const WIDTH = 'width'
type Fields = WidthOptions & Record<'current' | 'voltage' | 'trace' | 'cable', string>

const DEFAULTS: Fields = { ...DEFAULT_OPTIONS, current: '1', voltage: '5', trace: '50', cable: '' }

export function ConductorFinder() {
  const [parameters, setParameters] = useSearchParams()
  const [saved, setSaved] = useStored<Partial<Fields>>('conductors', {})
  const fields = { ...DEFAULTS, ...saved }
  const change = (changes: Partial<Fields>) => setSaved({ ...fields, ...changes })
  // The power page of a project leads here with what it knows of a rail in the address. A length it does not know is empty.
  const isGiven = parameters.has('current')
  const project = parameters.get('project')
  useEffect(() => {
    if (!isGiven) return
    const given = Object.keys(DEFAULTS).map((name) => [name, parameters.get(name)])
    change({ trace: '', cable: '', ...Object.fromEntries(given.filter(([, value]) => value !== null)) })
    setParameters({ type: WIDTH, ...(project && { project }) }, { replace: true })
    // Only once for each rail.
    // oxlint-disable-next-line react-hooks/exhaustive-deps
  }, [isGiven])
  const query = useDebounced(JSON.stringify(fields))
  const { data, error } = useQuery({
    queryKey: ['calculators', WIDTH, query],
    queryFn: () => request<{ errors: string[]; sizes: Sizes | null }>('calculators/width', { query: JSON.parse(query) as Record<string, string> }),
    placeholderData: keepPreviousData,
  })
  const input = (name: keyof Fields, label: string, hint = '') => (
    <LabeledField label={label}>
      {(id) => (
        <>
          <Input id={id} autoComplete="off" className="pointer-coarse:h-11" value={fields[name]} onChange={(event) => change({ [name]: event.target.value })} />
          {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
        </>
      )}
    </LabeledField>
  )
  return (
    <div className="grid items-start gap-6 lg:grid-cols-[20rem_minmax(0,1fr)]">
      <section aria-label="What you need" className="space-y-4 rounded-xl border p-5">
        <p className="text-sm text-muted-foreground">How wide a copper trace must be for a current, and how thick a cable.</p>
        {input('current', 'Current (A)', 'Such as 1.5, or 500m for 500 mA.')}
        {input('voltage', 'Voltage (V)')}
        {input('trace', 'Length of the trace (mm)', 'One way. A ground plane usually brings the current back.')}
        {input('cable', 'Length of the cable (cm)', 'From end to end. The app counts it there and back.')}
        <WidthOptionFields
          options={fields}
          onChoose={change}
          input={(name, id) => (
            <Input id={id} autoComplete="off" className="pointer-coarse:h-11" value={fields[name]} onChange={(event) => change({ [name]: event.target.value })} />
          )}
        />
      </section>
      <div className="min-w-0 space-y-6">
        <Problem error={error ?? data?.errors} />
        {!data && !error && <LoadingRows rows={4} label="Working out the sizes" />}
        {data?.sizes && <Outcome sizes={data.sizes} />}
        <p className="text-sm text-muted-foreground">
          These are estimates for a single trace. Nearby copper planes cool it, and other warm traces heat it. The IPC-2221 curves are strict for inner layers,
          where IPC-2152 allows far thinner traces.
        </p>
      </div>
    </div>
  )
}

function Outcome({ sizes }: { sizes: Sizes }) {
  const { outer, inner, cable } = sizes
  const isBeyond = outer.is_beyond || inner.is_beyond
  const traces = [
    ['Outer layer', outer],
    ['Inner layer', inner],
  ] as const
  return (
    <section aria-label="Sizes" className="overflow-hidden rounded-xl border bg-card">
      <Drawing sizes={sizes} />
      <div className="grid divide-y border-t sm:grid-cols-3 sm:divide-x sm:divide-y-0">
        {traces.map(([label, trace]) => (
          <Size
            key={label}
            label={label}
            value={showWidth(trace.width_mm)}
            note={explainSize(trace)}
            rows={[
              ['Gets warmer by', `${Number(trace.rise_c.toPrecision(2))} °C`],
              ['Voltage loss', showLoss(trace) || 'Enter a length'],
              ...(trace.loss_w === null ? [] : [['Heat in the trace', showPower(trace.loss_w)] as [string, string]]),
            ]}
          />
        ))}
        {cable ? (
          <Size
            label="Cable"
            value={`${cable.awg} AWG`}
            note={explainSize(cable)}
            rows={[
              ['Copper', showArea(cable.area_mm2)],
              ['Can carry', showCurrent(cable.rated_a)],
              ['Voltage loss', showLoss(cable) || 'Enter a length'],
            ]}
          />
        ) : (
          <Size label="Cable" value="–" note="Even 10 AWG is too thin. Use several wires, a higher voltage or a shorter cable." rows={[]} />
        )}
      </div>
      {isBeyond && (
        <p role="alert" className="flex items-start gap-2 border-t bg-warning/10 px-5 py-3 text-sm">
          <TriangleAlertIcon className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden />
          The curves end at about 35 A and 10 mm. Beyond that, use a copper area, thicker copper or several layers, and measure how warm it gets.
        </p>
      )}
    </section>
  )
}

function Size({ label, value, note, rows }: { label: string; value: string; note: string; rows: [string, string][] }) {
  return (
    <div role="group" aria-label={label} className="p-5">
      <p className="text-sm text-muted-foreground">{label}</p>
      <p className="text-3xl font-semibold tracking-tight tabular-nums">{value}</p>
      <p className="text-xs text-muted-foreground">{note}</p>
      <dl className="mt-3 space-y-2 text-sm">
        {rows.map(([name, text]) => (
          <div key={name}>
            <dt className="text-xs text-muted-foreground">{name}</dt>
            <dd className="tabular-nums">{text}</dd>
          </div>
        ))}
      </dl>
    </div>
  )
}

const COPPER = '#c77b3b'
const MOVES = 'transition-all duration-300 motion-reduce:transition-none'

/** A cut through the board and the cable, with the widths to the same scale. */
function Drawing({ sizes }: { sizes: Sizes }) {
  const { outer, inner, cable } = sizes
  const scale = drawingScale(sizes, 260, 80)
  const radius = cable ? (Math.sqrt((4 * cable.area_mm2) / Math.PI) * scale) / 2 : 0
  const text = 'fill-foreground text-[11px] font-medium'
  const trace = (width: number, y: number, label: string) => {
    const size = width * scale
    return (
      <>
        <rect x={180 - size / 2} y={y} width={size} height={8} rx={1} fill={COPPER} className={MOVES} />
        <text x={180} y={y - 7} textAnchor="middle" className={text}>
          {label} {showWidth(width)}
        </text>
      </>
    )
  }
  return (
    <svg
      viewBox="0 0 520 190"
      role="img"
      aria-label={`A cut through the board: outer layer ${showWidth(outer.width_mm)}, inner layer ${showWidth(inner.width_mm)}${cable ? `, cable ${cable.awg} AWG` : ''}`}
      className="mx-auto block w-full max-w-2xl p-4"
    >
      <rect x={30} y={48} width={300} height={96} rx={3} className="fill-success/15 stroke-success/40" />
      {trace(outer.width_mm, 40, 'Outer')}
      {trace(inner.width_mm, 100, 'Inner')}
      <text x={180} y={164} textAnchor="middle" className="fill-muted-foreground text-[10px]">
        The board, cut through
      </text>
      {cable && (
        <>
          <circle cx={430} cy={92} r={radius + 7} className={`fill-muted stroke-border ${MOVES}`} />
          <circle cx={430} cy={92} r={radius} fill={COPPER} className={MOVES} />
          <text x={430} y={33} textAnchor="middle" className={text}>
            {cable.awg} AWG
          </text>
          <text x={430} y={164} textAnchor="middle" className="fill-muted-foreground text-[10px]">
            The wire, cut through
          </text>
        </>
      )}
      <text x={260} y={184} textAnchor="middle" className="fill-muted-foreground text-[10px]">
        Widths to scale, copper drawn thicker
      </text>
    </svg>
  )
}
