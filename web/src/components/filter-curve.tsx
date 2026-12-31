/** What a filter lets through at each frequency, with a band for the tolerances of its parts. */
import { ActivityIcon, TableIcon } from 'lucide-react'
import { useEffect, useId, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react'

import { Button } from '@/components/ui/button'
import { DECADES, firstDecade, FLOOR, gainAt, readAt, showFrequency, showGain, showGains, showPhase, showShare, type Pass, type Reading } from '@/lib/filter-curve'
import { useGlide } from '@/lib/hooks'
import type { CalculatorResult } from '@/lib/types'

const HEIGHT = 300
const PLOT = { left: 52, right: 24, top: 30, bottom: 28 }
const SAMPLES = 160
const GAINS = [0, -10, -20, -30, -40]
/** How far an arrow key moves the reading, in decades. */
const STEP = 0.05

const y = (gain: number) => PLOT.top + (gain / FLOOR) * (HEIGHT - PLOT.top - PLOT.bottom)

interface FilterCurveProps {
  result: CalculatorResult
  /** The cutoff frequency that was asked for. */
  wanted: number
  pass: Pass
}

export function FilterCurve({ result, wanted, pass }: FilterCurveProps) {
  const [asTable, setAsTable] = useState(false)
  const id = useId()
  return (
    <section aria-labelledby={id} className="space-y-3 rounded-xl border bg-card p-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id={id} className="flex items-center gap-2 text-sm font-semibold">
          <ActivityIcon className="size-4 shrink-0 text-muted-foreground" aria-hidden /> Frequency response
        </h2>
        <Button variant="outline" size="sm" className="pointer-coarse:h-9" aria-pressed={asTable} onClick={() => setAsTable(!asTable)}>
          <TableIcon /> {asTable ? 'Show the curve' : 'Show as a table'}
        </Button>
      </div>
      {asTable ? <CurveTable result={result} wanted={wanted} pass={pass} /> : <Curve result={result} wanted={wanted} pass={pass} />}
      <p className="text-xs text-muted-foreground">
        {result.value_range
          ? 'The band is the worst case with the tolerances of the parts.'
          : 'There is no band, because the tolerance of a part is not filled in.'}{' '}
        What you connect to the output changes the curve, unless its resistance is far above that of R.
      </p>
    </section>
  )
}

function Curve({ result, wanted, pass }: FilterCurveProps) {
  const box = useRef<HTMLDivElement>(null)
  const clip = useId()
  const [width, setWidth] = useState(640)
  /** The frequency to read, as its power of ten. */
  const [read, setRead] = useState<number | null>(null)
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setWidth(Math.max(entry.contentRect.width, 240)))
    observer.observe(box.current!)
    return () => observer.disconnect()
  }, [])
  const start = firstDecade(wanted)
  const [low, high] = result.value_range ?? [result.value, result.value]
  // Everything glides in powers of ten. The last one goes from a low-pass at 0 to a high-pass at 1.
  const [first, cutoff, lowest, highest, asked, turn] = useGlide([
    start,
    ...[result.value, low, high, wanted].map(Math.log10),
    pass === 'high' ? 1 : 0,
  ])
  const inner = width - PLOT.left - PLOT.right
  const x = (power: number) => PLOT.left + ((power - first) / DECADES) * inner
  const gain = (power: number, at: number) => {
    const ratio = 10 ** (power - at)
    return (1 - turn) * gainAt(ratio, 'low') + turn * gainAt(ratio, 'high')
  }
  const powers = Array.from({ length: SAMPLES + 1 }, (_, index) => first + (index / SAMPLES) * DECADES)
  const line = (at: number, from = powers) => from.map((power) => `${x(power).toFixed(1)} ${y(gain(power, at)).toFixed(1)}`).join('L')
  const ticks = Array.from({ length: DECADES + 2 }, (_, index) => Math.floor(first) + index).filter(
    (power) => power >= first - 1e-6 && power <= first + DECADES + 1e-6,
  )
  const isHigh = pass === 'high'
  const limit = (power: number) => Math.min(start + DECADES, Math.max(start, power))
  const reading = read === null ? null : readAt(10 ** limit(read), result, pass)

  const point = (event: PointerEvent) => {
    const left = event.clientX - box.current!.getBoundingClientRect().left
    setRead(limit(start + ((left - PLOT.left) / inner) * DECADES))
  }
  const press = (event: KeyboardEvent) => {
    const from = limit(read ?? Math.log10(result.value))
    const next = {
      ArrowRight: from + STEP,
      ArrowUp: from + STEP,
      ArrowLeft: from - STEP,
      ArrowDown: from - STEP,
      PageUp: from + 1,
      PageDown: from - 1,
      Home: start,
      End: start + DECADES,
    }[event.key]
    if (event.key === 'Escape') setRead(null)
    if (next === undefined) return
    event.preventDefault()
    setRead(limit(next))
  }

  const spoken = reading ?? readAt(result.value, result, pass)
  return (
    <div ref={box} className="relative">
      <svg
        role="img"
        aria-label={`Frequency response of a ${pass}-pass filter with its cutoff at ${result.output}${result.range ? `, from ${result.range.join(' to ')} with the tolerances` : ''}`}
        width="100%"
        height={HEIGHT}
        viewBox={`0 0 ${width} ${HEIGHT}`}
        className="block fill-none"
      >
        <clipPath id={clip}>
          <rect x={PLOT.left} y={PLOT.top - 6} width={inner} height={HEIGHT - PLOT.top - PLOT.bottom + 6} />
        </clipPath>
        {GAINS.map((step) => (
          <g key={step}>
            <path d={`M${PLOT.left} ${y(step)}H${width - PLOT.right}`} className="stroke-border" />
            <text x={PLOT.left - 8} y={y(step) + 4} textAnchor="end" className="fill-muted-foreground text-[11px] tabular-nums">
              {step ? `−${-step}` : '0 dB'}
            </text>
          </g>
        ))}
        {ticks.map((power) => (
          <g key={power}>
            <path d={`M${x(power)} ${PLOT.top}V${y(FLOOR)}`} className="stroke-border" />
            <text
              x={x(power)}
              y={HEIGHT - 8}
              textAnchor="middle"
              className="fill-muted-foreground text-[11px] tabular-nums"
            >
              {showFrequency(10 ** power)}
            </text>
          </g>
        ))}
        <path d={`M${PLOT.left} ${y(gainAt(1, pass))}H${width - PLOT.right}`} strokeDasharray="6 4" className="stroke-muted-foreground stroke-[1.5]" />
        {/* The curve is far from these ends of the lines. */}
        <text
          x={isHigh ? PLOT.left + 6 : width - PLOT.right - 6}
          y={y(-3) + 15}
          textAnchor={isHigh ? 'start' : 'end'}
          className="fill-muted-foreground text-[11px]"
        >
          −3 dB
        </text>
        <path d={`M${x(asked)} ${y(0)}V${y(FLOOR)}`} strokeDasharray="6 4" className="stroke-muted-foreground stroke-[1.5]" />
        <text
          x={x(asked) + (isHigh ? 8 : -8)}
          y={y(FLOOR) - 10}
          textAnchor={isHigh ? 'start' : 'end'}
          className="fill-muted-foreground text-[11px]"
        >
          Wanted {showFrequency(wanted)}
        </text>
        <g clipPath={`url(#${clip})`}>
          {result.value_range && <path data-band d={`M${line(lowest)}L${line(highest, powers.toReversed())}Z`} className="fill-primary/25" />}
          <path data-curve d={`M${line(cutoff)}`} strokeLinejoin="round" strokeLinecap="round" className="stroke-primary stroke-2" />
        </g>
        {reading && <path d={`M${x(Math.log10(reading.frequency))} ${y(0)}V${y(FLOOR)}`} className="stroke-foreground" />}
        <circle cx={x(cutoff)} cy={y(gain(cutoff, cutoff))} r={5} className="fill-primary stroke-card stroke-2" />
        <text x={x(cutoff)} y={y(0) - 11} textAnchor="middle" className="fill-foreground text-xs font-semibold tabular-nums">
          {result.output}
        </text>
        {reading && (
          <circle
            cx={x(Math.log10(reading.frequency))}
            cy={y(Math.max(FLOOR, reading.gain))}
            r={4}
            className="fill-foreground stroke-card stroke-2"
          />
        )}
      </svg>
      <div
        role="slider"
        tabIndex={0}
        aria-label="Read the curve at a frequency"
        aria-valuemin={start}
        aria-valuemax={start + DECADES}
        aria-valuenow={Number(limit(Math.log10(spoken.frequency)).toFixed(3))}
        aria-valuetext={describe(spoken)}
        className="absolute cursor-crosshair touch-pan-y rounded-sm outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
        style={{ left: PLOT.left, right: PLOT.right, top: PLOT.top - 6, bottom: PLOT.bottom }}
        onPointerMove={point}
        onPointerDown={point}
        onPointerLeave={() => setRead(null)}
        onBlur={() => setRead(null)}
        onKeyDown={press}
      />
      {reading && <Tooltip reading={reading} place={x(Math.log10(reading.frequency))} width={width} />}
    </div>
  )
}

const describe = ({ frequency, gain, range, phase }: Reading) =>
  `${showFrequency(frequency)}: ${showGain(gain)}, ${showShare(gain)} of the input${range ? `, ${showGains(range)} with the tolerances` : ''}, phase ${showPhase(phase)}`

function Tooltip({ reading: { frequency, gain, range, phase }, place, width }: { reading: Reading; place: number; width: number }) {
  return (
    <div
      role="tooltip"
      className="pointer-events-none absolute z-10 rounded-md border bg-popover px-2.5 py-1.5 text-xs text-popover-foreground tabular-nums shadow-md"
      // On the side with more room, and low, where it covers the least of the curve.
      style={{
        bottom: PLOT.bottom + 30,
        maxWidth: Math.max(place, width - place) - 12,
        ...(place < width / 2 ? { left: place + 12 } : { right: width - place + 12 }),
      }}
    >
      <p className="text-muted-foreground">{showFrequency(frequency)}</p>
      <p>
        <b className="font-semibold">{showGain(gain)}</b> <span className="text-muted-foreground">{showShare(gain)} of the input</span>
      </p>
      {range && (
        <p>
          {showGains(range)} <span className="text-muted-foreground">with tolerances</span>
        </p>
      )}
      <p>
        {showPhase(phase)} <span className="text-muted-foreground">phase</span>
      </p>
    </div>
  )
}

function CurveTable({ result, wanted, pass }: FilterCurveProps) {
  const start = firstDecade(wanted)
  const steps = Array.from({ length: DECADES + 1 }, (_, index) => 10 ** (start + index))
  const rows = [...steps, wanted, result.value].sort((a, b) => a - b).filter((frequency, index, all) => frequency !== all[index - 1])
  const name = (frequency: number) => (frequency === result.value ? 'cutoff' : frequency === wanted ? 'wanted' : '')
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm tabular-nums">
        <caption className="sr-only">Frequency response</caption>
        <thead className="text-left text-muted-foreground">
          <tr>
            <th className="py-1.5 pr-4 font-medium">Frequency</th>
            <th className="py-1.5 pr-4 text-right font-medium">Gain</th>
            {result.value_range && <th className="py-1.5 pr-4 text-right font-medium">With the tolerances</th>}
            <th className="py-1.5 pr-4 text-right font-medium">Of the input</th>
            <th className="py-1.5 text-right font-medium">Phase</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((frequency) => {
            const { gain, range, phase } = readAt(frequency, result, pass)
            return (
              <tr key={frequency} className="border-t">
                <td className="py-1.5 pr-4 whitespace-nowrap">
                  {showFrequency(frequency)} <span className="text-muted-foreground">{name(frequency)}</span>
                </td>
                <td className="py-1.5 pr-4 text-right whitespace-nowrap">{showGain(gain)}</td>
                {range && <td className="py-1.5 pr-4 text-right whitespace-nowrap">{showGains(range)}</td>}
                <td className="py-1.5 pr-4 text-right">{showShare(gain)}</td>
                <td className="py-1.5 text-right">{showPhase(phase)}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}
