/** The drawing of a block diagram: blocks that can be dragged, the lines between them, and parts dropped on them. */
import { cn } from 'cn'
import {
  AntennaIcon,
  BoxIcon,
  CableIcon,
  CheckIcon,
  CpuIcon,
  FanIcon,
  HardDriveIcon,
  MonitorIcon,
  PlugIcon,
  ThermometerIcon,
  ToggleLeftIcon,
  TriangleAlertIcon,
  ZapIcon,
  type LucideIcon,
} from 'lucide-react'
import { useRef, useState, type DragEvent, type KeyboardEvent, type PointerEvent, type RefObject } from 'react'

import {
  extent,
  GRID,
  HEADER,
  heightOf,
  levelOf,
  LINK_KINDS,
  MAX_PLACE,
  placeWires,
  ROW,
  SHOWN,
  snap,
  stateOf,
  WIDTH,
  type Block,
  type Box,
  type BlockKind,
  type LinkKind,
  type PlacedSupply,
  type Wire,
} from '@/lib/diagram'
import type { ProjectLine } from '@/lib/types'

export const BLOCK_KINDS: Record<BlockKind, { label: string; icon: LucideIcon; color: string }> = {
  power: { label: 'Power', icon: ZapIcon, color: 'var(--flow-4)' },
  controller: { label: 'Microcontroller', icon: CpuIcon, color: 'var(--flow-1)' },
  sensor: { label: 'Sensors', icon: ThermometerIcon, color: 'var(--flow-3)' },
  radio: { label: 'Radio', icon: AntennaIcon, color: 'var(--flow-7)' },
  display: { label: 'Display', icon: MonitorIcon, color: 'var(--flow-5)' },
  input: { label: 'Buttons and inputs', icon: ToggleLeftIcon, color: 'var(--flow-6)' },
  output: { label: 'Motors and outputs', icon: FanIcon, color: 'var(--flow-2)' },
  storage: { label: 'Memory', icon: HardDriveIcon, color: 'var(--flow-8)' },
  connector: { label: 'Connectors', icon: CableIcon, color: 'var(--flow-other)' },
  other: { label: 'Something else', icon: BoxIcon, color: 'var(--flow-other)' },
}

export const WIRE_COLORS: Record<LinkKind, string> = {
  power: 'var(--flow-4)',
  i2c: 'var(--flow-1)',
  spi: 'var(--flow-7)',
  uart: 'var(--flow-3)',
  other: 'var(--flow-other)',
}

/** What the connection check says about a bus. */
const LEVEL_COLORS: Record<string, string> = { problem: 'var(--destructive)', warning: 'var(--warning)' }

/** What is dragged onto a block: a part of the inventory, or a line of the project, out of another block or none. */
export type Dragged = { part: string } | { line: number; from?: number }

const TYPE = 'application/x-inventory-part'

export function startDrag(event: DragEvent, dragged: Dragged) {
  event.dataTransfer.setData(TYPE, JSON.stringify(dragged))
  event.dataTransfer.effectAllowed = 'copyMove'
}

const isPart = (event: DragEvent) => event.dataTransfer.types.includes(TYPE)

/** The ID of a block, or that of a supply without a part, which is below zero. */
export type Selection = { block: number } | { wire: string } | null

interface Props {
  scroller: RefObject<HTMLDivElement | null>
  blocks: Block[]
  supplies: PlacedSupply[]
  wires: Wire[]
  lines: Map<number, ProjectLine>
  scale: number
  selection: Selection
  onSelect: (selection: Selection) => void
  onMove: (box: Box, x: number, y: number) => void
  onLink: (from: number, to: number) => void
  onDrop: (block: Block, dragged: Dragged) => void
}

export function DiagramCanvas({ scroller, blocks, supplies, wires, lines, scale, selection, onSelect, onMove, onLink, onDrop }: Props) {
  const drawing = useRef<HTMLDivElement>(null)
  const [moving, setMoving] = useState<{ id: number; x: number; y: number } | null>(null)
  const [pulling, setPulling] = useState<{ from: number; x: number; y: number } | null>(null)
  const move = <Shown extends Box>(box: Shown) => (box.id === moving?.id ? { ...box, x: moving.x, y: moving.y } : box)
  const shown = blocks.map(move)
  const shownSupplies = supplies.map(move)
  const everything = [...shown, ...shownSupplies]
  const placed = placeWires(wires, everything)
  const { width, height } = extent(everything)
  const at = (event: PointerEvent) => {
    const box = drawing.current!.getBoundingClientRect()
    return { x: (event.clientX - box.left) / scale, y: (event.clientY - box.top) / scale }
  }
  const dragging = (box: Box) => ({
    place: at,
    onChoose: () => onSelect({ block: box.id }),
    onDrag: (x: number, y: number) => setMoving({ id: box.id, x, y }),
    onMove: (x: number, y: number) => {
      setMoving(null)
      if (x !== box.x || y !== box.y || moving) onMove(box, x, y)
    },
    onCancel: () => setMoving(null),
  })
  const isChosen = ({ id }: Box) => !!selection && 'block' in selection && selection.block === id
  const start = pulling && shown.find(({ id }) => id === pulling.from)
  return (
    <div
      ref={scroller}
      className="diagram power-flow relative h-[50svh] min-h-80 overflow-auto md:h-[62svh] rounded-xl border"
      onPointerDown={(event) => !(event.target as Element).closest('[data-block], [data-supply], button') && onSelect(null)}
    >
      <div style={{ width: width * scale, height: height * scale }} className="min-h-full min-w-full">
        <div ref={drawing} role="group" aria-label="Block diagram" className="absolute top-0 left-0 origin-top-left" style={{ width, height, transform: `scale(${scale})` }}>
          <svg width={width} height={height} className="pointer-events-none absolute inset-0 overflow-visible" aria-hidden>
            {placed.map((wire) => {
              const isChosen = !!selection && 'wire' in selection && selection.wire === wire.key
              return (
                <path
                  key={wire.key}
                  data-wire={wire.key}
                  d={wire.path}
                  fill="none"
                  stroke={LEVEL_COLORS[levelOf(wire) ?? ''] ?? WIRE_COLORS[wire.kind]}
                  strokeWidth={isChosen ? 5 : wire.kind === 'power' ? 3.5 : 2.5}
                  strokeLinecap="round"
                  // A line that is only planned is not solid.
                  strokeDasharray={wire.link ? '2 8' : undefined}
                />
              )
            })}
            {pulling && start && (
              <line x1={start.x + WIDTH} y1={start.y + heightOf(start) / 2} x2={pulling.x} y2={pulling.y} stroke="var(--primary)" strokeWidth={2.5} strokeDasharray="6 5" />
            )}
          </svg>
          {placed.map((wire) => {
            const level = levelOf(wire)
            const names = [wire.from, wire.to].map((id) => everything.find((box) => box.id === id)!.name)
            return (
              <button
                key={wire.key}
                type="button"
                aria-label={`${wire.label || LINK_KINDS[wire.kind]}, from ${names[0]} to ${names[1]}${level === 'problem' ? ', with problems' : level ? ', with warnings' : ''}`}
                aria-pressed={!!selection && 'wire' in selection && selection.wire === wire.key}
                className="absolute flex max-w-36 min-w-5 -translate-x-1/2 -translate-y-1/2 items-center gap-1.5 rounded-full border bg-card px-2 py-0.5 text-xs font-medium shadow-xs outline-none before:absolute before:-inset-2 focus-visible:ring-[3px] focus-visible:ring-ring/50 aria-pressed:border-primary"
                style={{ left: wire.x, top: wire.y }}
                onClick={() => onSelect({ wire: wire.key })}
              >
                {level ? (
                  <TriangleAlertIcon className="size-3.5 shrink-0" style={{ color: LEVEL_COLORS[level] }} aria-hidden />
                ) : (
                  <span className="size-2 shrink-0 rounded-full" style={{ background: WIRE_COLORS[wire.kind] }} aria-hidden />
                )}
                <span className="truncate">{wire.label || '…'}</span>
              </button>
            )
          })}
          {shown.map((block) => (
            <BlockCard
              key={block.id}
              block={block}
              lines={lines}
              isChosen={isChosen(block)}
              isTarget={pulling !== null && pulling.from !== block.id}
              {...dragging(block)}
              onPull={(x, y) => setPulling({ from: block.id, x, y })}
              onPulled={(target) => {
                setPulling(null)
                if (target !== null && target !== block.id) onLink(block.id, target)
              }}
              onDrop={(dragged) => onDrop(block, dragged)}
            />
          ))}
          {shownSupplies.map((supply) => (
            <SupplyCard key={supply.id} supply={supply} isChosen={isChosen(supply)} {...dragging(supply)} />
          ))}
        </div>
      </div>
    </div>
  )
}

interface DragProps {
  place: (event: PointerEvent) => { x: number; y: number }
  onChoose: () => void
  onDrag: (x: number, y: number) => void
  onMove: (x: number, y: number) => void
  onCancel: () => void
}

interface CardProps extends DragProps {
  block: Block
  lines: Map<number, ProjectLine>
  isChosen: boolean
  isTarget: boolean
  onPull: (x: number, y: number) => void
  /** With the block that the line ended on, if any. */
  onPulled: (target: number | null) => void
  onDrop: (dragged: Dragged) => void
}

const ARROWS: Record<string, [number, number]> = { ArrowLeft: [-GRID, 0], ArrowRight: [GRID, 0], ArrowUp: [0, -GRID], ArrowDown: [0, GRID] }
const inside = (value: number) => Math.min(MAX_PLACE, Math.max(0, value))

/** What makes a button the handle of a box: a click chooses it, and dragging or the arrow keys move it. */
function useHandle(box: Box, { place, onChoose, onDrag, onMove, onCancel }: DragProps) {
  // Where the pointer holds the box. It only moves after a few pixels, so that a click stays a click.
  const grip = useRef<{ x: number; y: number; startX: number; startY: number; hasMoved: boolean } | null>(null)
  return {
    title: 'Drag to move, or use the arrow keys',
    onClick: () => !grip.current?.hasMoved && onChoose(),
    onKeyDown: (event: KeyboardEvent) => {
      const step = ARROWS[event.key]
      if (!step) return
      event.preventDefault()
      const [x, y] = [snap(box.x + step[0]), snap(box.y + step[1])]
      if (x !== box.x || y !== box.y) onMove(x, y)
    },
    onPointerDown: (event: PointerEvent) => {
      if (event.button) return
      const { x, y } = place(event)
      grip.current = { x: x - box.x, y: y - box.y, startX: event.clientX, startY: event.clientY, hasMoved: false }
      event.currentTarget.setPointerCapture(event.pointerId)
    },
    onPointerMove: (event: PointerEvent) => {
      const held = grip.current
      if (!held || !event.currentTarget.hasPointerCapture(event.pointerId)) return
      if (!held.hasMoved && Math.hypot(event.clientX - held.startX, event.clientY - held.startY) < 5) return
      held.hasMoved = true
      const { x, y } = place(event)
      onDrag(inside(x - held.x), inside(y - held.y))
    },
    onPointerUp: () => grip.current?.hasMoved && onMove(snap(box.x), snap(box.y)),
    onPointerCancel: onCancel,
  }
}

const HANDLE =
  'flex w-full cursor-grab touch-none items-center gap-2.5 rounded-t-[0.6rem] px-2.5 text-left outline-none select-none focus-visible:ring-[3px] focus-visible:ring-ring/50 active:cursor-grabbing'

/** Stands for a supply that is no part of the project. Its dashed outline tells it from a block. */
function SupplyCard({ supply, isChosen, ...drag }: DragProps & { supply: PlacedSupply; isChosen: boolean }) {
  const handle = useHandle(supply, drag)
  const Icon = supply.kind === 'source' ? PlugIcon : ZapIcon
  return (
    <div
      data-supply={supply.rail_id}
      className={cn('absolute rounded-xl border-2 border-dashed bg-card text-card-foreground shadow-sm', isChosen && 'z-10 ring-[3px] ring-ring/60')}
      style={{ left: supply.x, top: supply.y, width: WIDTH, height: heightOf(supply), borderColor: WIRE_COLORS.power }}
    >
      <button type="button" aria-label={`${supply.name}, ${supplyKind(supply)}, not a part`} aria-pressed={isChosen} className={HANDLE} style={{ height: HEADER - 4 }} {...handle}>
        <span className="grid size-7 shrink-0 place-items-center rounded-md text-white" style={{ background: WIRE_COLORS.power }}>
          <Icon className="size-4" aria-hidden />
        </span>
        <span className="min-w-0 flex-1 truncate text-sm font-semibold">{supply.name}</span>
      </button>
      <p className="flex items-center px-2.5 text-xs text-muted-foreground" style={{ height: ROW }}>
        <span className="truncate">
          {supplyKind(supply)} · {supply.voltage_v} V
        </span>
      </p>
    </div>
  )
}

export const supplyKind = ({ kind }: Pick<PlacedSupply, 'kind'>) => (kind === 'source' ? 'Power source' : kind === 'passthrough' ? 'Passed on' : 'Regulator')

function BlockCard({ block, lines, isChosen, isTarget, onPull, onPulled, onDrop, ...drag }: CardProps) {
  const handle = useHandle(block, drag)
  const { place } = drag
  const [isOver, setIsOver] = useState(false)
  const { icon: Icon, color, label } = BLOCK_KINDS[block.kind]
  const state = stateOf(block, lines)
  const parts = block.parts.length > SHOWN ? block.parts.slice(0, SHOWN) : block.parts
  const status = state === 'ready' ? 'everything in stock' : state === 'short' ? 'parts are missing' : 'no parts yet'
  return (
    <div
      data-block={block.id}
      data-state={state}
      className={cn(
        'group/block absolute rounded-xl border-2 bg-card text-card-foreground shadow-sm transition-[border-color,box-shadow] duration-300',
        state === 'ready' && 'border-success',
        state === 'short' && 'border-warning',
        isChosen && 'z-10 ring-[3px] ring-ring/60',
        isTarget && 'ring-2 ring-primary/40',
        isOver && 'ring-4 ring-primary',
      )}
      style={{ left: block.x, top: block.y, width: WIDTH, height: heightOf(block) }}
      onDragOver={(event) => {
        if (!isPart(event)) return
        event.preventDefault()
        setIsOver(true)
      }}
      onDragLeave={(event) => !event.currentTarget.contains(event.relatedTarget as Node | null) && setIsOver(false)}
      onDrop={(event) => {
        setIsOver(false)
        if (!isPart(event)) return
        event.preventDefault()
        onDrop(JSON.parse(event.dataTransfer.getData(TYPE)) as Dragged)
      }}
    >
      <button
        type="button"
        aria-label={`${block.name}, ${label}: ${status}`}
        aria-pressed={isChosen}
        className={cn(
          HANDLE,
          state === 'ready' && 'bg-success/12',
          state === 'short' && 'bg-warning/10',
        )}
        style={{ height: HEADER - 4 }}
        {...handle}
      >
        <span className="grid size-7 shrink-0 place-items-center rounded-md text-white" style={{ background: color }}>
          <Icon className="size-4" aria-hidden />
        </span>
        <span className="min-w-0 flex-1 truncate text-sm font-semibold">{block.name}</span>
        {state === 'ready' && <CheckIcon className="size-4 shrink-0 text-success" aria-hidden />}
        {state === 'short' && <TriangleAlertIcon className="size-4 shrink-0 text-warning" aria-hidden />}
      </button>
      <ul aria-label={`Parts of ${block.name}`} className="px-2.5 text-xs">
        {!parts.length && (
          <li className="flex items-center text-muted-foreground" style={{ height: ROW }}>
            Drop parts here
          </li>
        )}
        {parts.map(({ line_id, quantity }) => {
          const line = lines.get(line_id)
          if (!line) return null
          return (
            <li
              key={line_id}
              draggable
              title={line.description || line.part_number}
              className="flex cursor-grab items-center gap-1.5"
              style={{ height: ROW }}
              onDragStart={(event) => startDrag(event, { line: line_id, from: block.id })}
            >
              <span className={cn('size-1.5 shrink-0 rounded-full', line.missing ? 'bg-warning' : 'bg-success')} aria-hidden />
              <span className="min-w-0 flex-1 truncate">{line.part_number}</span>
              {line.missing > 0 && <span className="sr-only">missing</span>}
              <span className="text-muted-foreground tabular-nums">{quantity.toLocaleString('en-US')} ×</span>
            </li>
          )
        })}
        {block.parts.length > SHOWN && (
          <li className="flex items-center text-muted-foreground" style={{ height: ROW }}>
            and {block.parts.length - SHOWN} more
          </li>
        )}
      </ul>
      {/* Pulls a line to another block. The panel can do the same without dragging. */}
      <span
        aria-hidden
        title="Drag to another block to link them"
        className="absolute top-1/2 -right-2.5 size-4.5 -translate-y-1/2 cursor-crosshair touch-none rounded-full border-2 border-card bg-primary opacity-60 transition-opacity group-hover/block:opacity-100 pointer-coarse:-right-3.5 pointer-coarse:size-6"
        onPointerDown={(event) => {
          event.stopPropagation()
          event.currentTarget.setPointerCapture(event.pointerId)
          const { x, y } = place(event)
          onPull(x, y)
        }}
        onPointerMove={(event) => {
          if (!event.currentTarget.hasPointerCapture(event.pointerId)) return
          const { x, y } = place(event)
          onPull(x, y)
        }}
        onPointerUp={(event) => {
          const target = document.elementFromPoint(event.clientX, event.clientY)?.closest('[data-block]')
          onPulled(target ? Number(target.getAttribute('data-block')) : null)
        }}
        onPointerCancel={() => onPulled(null)}
      />
    </div>
  )
}
