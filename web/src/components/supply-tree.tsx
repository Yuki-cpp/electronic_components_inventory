/** A design of the supply designer, drawn as a tree from the power source to each voltage. */
import { cn } from 'cn'
import { BatteryIcon, FlameIcon, PlugIcon, ShoppingCartIcon, TriangleAlertIcon } from 'lucide-react'
import { useLayoutEffect, useRef, useState } from 'react'
import { Link } from 'react-router'

import { Badge } from '@/components/ui/badge'
import { showCurrent, showPower } from '@/lib/power'
import { CARD, fitCards, layoutDesign, TOPOLOGIES, volts, wireWidth, type Design, type DesignRail, type NeedForm, type SourceForm } from '@/lib/supply-designer'
import { joinNames, partUrl } from '@/lib/text'

const COLORS = 8

/** The color of each voltage, the same in every design. The source has the first one. */
export function colorsOf(designs: Design[]) {
  const found = new Map<number, number>()
  for (const { rails } of designs) for (const { voltage_v } of rails) if (!found.has(voltage_v)) found.set(voltage_v, found.size + 2)
  return (voltage: number | null) => {
    const index = voltage === null ? 1 : (found.get(voltage) ?? COLORS + 1)
    return index > COLORS ? 'var(--flow-other)' : `var(--flow-${index})`
  }
}

type ColorOf = ReturnType<typeof colorsOf>

const makerOf = ({ regulator }: DesignRail) => regulator?.part_number ?? 'straight from the source'

/** The design in one sentence, for a screen reader. */
export function describeDesign(design: Design, source: string) {
  const name = (id: number | null) => (id === null ? source : volts(design.rails.find(({ node }) => node === id)!.voltage_v))
  return design.rails
    .map((rail) => `${volts(rail.voltage_v)} from ${name(rail.fed_by)}, ${rail.regulator ? `made by ${makerOf(rail)}` : 'without a regulator'}`)
    .join('; ')
}

export function SupplyTree({ design, source, needs, colorOf }: { design: Design; source: SourceForm; needs: NeedForm[]; colorOf: ColorOf }) {
  const frame = useRef<HTMLDivElement>(null)
  const [room, setRoom] = useState(900)
  useLayoutEffect(() => {
    const element = frame.current!
    const measure = () => setRoom(element.clientWidth)
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(element)
    return () => observer.disconnect()
  }, [])
  const { nodes, wires, width, height } = layoutDesign(design, fitCards(design, room))
  const voltageOf = (id: number | null) => (id === null ? null : design.rails.find(({ node }) => node === id)!.voltage_v)
  const SourceIcon = source.battery ? BatteryIcon : PlugIcon
  return (
    <div ref={frame} className="power-flow overflow-x-auto pb-1" role="group" aria-label={`Supply tree: ${describeDesign(design, source.name || 'the source')}`}>
      <div className="relative" style={{ width, height }}>
        <svg aria-hidden width={width} height={height} className="absolute inset-0">
          {wires.map(({ from, to, power_w, path }) => {
            const thickness = wireWidth(power_w, design.source_power_w)
            return (
              <g key={to} fill="none" stroke={colorOf(voltageOf(from))}>
                <path d={path} strokeWidth={thickness} strokeOpacity={0.35} />
                <path d={path} strokeWidth={Math.min(thickness, 3)} strokeLinecap="round" strokeDasharray="1 11" className="supply-current" />
                <title>{showPower(power_w)}</title>
              </g>
            )
          })}
        </svg>
        <ul>
          {nodes.map(({ rail, ...place }) => (
            <li key={rail?.node ?? 'source'} className="absolute" style={{ left: place.x, top: place.y, width: place.width, height: CARD.height }}>
              {rail ? (
                <RailCard rail={rail} uses={rail.need === null ? null : (needs[rail.need]?.uses ?? [])} color={colorOf(rail.voltage_v)} />
              ) : (
                <div
                  className="flex h-full flex-col justify-center gap-0.5 rounded-lg border border-l-4 bg-background p-3 text-sm"
                  style={{ borderLeftColor: colorOf(null) }}
                >
                  <span className="flex items-center gap-1.5 font-semibold tabular-nums">
                    <SourceIcon className="size-4 shrink-0" aria-hidden /> {source.voltage}
                  </span>
                  <span className="truncate text-xs text-muted-foreground" title={source.name}>
                    {source.name || 'Power source'}
                  </span>
                  <span className="text-xs tabular-nums">
                    {showCurrent(design.source_current_a)} · {showPower(design.source_power_w)}
                  </span>
                </div>
              )}
            </li>
          ))}
        </ul>
      </div>
    </div>
  )
}

function RailCard({ rail, uses, color }: { rail: DesignRail; uses: NeedForm['uses'] | null; color: string }) {
  const { regulator } = rail
  return (
    <div className="flex h-full flex-col justify-between rounded-lg border border-l-4 bg-background px-3 py-2 text-sm" style={{ borderLeftColor: color }}>
      <div className="flex items-baseline justify-between gap-2 tabular-nums">
        <span className="font-semibold">{volts(rail.voltage_v)}</span>
        <span className="text-xs">
          {showCurrent(rail.current_a)}
          {rail.limit_a !== null && <span className="text-muted-foreground"> of {showCurrent(rail.limit_a)}</span>}
        </span>
      </div>
      {regulator ? (
        <div className="min-w-0">
          <p className="flex items-center gap-1.5">
            <span className="truncate font-medium" title={regulator.part_number}>
              {regulator.component_id ? (
                <Link to={partUrl(regulator.component_id)} className="hover:underline">
                  {regulator.part_number}
                </Link>
              ) : regulator.module_id ? (
                <Link to={`/projects/${regulator.module_id}`} className="hover:underline">
                  {regulator.part_number}
                </Link>
              ) : (
                regulator.part_number
              )}
            </span>
            {!regulator.is_own && (
              <Badge variant="outline" className="ml-auto shrink-0 px-1.5">
                <ShoppingCartIcon aria-hidden /> Buy
              </Badge>
            )}
          </p>
          <p className="flex items-center justify-between gap-2 text-xs text-muted-foreground">
            <span className="truncate">{TOPOLOGIES[regulator.topology]}</span>
            <span className={cn('flex shrink-0 items-center gap-1 tabular-nums', rail.is_hot && 'font-medium text-warning')}>
              {rail.is_hot ? <TriangleAlertIcon className="size-3" aria-hidden /> : <FlameIcon className="size-3" aria-hidden />}
              <span className="sr-only">Heat</span> {showPower(rail.heat_w)}
            </span>
          </p>
        </div>
      ) : (
        <p className="text-xs text-muted-foreground">Straight from the source</p>
      )}
      <p className="truncate text-xs text-muted-foreground" title={uses?.map(({ name }) => name).join(', ')}>
        {uses === null ? 'Only feeds the next regulator' : uses.length ? `For ${joinNames(uses.map(({ name }) => name))}` : 'For what you add later'}
      </p>
    </div>
  )
}

const SMALL = { width: 46, height: 20, gap: 8, wire: 26, source: 34 }

/** The same tree without its details, to tell the designs apart at a glance. */
export function TinyTree({ design, colorOf }: { design: Design; colorOf: ColorOf }) {
  const { nodes, wires, width, height } = layoutDesign(design, SMALL)
  const voltageOf = (id: number | null) => (id === null ? null : design.rails.find(({ node }) => node === id)!.voltage_v)
  return (
    <svg aria-hidden viewBox={`-1 -1 ${width + 2} ${height + 2}`} className="power-flow h-auto max-h-24" style={{ width: Math.min(width + 2, 260) }}>
      {wires.map(({ from, to, power_w, path }) => (
        <path key={to} d={path} fill="none" stroke={colorOf(voltageOf(from))} strokeOpacity={0.7} strokeWidth={wireWidth(power_w, design.source_power_w, 5)} />
      ))}
      {nodes.map(({ rail, x, y, width: nodeWidth }) => (
        <g key={rail?.node ?? 'source'}>
          {/* A switching regulator has round ends, a linear one is a box. */}
          <rect
            x={x}
            y={y}
            width={nodeWidth}
            height={SMALL.height}
            rx={rail?.regulator && rail.regulator.topology !== 'linear' ? 10 : 3}
            fill="var(--card)"
            stroke={colorOf(rail?.voltage_v ?? null)}
            strokeWidth={1.5}
            strokeDasharray={rail?.regulator && !rail.regulator.is_own ? '3 2' : undefined}
          />
          <text
            x={x + nodeWidth / 2}
            y={y + SMALL.height / 2 + 0.5}
            textAnchor="middle"
            dominantBaseline="middle"
            className="fill-foreground text-[9px] font-medium"
          >
            {rail ? volts(rail.voltage_v) : 'IN'}
          </text>
        </g>
      ))}
    </svg>
  )
}
