/** Beside the block diagram: what is chosen in it, and the parts that can go in its blocks. */
import { cn } from 'cn'
import { ExternalLinkIcon, GripVerticalIcon, LinkIcon, PlusIcon, SearchIcon, Trash2Icon, TriangleAlertIcon, XIcon } from 'lucide-react'
import { useEffect, useState, type ReactNode } from 'react'
import { Link } from 'react-router'

import { Problem, Spinner, StockNumber } from '@/components/common'
import { BLOCK_KINDS, startDrag, supplyKind, type Dragged } from '@/components/diagram-canvas'
import { LabeledField } from '@/components/part-fields'
import { ValueAndSpecs } from '@/components/part-marks'
import { useRemoveLine } from '@/components/project-parts'
import { QuantityInput } from '@/components/quantity-input'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select'
import { leftOver, LINK_KINDS, problemsOf, type Block, type BlockKind, type LinkKind, type Supply, type Wire } from '@/lib/diagram'
import { useDebounced } from '@/lib/hooks'
import { currentInput, partId, powerUrl, railId } from '@/lib/power'
import { MAX_PER_UNIT } from '@/lib/projects'
import { usePartList } from '@/lib/queries'
import { count, partUrl } from '@/lib/text'
import type { ProjectLine } from '@/lib/types'

const SHOWN = 40

function Section({ title, action, children }: { title: string; action?: ReactNode; children: ReactNode }) {
  return (
    <section aria-label={title} className="space-y-3 rounded-xl border bg-card p-4">
      <div className="flex items-center justify-between gap-2">
        <h2 className="min-w-0 truncate font-semibold">{title}</h2>
        {action}
      </div>
      {children}
    </section>
  )
}

/** Saves its text when it is left. */
function NameInput({ id, value, isRequired, onSave }: { id: string; value: string; isRequired?: boolean; onSave: (value: string) => void }) {
  const [text, setText] = useState(value)
  useEffect(() => setText(value), [value])
  const save = () => {
    const next = text.trim()
    if (!next && isRequired) setText(value)
    else if (next !== value) onSave(next)
  }
  return (
    <Input
      id={id}
      maxLength={60}
      autoComplete="off"
      className="pointer-coarse:h-11"
      value={text}
      onChange={(event) => setText(event.target.value)}
      onBlur={save}
      onKeyDown={(event) => event.key === 'Enter' && event.currentTarget.blur()}
    />
  )
}

interface BlockProps {
  project: string
  block: Block
  others: Block[]
  lines: Map<number, ProjectLine>
  onChange: (changes: { name?: string; kind?: BlockKind }) => void
  onQuantity: (line: number, quantity: number) => void
  onTakeOut: (line: number) => void
  onLink: (to: number) => void
  onDelete: () => void
  onClose: () => void
}

export function BlockPanel({ project, block, others, lines, onChange, onQuantity, onTakeOut, onLink, onDelete, onClose }: BlockProps) {
  return (
    <Section
      title={block.name}
      action={
        <Button variant="ghost" size="icon-sm" className="pointer-coarse:size-10" aria-label="Close the block" onClick={onClose}>
          <XIcon />
        </Button>
      }
    >
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-1">
        <LabeledField label="Name">{(id) => <NameInput id={id} value={block.name} isRequired onSave={(name) => onChange({ name })} />}</LabeledField>
        <LabeledField label="What it is">
          {(id) => (
            <NativeSelect id={id} className="pointer-coarse:h-11" value={block.kind} onChange={(event) => onChange({ kind: event.target.value as BlockKind })}>
              {Object.entries(BLOCK_KINDS).map(([kind, { label }]) => (
                <NativeSelectOption key={kind} value={kind}>
                  {label}
                </NativeSelectOption>
              ))}
            </NativeSelect>
          )}
        </LabeledField>
      </div>
      {block.parts.length > 0 ? (
        <ul aria-label="Parts in the block" className="divide-y rounded-lg border">
          {block.parts.map(({ line_id, quantity }) => {
            const line = lines.get(line_id)
            if (!line) return null
            const { component, module, part_number, missing } = line
            return (
              <li key={line_id} className="flex items-center gap-2 py-2 pr-1 pl-3 text-sm">
                <span className="min-w-0 flex-1">
                  {component || module ? (
                    <Link to={component ? partUrl(component.id) : `/projects/${module!.id}`} className="block truncate underline-offset-4 hover:underline">
                      {part_number}
                    </Link>
                  ) : (
                    <span className="block truncate">{part_number}</span>
                  )}
                  <span className={missing ? 'block text-xs text-warning' : 'block text-xs text-success'}>
                    {module && missing ? `${count(missing, 'part')} short` : missing ? `${missing.toLocaleString('en-US')} missing` : 'Enough in stock'}
                  </span>
                  <Link
                    to={powerUrl(project, partId(line_id))}
                    aria-label={`Power settings of ${part_number}`}
                    className="text-xs text-muted-foreground underline underline-offset-4 hover:text-foreground pointer-coarse:py-1.5"
                  >
                    Power settings
                  </Link>
                </span>
                <QuantityInput
                  className="h-8 w-16 px-2 pointer-coarse:h-10"
                  aria-label={`Quantity of ${part_number} in ${block.name}`}
                  value={quantity}
                  max={MAX_PER_UNIT}
                  onSave={(next) => onQuantity(line_id, next)}
                />
                <Button
                  variant="ghost"
                  size="icon-sm"
                  className="pointer-coarse:size-10"
                  aria-label={`Take ${part_number} out of ${block.name}`}
                  title="Take it out of the block. It stays in the project"
                  onClick={() => onTakeOut(line_id)}
                >
                  <XIcon />
                </Button>
              </li>
            )
          })}
        </ul>
      ) : (
        <p className="text-sm text-muted-foreground">No parts yet. Drag some onto the block, or press the plus of a part below.</p>
      )}
      <div className="flex flex-wrap items-center gap-2">
        {others.length > 0 && (
          <div className="min-w-36 flex-1">
            <NativeSelect aria-label={`Link ${block.name} to`} className="pointer-coarse:h-11" value="" onChange={(event) => onLink(Number(event.target.value))}>
              <NativeSelectOption value="">Link to…</NativeSelectOption>
              {others.map(({ id, name }) => (
                <NativeSelectOption key={id} value={id}>
                  {name}
                </NativeSelectOption>
              ))}
            </NativeSelect>
          </div>
        )}
        <Button variant="outline" className="pointer-coarse:h-11" onClick={onDelete}>
          <Trash2Icon /> Delete block
        </Button>
      </div>
    </Section>
  )
}

/** What a supply without a part is. Everything about it is changed on the power page. */
export function SupplyPanel({ project, supply, onClose }: { project: string; supply: Supply; onClose: () => void }) {
  const { name, voltage_v, max_current_a, battery_mah } = supply
  const figures = [`${voltage_v} V`, max_current_a && `at most ${currentInput(max_current_a)}`, battery_mah && `${Number(battery_mah).toLocaleString('en-US')} mAh`]
  return (
    <Section
      title={name}
      action={
        <Button variant="ghost" size="icon-sm" className="pointer-coarse:size-10" aria-label="Close the supply" onClick={onClose}>
          <XIcon />
        </Button>
      }
    >
      <p className="text-sm">
        {supplyKind(supply)}: {figures.filter(Boolean).join(', ')}
      </p>
      <p className="text-sm text-muted-foreground">
        It stands for a supply that is no part of the project. Once a part makes this rail, the block of that part takes its place.
      </p>
      <PageLink to={powerUrl(project, railId(supply.rail_id))}>Change it under Power</PageLink>
    </Section>
  )
}

interface WireProps {
  project: string
  wire: Wire
  names: [string, string]
  onChange: (changes: { kind?: LinkKind; label?: string }) => void
  /** Choose the chips that a planned line joins. */
  onChips: () => void
  onDelete: () => void
  onClose: () => void
}

export function WirePanel({ project, wire, names, onChange, onChips, onDelete, onClose }: WireProps) {
  const { link, rail, bus } = wire
  return (
    <Section
      title={`${names[0]} – ${names[1]}`}
      action={
        <Button variant="ghost" size="icon-sm" className="pointer-coarse:size-10" aria-label="Close the line" onClick={onClose}>
          <XIcon />
        </Button>
      }
    >
      {rail && (
        <>
          <p className="text-sm">
            {names[0]} supplies {names[1]} with {rail.name}.
          </p>
          <PageLink to={powerUrl(project, railId(rail.rail_id))}>Change it under Power</PageLink>
        </>
      )}
      {bus && (
        <>
          <p className="text-sm">
            {bus.name || LINK_KINDS[bus.kind]} joins these chips:
          </p>
          <ul className="list-disc space-y-0.5 pl-5 text-sm">
            {bus.parts.map(({ line_id, piece, part_number }) => (
              <li key={`${line_id} ${piece}`} className="wrap-anywhere">
                {part_number}
                {piece > 1 && ` (${piece})`}
              </li>
            ))}
          </ul>
          {problemsOf(wire).map(({ level, text }) => (
            <p key={text} className={cn('flex items-start gap-2 text-sm', level === 'problem' ? 'text-destructive' : 'text-warning')}>
              <TriangleAlertIcon className="mt-0.5 size-4 shrink-0" aria-hidden /> <span className="min-w-0 wrap-anywhere">{text}</span>
            </p>
          ))}
          <PageLink to={`/projects/${project}/connections`}>Change and check it under Connections</PageLink>
        </>
      )}
      {link && (
        <>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-1">
            <LabeledField label="Kind">
              {(id) => (
                <NativeSelect id={id} className="pointer-coarse:h-11" value={link.kind} onChange={(event) => onChange({ kind: event.target.value as LinkKind })}>
                  {Object.entries(LINK_KINDS).map(([kind, label]) => (
                    <NativeSelectOption key={kind} value={kind}>
                      {label}
                    </NativeSelectOption>
                  ))}
                </NativeSelect>
              )}
            </LabeledField>
            <LabeledField label="Name" optional>
              {(id) => <NameInput id={id} value={link.label} onSave={(label) => onChange({ label })} />}
            </LabeledField>
          </div>
          <div className="flex flex-wrap gap-2">
            {link.kind !== 'power' && (
              <Button className="pointer-coarse:h-11" onClick={onChips}>
                <LinkIcon /> Choose the chips
              </Button>
            )}
            <Button variant="outline" className="pointer-coarse:h-11" onClick={onDelete}>
              <Trash2Icon /> Delete line
            </Button>
          </div>
          <p className="text-xs text-muted-foreground">
            {link.kind === 'power' ? 'Once the parts are on a rail under Power, that is drawn instead.' : 'This line is a plan. Once you choose its chips, the app can check the connection.'}
          </p>
        </>
      )}
    </Section>
  )
}

function PageLink({ to, children }: { to: string; children: ReactNode }) {
  return (
    <Link to={to} className="inline-flex items-center gap-1.5 text-sm font-medium underline underline-offset-4">
      <ExternalLinkIcon className="size-3.5" aria-hidden /> {children}
    </Link>
  )
}

interface PartsProps {
  project: number
  lines: ProjectLine[]
  blocks: Block[]
  /** The chosen block, which the plus of a part fills. */
  block?: Block
  onPut: (dragged: Dragged) => void
  /** A part that is not in the inventory. */
  onBuy: (part: string) => void
}

export function PartSource({ project, lines, blocks, block, onPut, onBuy }: PartsProps) {
  const [text, setText] = useState('')
  const wanted = text.trim()
  const asked = useDebounced(wanted)
  const { data, error, isFetching } = usePartList(asked ? { q: asked } : {})
  const remove = useRemoveLine(project)
  const left = leftOver(lines, blocks)
  const parts = data?.parts ?? []
  const isKnown = parts.some(({ id }) => id.toLowerCase() === wanted.toLowerCase())
  const where = block ? `in ${block.name}` : 'in the chosen block'
  return (
    <>
      {left.length > 0 && (
        <Section title="In the project, but in no block">
          <ul className="relative max-h-64 divide-y overflow-y-auto rounded-lg border">
            {left.map(({ line, quantity }) => (
              <Row key={line.id} dragged={{ line: line.id }} name={line.part_number} where={where} canPut={!!block} onPut={onPut}>
                <span className="min-w-0 flex-1">
                  <span className="block truncate">{line.component ? <ValueAndSpecs part={line.component} /> : line.description || line.part_number}</span>
                  <span className="block truncate text-xs text-muted-foreground">
                    {quantity.toLocaleString('en-US')} × {line.part_number}
                  </span>
                </span>
                <Button
                  variant="ghost"
                  size="icon-sm"
                  className="pointer-coarse:size-10"
                  aria-label={`Remove ${line.part_number} from the project`}
                  title="Remove it from the project"
                  // In a block too, removing the line would take it out there as well.
                  disabled={quantity !== line.quantity}
                  onClick={() => remove(line)}
                >
                  <Trash2Icon />
                </Button>
              </Row>
            ))}
          </ul>
        </Section>
      )}
      <Section title="Your inventory">
        <div className="relative">
          <SearchIcon className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
          <Input
            type="search"
            aria-label="Find a part for the diagram"
            placeholder="10k 0603, STM32, a location…"
            autoComplete="off"
            className="pl-9 pointer-coarse:h-11"
            value={text}
            onChange={(event) => setText(event.target.value)}
          />
        </div>
        <p className="text-xs text-muted-foreground">{block ? `The plus puts a part in ${block.name}. You can also drag it.` : 'Drag a part onto a block. Or choose a block first, then press the plus of a part.'}</p>
        <Problem error={error} />
        <ul aria-label="Parts of the inventory" aria-busy={isFetching} className="relative max-h-96 divide-y overflow-y-auto rounded-lg border">
          {parts.slice(0, SHOWN).map((part) => (
            <Row key={part.id} dragged={{ part: part.id }} name={part.id} where={where} canPut={!!block} onPut={onPut}>
              <span className="min-w-0 flex-1">
                <span className="block truncate">
                  <ValueAndSpecs part={part} />
                </span>
                <span className="block truncate text-xs text-muted-foreground">{part.id}</span>
              </span>
              <StockNumber quantity={part.quantity} isLow={part.is_low} minimum={null} />
            </Row>
          ))}
          {parts.length > SHOWN && <li className="px-3 py-2 text-xs text-muted-foreground">And {count(parts.length - SHOWN, 'more part', 'more parts')}. Type more to narrow it down.</li>}
          {!parts.length && !wanted && <li className="grid place-items-center px-3 py-6 text-sm text-muted-foreground">{isFetching ? <Spinner /> : 'No parts yet.'}</li>}
          {wanted && asked === wanted && !isFetching && !isKnown && (
            <li className="flex items-center gap-2 py-2 pr-1.5 pl-3 text-sm">
              <span className="min-w-0 flex-1">
                <span className="block truncate font-medium">{wanted}</span>
                <span className="block text-xs text-muted-foreground">As a part you do not own yet</span>
              </span>
              <PutButton label={`Put ${wanted} ${where}, as a part you do not own`} disabled={!block} onClick={() => onBuy(wanted)} />
            </li>
          )}
        </ul>
      </Section>
    </>
  )
}

function Row({ dragged, name, where, canPut, onPut, children }: { dragged: Dragged; name: string; where: string; canPut: boolean; onPut: (dragged: Dragged) => void; children: ReactNode }) {
  return (
    <li draggable className="flex cursor-grab items-center gap-2 py-1.5 pr-1.5 pl-1.5 text-sm hover:bg-muted/50" onDragStart={(event) => startDrag(event, dragged)}>
      <GripVerticalIcon className="size-4 shrink-0 text-muted-foreground/60 pointer-coarse:hidden" aria-hidden />
      {children}
      <PutButton label={`Put ${name} ${where}`} disabled={!canPut} onClick={() => onPut(dragged)} />
    </li>
  )
}

function PutButton({ label, disabled, onClick }: { label: string; disabled: boolean; onClick: () => void }) {
  return (
    <Button variant="outline" size="icon-sm" className="pointer-coarse:size-10" aria-label={label} title={disabled ? 'Choose a block first' : label} disabled={disabled} onClick={onClick}>
      <PlusIcon />
    </Button>
  )
}
