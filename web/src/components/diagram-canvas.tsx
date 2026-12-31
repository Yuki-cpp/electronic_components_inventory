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
  type BlockKind,
  type LinkKind,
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

export type Selection = { block: number } | { wire: string } | null

interface Props {
  scroller: RefObject<HTMLDivElement | null>
  blocks: Block[]
  wires: Wire[]
  lines: Map<number, ProjectLine>
  scale: number
  selection: Selection
  onSelect: (selection: Selection) => void
  onMove: (block: Block, x: number, y: number) => void
  onLink: (from: number, to: number) => void
  onDrop: (block: Block, dragged: Dragged) => void
}

export function DiagramCanvas({ scroller, blocks, wires, lines, scale, selection, onSelect, onMove, onLink, onDrop }: Props) {
  const drawing = useRef<HTMLDivElement>(null)
  const [moving, setMoving] = useState<{ id: number; x: number; y: number } | null>(null)
  const [pulling, setPulling] = useState<{ from: number; x: number; y: number } | null>(null)
  const shown = blocks.map((block) => (block.id === moving?.id ? { ...block, x: moving.x, y: moving.y } : block))
  const placed = placeWires(wires, shown)
  const { width, height } = extent(shown)
  const at = (event: PointerEvent) => {
    const box = drawing.current!.getBoundingClientRect()
    return { x: (event.clientX - box.left) / scale, y: (event.clientY - box.top) / scale }
  }
  const start = pulling && shown.find(({ id }) => id === pulling.from)
  return (
    <div
      ref={scroller}
      className="diagram power-flow relative h-[50svh] min-h-80 overflow-auto md:h-[62svh] rounded-xl border"
      onPointerDown={(event) => !(event.target as Element).closest('[data-block], button') && onSelect(null)}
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
            const names = [wire.from, wire.to].map((id) => blocks.find((block) => block.id === id)!.name)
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
              isChosen={!!selection && 'block' in selection && selection.block === block.id}
              isTarget={pulling !== null && pulling.from !== block.id}
              place={at}
              onChoose={() => onSelect({ block: block.id })}
              onDrag={(x, y) => setMoving({ id: block.id, x, y })}
              onMove={(x, y) => {
                setMoving(null)
                if (x !== block.x || y !== block.y || moving) onMove(block, x, y)
              }}
              onCancel={() => setMoving(null)}
              onPull={(x, y) => setPulling({ from: block.id, x, y })}
              onPulled={(target) => {
                setPulling(null)
                if (target !== null && target !== block.id) onLink(block.id, target)
              }}
              onDrop={(dragged) => onDrop(block, dragged)}
            />
          ))}
        </div>
      </div>
    </div>
  )
}

interface CardProps {
  block: Block
  lines: Map<number, ProjectLine>
  isChosen: boolean
  isTarget: boolean
  place: (event: PointerEvent) => { x: number; y: number }
  onChoose: () => void
  onDrag: (x: number, y: number) => void
  onMove: (x: number, y: number) => void
  onCancel: () => void
  onPull: (x: number, y: number) => void
  /** With the block that the line ended on, if any. */
  onPulled: (target: number | null) => void
  onDrop: (dragged: Dragged) => void
}

const ARROWS: Record<string, [number, number]> = { ArrowLeft: [-GRID, 0], ArrowRight: [GRID, 0], ArrowUp: [0, -GRID], ArrowDown: [0, GRID] }
const inside = (value: number) => Math.min(MAX_PLACE, Math.max(0, value))

function BlockCard({ block, lines, isChosen, isTarget, place, onChoose, onDrag, onMove, onCancel, onPull, onPulled, onDrop }: CardProps) {
  // Where the pointer holds the block. It only moves after a few pixels, so that a click stays a click.
  const grip = useRef<{ x: number; y: number; startX: number; startY: number; hasMoved: boolean } | null>(null)
  const [isOver, setIsOver] = useState(false)
  const { icon: Icon, color, label } = BLOCK_KINDS[block.kind]
  const state = stateOf(block, lines)
  const parts = block.parts.length > SHOWN ? block.parts.slice(0, SHOWN) : block.parts
  const status = state === 'ready' ? 'everything in stock' : state === 'short' ? 'parts are missing' : 'no parts yet'
  const move = (event: KeyboardEvent) => {
    const step = ARROWS[event.key]
    if (!step) return
    event.preventDefault()
    const [x, y] = [snap(block.x + step[0]), snap(block.y + step[1])]
    if (x !== block.x || y !== block.y) onMove(x, y)
  }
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
        title="Drag to move, or use the arrow keys"
        className={cn(
          'flex w-full cursor-grab touch-none items-center gap-2.5 rounded-t-[0.6rem] px-2.5 text-left outline-none select-none focus-visible:ring-[3px] focus-visible:ring-ring/50 active:cursor-grabbing',
          state === 'ready' && 'bg-success/12',
          state === 'short' && 'bg-warning/10',
        )}
        style={{ height: HEADER - 4 }}
        onClick={() => !grip.current?.hasMoved && onChoose()}
        onKeyDown={move}
        onPointerDown={(event) => {
          if (event.button) return
          const { x, y } = place(event)
          grip.current = { x: x - block.x, y: y - block.y, startX: event.clientX, startY: event.clientY, hasMoved: false }
          event.currentTarget.setPointerCapture(event.pointerId)
        }}
        onPointerMove={(event) => {
          const held = grip.current
          if (!held || !event.currentTarget.hasPointerCapture(event.pointerId)) return
          if (!held.hasMoved && Math.hypot(event.clientX - held.startX, event.clientY - held.startY) < 5) return
          held.hasMoved = true
          const { x, y } = place(event)
          onDrag(inside(x - held.x), inside(y - held.y))
        }}
        onPointerUp={() => grip.current?.hasMoved && onMove(snap(block.x), snap(block.y))}
        onPointerCancel={onCancel}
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
