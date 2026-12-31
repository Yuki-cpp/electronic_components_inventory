/** A flow diagram of where the power of a project goes: from its sources through its rails to its parts and to heat. */
import { TableIcon, WorkflowIcon } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'

import { Problem, Segmented, Spinner } from '@/components/common'
import { Button } from '@/components/ui/button'
import { showCurrent, showPower } from '@/lib/power'
import { bandPath, fitText, labelRoom, layoutFlow, NODE_WIDTH, usePowerFlow, type FlowMode, type PlacedLink, type PlacedNode, type PowerFlow } from '@/lib/power-flow'

const COLORS = 8
const color = (index: number | null) => (index === null ? 'var(--flow-other)' : index < COLORS ? `var(--flow-${index + 1})` : 'var(--flow-other)')

/** Says where a node is on the page, so that a click on it can go there. */
export interface FlowTargets {
  rail: (id: number) => string
  part: (line: number) => string
}

export function PowerFlowSection({ project, targets }: { project: string; targets: FlowTargets }) {
  const [mode, setMode] = useState<FlowMode>('active')
  const [asTable, setAsTable] = useState(false)
  const { data, error, isFetching } = usePowerFlow(project, mode)
  return (
    <section aria-labelledby="power-flow" className="space-y-3 rounded-xl border bg-card p-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id="power-flow" className="flex items-center gap-2 font-semibold">
          <WorkflowIcon className="size-4 shrink-0 text-muted-foreground" aria-hidden /> Where the power goes
          {isFetching && <Spinner label="Updating the flow" />}
        </h2>
        <div className="flex flex-wrap items-center gap-2">
          <Segmented
            label="Which currents"
            value={mode}
            onChange={setMode}
            options={[
              { value: 'active', label: 'Everything active' },
              { value: 'average', label: 'On average' },
            ]}
          />
          <Button variant="outline" size="sm" className="pointer-coarse:h-9" aria-pressed={asTable} onClick={() => setAsTable(!asTable)}>
            <TableIcon /> {asTable ? 'Show the diagram' : 'Show as a table'}
          </Button>
        </div>
      </div>
      {error ? (
        <Problem error={error} />
      ) : !data ? (
        <div className="h-40 animate-pulse rounded-lg bg-muted/40" aria-hidden />
      ) : (
        <>
          <Summary flow={data} />
          <Problem error={data.problem} />
          {!data.links.length ? (
            <p className="text-sm text-muted-foreground">
              Nothing draws power yet. Enter what the parts draw, or put them on a rail, and the flow shows here.
            </p>
          ) : asTable ? (
            <FlowTable flow={data} />
          ) : (
            <Diagram flow={data} targets={targets} />
          )}
        </>
      )}
    </section>
  )
}

function Summary({ flow }: { flow: PowerFlow }) {
  if (!flow.total_w) return null
  const sources = flow.nodes.filter(({ id, kind }) => kind === 'source' && flow.links.some(({ source }) => source === id))
  const share = flow.efficiency_percent === null ? '' : ` (${Math.round(flow.efficiency_percent)} %)`
  return (
    <p className="text-sm">
      Of {showPower(flow.total_w)} from the {sources.length > 1 ? 'sources' : 'source'}, {showPower(flow.delivered_w)} reach the parts{share}
      {flow.heat_w > 0 ? <>, and {showPower(flow.heat_w)} turn into heat in the regulators.</> : '.'}
      <span className="block text-muted-foreground">
        {flow.mode === 'active'
          ? 'As if every part were active at once, which is what the rails must be able to give.'
          : 'On average, with the time the parts sleep, which is what drains a battery.'}
      </span>
    </p>
  )
}

function describeNode(node: PlacedNode) {
  if (node.kind === 'heat') return `${node.label}: ${showPower(node.power_w)}`
  const figures = [showPower(node.power_w), node.current_a !== null ? showCurrent(node.current_a) : '', node.voltage_v !== null ? `${node.voltage_v} V` : '']
  return `${node.label}${node.detail ? ` (${node.detail})` : ''}: ${figures.filter(Boolean).join(', ')}`
}

function Diagram({ flow, targets }: { flow: PowerFlow; targets: FlowTargets }) {
  const box = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(900)
  const [hovered, setHovered] = useState<{ text: string; x: number; y: number; id: string } | null>(null)
  useEffect(() => {
    const element = box.current
    if (!element) return
    const observer = new ResizeObserver(([entry]) => setWidth(Math.max(entry.contentRect.width, 640)))
    observer.observe(element)
    return () => observer.disconnect()
  }, [])
  const layout = layoutFlow(flow, width)
  const names = new Map(layout.nodes.map((node) => [node.id, node.label]))
  const point = (event: React.PointerEvent, text: string, id: string) => {
    const bounds = box.current!.getBoundingClientRect()
    setHovered({ text, id, x: event.clientX - bounds.left + box.current!.scrollLeft, y: event.clientY - bounds.top })
  }
  const go = (node: PlacedNode) => {
    const id = node.rail_id !== undefined ? targets.rail(node.rail_id) : node.line_id !== undefined ? targets.part(node.line_id) : null
    const target = id ? document.getElementById(id) : null
    target?.scrollIntoView({ block: 'center' })
    target?.focus({ preventScroll: true })
  }
  const describeLink = (link: PlacedLink) =>
    `${names.get(link.source)} to ${names.get(link.target)}: ${showPower(link.power_w)}${link.current_a !== null ? `, ${showCurrent(link.current_a)}` : ''}`
  return (
    <div ref={box} className="power-flow relative overflow-x-auto" onPointerLeave={() => setHovered(null)}>
      <svg
        role="group"
        aria-label={`Power flow: ${layout.nodes.map(describeNode).join('; ')}`}
        width={layout.width}
        height={layout.height + 4}
        viewBox={`0 -2 ${layout.width} ${layout.height + 4}`}
        className="block"
      >
        <defs>
          <pattern id="flow-heat" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <rect width="6" height="6" fill="var(--flow-heat)" />
            <line x1="0" y1="0" x2="0" y2="6" stroke="var(--background)" strokeWidth="2" strokeOpacity="0.5" />
          </pattern>
        </defs>
        <g>
          {layout.links.map((link) => {
            const id = `${link.source}>${link.target}`
            const isDim = hovered !== null && hovered.id !== id && hovered.id !== link.source && hovered.id !== link.target
            return (
              <path
                key={id}
                data-flow={id}
                d={bandPath(link)}
                fill={link.target === 'heat' ? 'url(#flow-heat)' : color(link.colorIndex)}
                fillOpacity={isDim ? 0.15 : hovered?.id === id ? 0.75 : 0.45}
                stroke="var(--card)"
                strokeWidth={link.width > 4 ? 1 : 0}
                className="transition-[fill-opacity] duration-150"
                onPointerMove={(event) => point(event, describeLink(link), id)}
              />
            )
          })}
        </g>
        <g>
          {layout.nodes.map((node) => {
            const isClickable = node.rail_id !== undefined || node.line_id !== undefined
            const fill = node.kind === 'heat' ? 'url(#flow-heat)' : node.kind === 'part' ? 'var(--muted-foreground)' : color(node.colorIndex)
            const power = showPower(node.power_w)
            const room = labelRoom(layout, node)
            // Above a node, the name and its figures share one line: the part that makes the rail goes first when it is short.
            const rest = node.isLast ? '' : node.detail && (node.label.length + power.length + node.detail.length + 4) * 6.6 <= room ? ` ${power} · ${node.detail}` : ` ${power}`
            const label = fitText(node.label, room - rest.length * 6.6)
            return (
              <g
                key={node.id}
                data-node={node.id}
                className={isClickable ? 'cursor-pointer outline-none focus-visible:[&>.flow-bar]:stroke-ring focus-visible:[&>.flow-bar]:stroke-2' : undefined}
                onPointerMove={(event) => point(event, describeNode(node), node.id)}
                onClick={() => go(node)}
                {...(isClickable && {
                  role: 'button',
                  tabIndex: 0,
                  'aria-label': `${describeNode(node)}. Go to it below`,
                  onKeyDown: (event: React.KeyboardEvent) => {
                    if (event.key !== 'Enter' && event.key !== ' ') return
                    event.preventDefault()
                    go(node)
                  },
                })}
              >
                {label !== node.label && <title>{node.label}</title>}
                {/* A wider target than the bar, so that thin ones can be pointed at. */}
                <rect x={node.x - 4} y={node.y} width={NODE_WIDTH + 8} height={Math.max(node.height, 12)} fill="transparent" />
                <rect x={node.x} y={node.y} width={NODE_WIDTH} height={node.height} rx={3} fill={fill} className="flow-bar" />
                {node.isLast ? (
                  <text x={node.x + NODE_WIDTH + 6} y={node.y + node.height / 2} className="flow-label" dominantBaseline="middle">
                    <tspan x={node.x + NODE_WIDTH + 6} dy="-0.55em" className="fill-foreground text-xs font-medium">
                      {label}
                    </tspan>
                    <tspan x={node.x + NODE_WIDTH + 6} dy="1.25em" className="fill-muted-foreground text-[11px]">
                      {showPower(node.power_w)}
                      {node.kind !== 'heat' && node.current_a !== null ? ` · ${showCurrent(node.current_a)}` : ''}
                    </tspan>
                  </text>
                ) : (
                  <text x={node.x} y={node.y - 5} className="flow-label">
                    <tspan className="fill-foreground text-xs font-medium">{label}</tspan>
                    <tspan className="fill-muted-foreground text-[11px]">{rest}</tspan>
                  </text>
                )}
              </g>
            )
          })}
        </g>
      </svg>
      {hovered && (
        <div
          role="tooltip"
          className="pointer-events-none absolute z-10 max-w-72 rounded-md border bg-popover px-2.5 py-1.5 text-xs text-popover-foreground shadow-md"
          style={{ left: hovered.x + 12, top: hovered.y + 12 }}
        >
          {hovered.text}
        </div>
      )}
    </div>
  )
}

function FlowTable({ flow }: { flow: PowerFlow }) {
  const names = new Map(flow.nodes.map((node) => [node.id, node.label]))
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <caption className="sr-only">Where the power goes</caption>
        <thead className="text-left text-muted-foreground">
          <tr>
            <th className="py-1.5 pr-4 font-medium">From</th>
            <th className="py-1.5 pr-4 font-medium">To</th>
            <th className="py-1.5 pr-4 text-right font-medium">Power</th>
            <th className="py-1.5 text-right font-medium">Current</th>
          </tr>
        </thead>
        <tbody>
          {flow.links.map((link) => (
            <tr key={`${link.source}>${link.target}`} className="border-t">
              <td className="py-1.5 pr-4 wrap-anywhere">{names.get(link.source)}</td>
              <td className="py-1.5 pr-4 wrap-anywhere">{names.get(link.target)}</td>
              <td className="py-1.5 pr-4 text-right tabular-nums">{showPower(link.power_w)}</td>
              <td className="py-1.5 text-right tabular-nums">{link.current_a === null ? '' : showCurrent(link.current_a)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
