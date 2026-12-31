/** Which chips of a project talk to each other: each bus as a drawing, what is wrong with it, and what puts it right. */
import { cn } from 'cn'
import { ArrowLeftIcon, CableIcon, CheckIcon, CircleHelpIcon, PencilIcon, PlusIcon, Trash2Icon, TriangleAlertIcon, XIcon } from 'lucide-react'
import { useState } from 'react'
import { Link, useParams } from 'react-router'
import { toast } from 'sonner'

import { BusyButton, ConfirmDialog, Empty, LoadingRows, Page, PageHeader, Problem } from '@/components/common'
import { ChipForm, ConnectionForm } from '@/components/connection-forms'
import { HelpButton, MissingNotice } from '@/components/feature-guide'
import { ProjectNav } from '@/components/project-nav'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select'
import { request } from '@/lib/api'
import {
  chipKey,
  countTroubles,
  freeChips,
  showOhm,
  troubles,
  useConnections,
  voltageColor,
  WIRES,
  type ConnectedChip,
  type Connection,
  type ConnectionCheck,
  type Connections,
  type PartFix,
  type Segment,
} from '@/lib/connections'
import { useChange } from '@/lib/queries'
import { joinNames } from '@/lib/text'

type Reply = { message: string }

export function ConnectionsPage() {
  const { id = '' } = useParams()
  const { data, error } = useConnections(id)
  return (
    <Page>
      <Link to={`/projects/${id}`} className="-mb-3 inline-flex w-fit items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
        <ArrowLeftIcon className="size-4" aria-hidden /> {data?.name ?? 'The project'}
      </Link>
      {data ? <Overview project={id} data={data} /> : error ? <Problem error={error} /> : <LoadingRows label="Checking the connections" />}
    </Page>
  )
}

function Overview({ project, data }: { project: string; data: Connections }) {
  const [isAdding, setIsAdding] = useState(false)
  const speakers = data.parts.filter(({ speaks_i2c, is_shifter }) => speaks_i2c && !is_shifter)
  return (
    <>
      <PageHeader
        title={`Connections of ${data.name}`}
        text="Say which chips talk to each other. The app checks their addresses and voltages, and suggests what helps from your stock."
      >
        <HelpButton feature="connections" project={project} />
        {data.connections.length > 0 && (
          <Button className="pointer-coarse:h-11" onClick={() => setIsAdding(true)}>
            <PlusIcon /> Add a connection
          </Button>
        )}
      </PageHeader>
      <ProjectNav project={project} counts={{ Connections: countTroubles(data.connections) }} />
      {data.connections.length > 0 && <MissingNotice feature="connections" project={project} />}
      {data.connections.map((connection) => (
        <ConnectionCard key={connection.id} project={project} data={data} connection={connection} />
      ))}
      {!data.connections.length && (
        <Empty icon={CableIcon} title="Which chips talk to each other?">
          <p className="mb-4">
            {speakers.length > 0
              ? `${joinNames(speakers.map(({ part_number }) => part_number))} ${speakers.length === 1 ? 'speaks' : 'speak'} I²C. Put them on a bus to check their addresses, voltages and pull-up resistors.`
              : 'Add an I²C or SPI bus, a UART or other signals, and choose the chips on it.'}
          </p>
          <Button className="pointer-coarse:h-11" onClick={() => setIsAdding(true)}>
            <PlusIcon /> {speakers.length > 0 ? 'Set up the I²C bus' : 'Add a connection'}
          </Button>
        </Empty>
      )}
      {isAdding && <ConnectionForm project={project} data={data} onClose={() => setIsAdding(false)} />}
    </>
  )
}

function ConnectionCard({ project, data, connection }: { project: string; data: Connections; connection: Connection }) {
  const { id, name, kind, parts, segments, checks, speed_khz } = connection
  const path = `projects/${project}/connections/${id}`
  const [isEditing, setIsEditing] = useState(false)
  const [isDeleting, setIsDeleting] = useState(false)
  const [open, setOpen] = useState<string | null>(null)
  const chip = parts.find((part) => chipKey(part) === open)
  const say = { onSuccess: ({ message }: Reply) => void toast.success(message) }
  const change = useChange((body: Record<string, unknown>) => request<Reply>(path, { method: 'PATCH', body }))
  const remove = useChange(() => request<Reply>(path, { method: 'DELETE' }), say)
  const add = useChange((key: string) => request<Reply>(`${path}/parts/${key.replace(' ', '/')}`, { method: 'PUT', body: {} }))
  const unpull = useChange((resistors: number) => request<Reply>(`${path}/pull-ups/${resistors}`, { method: 'DELETE' }), say)
  const free = freeChips(data.parts, parts).sort((one, other) => Number(one.part.is_passive) - Number(other.part.is_passive))
  const marks = troubles(checks)
  const kindLabel = data.kinds.find(({ value }) => value === kind)?.label ?? kind
  return (
    <section aria-label={name} className="space-y-4 rounded-xl border bg-card p-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="flex min-w-0 flex-wrap items-center gap-2 font-semibold wrap-anywhere">
          {name} {name !== kindLabel && <Badge variant="secondary">{kindLabel}</Badge>}
        </h2>
        <div className="flex flex-wrap items-center gap-1.5">
          {speed_khz !== null && (
            <span className="w-fit">
              <NativeSelect
                size="sm"
                aria-label={`Speed of ${name}`}
                value={speed_khz}
                disabled={change.isPending}
                onChange={(event) => change.mutate({ speed_khz: event.target.value })}
              >
                {data.speeds.map((speed) => (
                  <NativeSelectOption key={speed} value={speed}>
                    {speed < 1000 ? `${speed} kHz` : `${speed / 1000} MHz`}
                  </NativeSelectOption>
                ))}
              </NativeSelect>
            </span>
          )}
          <span className="w-40">
            <NativeSelect size="sm" aria-label={`Add a chip to ${name}`} value="" disabled={!free.length || add.isPending} onChange={(event) => add.mutate(event.target.value)}>
              <NativeSelectOption value="">Add a chip…</NativeSelectOption>
              {free.map(({ part, piece }) => (
                <NativeSelectOption key={part.line_id} value={`${part.line_id} ${piece}`}>
                  {part.part_number}
                  {part.pieces > 1 && ` #${piece}`}
                </NativeSelectOption>
              ))}
            </NativeSelect>
          </span>
          <Button variant="ghost" size="icon" className="pointer-coarse:size-11" aria-label={`Change ${name}`} onClick={() => setIsEditing(true)}>
            <PencilIcon />
          </Button>
          <Button variant="ghost" size="icon" className="pointer-coarse:size-11" aria-label={`Delete ${name}`} onClick={() => setIsDeleting(true)}>
            <Trash2Icon />
          </Button>
        </div>
      </div>
      <div className="space-y-5">
        {segments
          .filter((segment) => segment.parts.length > 0 || segment.through_id !== null)
          .map((segment) => (
            <Wires
              key={`${segment.through_id} ${segment.channel}`}
              connection={connection}
              segment={segment}
              marks={marks}
              onOpen={(part) => setOpen(chipKey(part))}
              onUnpull={(resistors) => unpull.mutate(resistors)}
            />
          ))}
      </div>
      {checks.length ? (
        <ul aria-label={`Checks of ${name}`} className="space-y-2 text-sm">
          {checks.map((check) => (
            <CheckRow key={check.text} project={project} path={path} check={check} />
          ))}
        </ul>
      ) : (
        <p className="flex items-center gap-1.5 text-sm text-success">
          <CheckIcon className="size-4 shrink-0" aria-hidden /> No problems found.
        </p>
      )}
      {isEditing && <ConnectionForm project={project} data={data} connection={connection} onClose={() => setIsEditing(false)} />}
      {chip && <ChipForm key={open} project={project} data={data} connection={connection} chip={chip} onClose={() => setOpen(null)} />}
      <ConfirmDialog
        open={isDeleting}
        title={`Delete ${name}?`}
        text="Its chips and resistors stay in the parts of the project."
        action="Delete connection"
        busy={remove.isPending}
        onConfirm={() => remove.mutate()}
        onClose={() => setIsDeleting(false)}
      />
    </section>
  )
}

interface WiresProps {
  connection: Connection
  segment: Segment
  marks: ReturnType<typeof troubles>
  onOpen: (chip: ConnectedChip) => void
  onUnpull: (resistors: number) => void
}

/** The wires of a segment in the color of its voltage, with its chips hanging from them. */
function Wires({ connection, segment, marks, onOpen, onUnpull }: WiresProps) {
  const { kind, parts } = connection
  const wires = WIRES[kind]
  const color = voltageColor(segment.signal_v)
  const chips = segment.parts.map((key) => parts.find((part) => chipKey(part) === chipKey(key))!)
  const label = segment.through_id === null ? '' : segment.channels ? `Channel ${segment.channel} of ${segment.name}` : `Behind the level shifter ${segment.name}`
  return (
    <div role="group" aria-label={label || `On ${connection.name}`} className={cn(label && 'ml-3 border-l-2 border-dashed pl-3 sm:ml-6 sm:pl-5')}>
      <p className="mb-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
        {label && <span className="font-medium text-foreground wrap-anywhere">{label}</span>}
        <span className="flex items-center gap-1.5 font-medium" style={{ color }}>
          <span aria-hidden className="size-2 rounded-full" style={{ background: color }} />
          {segment.signal_v === null ? 'Voltage not known yet' : `${Number(segment.signal_v.toFixed(3))} V`}
        </span>
        <span>{wires.join(' · ')}</span>
        {segment.resistors.map(({ id, part_number, ohm }) => (
          <span key={id} className="flex items-center gap-1 rounded-md bg-muted px-1.5 py-0.5">
            Pull-ups: 2 × {part_number}
            {ohm !== null && ` (${showOhm(ohm)})`}
            <button
              type="button"
              aria-label={`Take the pull-ups ${part_number} off`}
              className="rounded outline-none hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50 pointer-coarse:p-2"
              onClick={() => onUnpull(id)}
            >
              <XIcon className="size-3.5" aria-hidden />
            </button>
          </span>
        ))}
        {!segment.resistors.length && !!segment.pullup_ohm && <span>Pull-ups built in: {showOhm(segment.pullup_ohm)}</span>}
      </p>
      <ul className="flex flex-wrap gap-y-3">
        {chips.map((chip) => {
          const level = marks.get(chipKey(chip))
          return (
            <li key={chipKey(chip)} className="flex max-w-72 min-w-0 flex-1 basis-40 flex-col">
              <div aria-hidden className="space-y-1">
                {wires.map((wire) => (
                  <div key={wire} className="h-0.5" style={{ background: color }} />
                ))}
              </div>
              <div aria-hidden className="mx-auto h-3 w-0.5" style={{ background: voltageColor(chip.signal_v) }} />
              <button
                type="button"
                aria-label={`Change ${chip.label} on ${connection.name}`}
                onClick={() => onOpen(chip)}
                className={cn(
                  'mx-1.5 flex-1 rounded-lg border-2 bg-background p-2.5 text-left text-sm outline-none hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50',
                  level === 'problem' && 'border-destructive',
                  level === 'warning' && 'border-warning',
                  level === 'unknown' && 'border-dashed',
                )}
              >
                <span className="flex items-start justify-between gap-2">
                  <span className="font-medium wrap-anywhere">{chip.label}</span>
                  {level && level !== 'unknown' && (
                    <TriangleAlertIcon role="img" aria-label={level === 'problem' ? 'Has a problem' : 'Has a warning'} className={cn('mt-0.5 size-4 shrink-0', level === 'problem' ? 'text-destructive' : 'text-warning')} />
                  )}
                </span>
                <span className="mt-1 flex flex-wrap gap-x-2 text-xs text-muted-foreground">
                  {chip.role === 'controller' && <span>Controller</span>}
                  {chip.role === 'sends' && <span>Only sends</span>}
                  {chip.role === 'listens' && <span>Only listens</span>}
                  {kind === 'i2c' && chip.role === 'device' && <span className="font-mono">{chip.uses_address || 'No address'}</span>}
                  <span className="tabular-nums">{chip.signal_v === null ? 'No voltage' : `${Number(chip.signal_v.toFixed(3))} V`}</span>
                </span>
              </button>
            </li>
          )
        })}
      </ul>
    </div>
  )
}

const LEVELS = {
  problem: { icon: TriangleAlertIcon, box: 'border-destructive/40 bg-destructive/6', text: 'text-destructive' },
  warning: { icon: TriangleAlertIcon, box: 'border-warning/40 bg-warning/8', text: 'text-warning' },
  unknown: { icon: CircleHelpIcon, box: '', text: 'text-muted-foreground' },
}

function CheckRow({ project, path, check }: { project: string; path: string; check: ConnectionCheck }) {
  const { icon: Icon, box, text } = LEVELS[check.level]
  const fix = useChange((body: Record<string, unknown>) => request<Reply>(`${path}/fix`, { method: 'POST', body }), {
    onSuccess: ({ message }) => void toast.success(message),
  })
  return (
    <li className={cn('space-y-2 rounded-lg border p-3', box)}>
      <p className="flex items-start gap-2 wrap-anywhere">
        <Icon className={cn('mt-0.5 size-4 shrink-0', text)} aria-hidden />
        <span>
          {check.text}{' '}
          {check.needs === 'voltage' && (
            <Link to={`/projects/${project}/power`} className="font-medium underline underline-offset-4">
              Open the power page
            </Link>
          )}
        </span>
      </p>
      {check.fix?.kind === 'addresses' && (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2 pl-6">
          <span className="min-w-0 flex-1 basis-60 text-muted-foreground wrap-anywhere">{check.fix.text}.</span>
          <BusyButton variant="outline" size="sm" className="pointer-coarse:h-10" busy={fix.isPending} onClick={() => fix.mutate({ kind: 'addresses' })}>
            Use {check.fix.text.includes(', with their') ? 'these addresses' : 'this address'}
          </BusyButton>
        </div>
      )}
      {check.fix && check.fix.kind !== 'addresses' && <PartFixRow fix={check.fix} busy={fix.isPending} onUse={(body) => fix.mutate(body)} />}
    </li>
  )
}

/** Chooses the part that puts something right, first one that the project or the stock has. */
function PartFixRow({ fix, busy, onUse }: { fix: PartFix; busy: boolean; onUse: (body: Record<string, unknown>) => void }) {
  const options = [
    ...fix.listed.map(({ line_id, part_number }) => ({ value: `line ${line_id}`, label: `${part_number}, in the project already`, body: { line_id }, note: '' })),
    ...fix.choices.map(({ component_id, stock, location, quantity, note }) => ({
      value: `part ${component_id}`,
      label: `${quantity} × ${component_id}, ${stock.toLocaleString('en-US')} in stock${location ? `, ${location}` : ''}`,
      body: { component_id },
      note: note + (quantity > stock ? `${note && '. '}Not enough in stock` : ''),
    })),
    { value: 'buy', label: `${fix.to_buy.part_number}, to buy`, body: {}, note: fix.choices.length ? '' : 'Nothing in your stock suits' },
  ]
  const [picked, setPicked] = useState('')
  const choice = options.find(({ value }) => value === picked) ?? options[0]
  return (
    <div className="space-y-2 pl-6">
      <p className="text-muted-foreground wrap-anywhere">{fix.text}.</p>
      <div className="flex flex-wrap items-center gap-2">
        <NativeSelect size="sm" className="max-w-full min-w-0" aria-label={`Part to use: ${fix.text}`} value={choice.value} onChange={(event) => setPicked(event.target.value)}>
          {options.map(({ value, label }) => (
            <NativeSelectOption key={value} value={value}>
              {label}
            </NativeSelectOption>
          ))}
        </NativeSelect>
        <BusyButton
          variant="outline"
          size="sm"
          className="pointer-coarse:h-10"
          busy={busy}
          onClick={() => onUse({ kind: fix.kind, through_id: fix.through_id, channel: fix.channel, ...choice.body })}
        >
          <PlusIcon /> {'line_id' in choice.body ? 'Use it here' : 'Add to the project'}
        </BusyButton>
      </div>
      {choice.note && <p className="text-xs text-muted-foreground">{choice.note}.</p>}
    </div>
  )
}
