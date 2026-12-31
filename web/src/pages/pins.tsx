/** The pin planner of a project: what each pin of a chip does, chosen on the drawing of its symbol. */
import { useQuery } from '@tanstack/react-query'
import { cn } from 'cn'
import { ArrowLeftIcon, CpuIcon, InfoIcon, PlusIcon, TriangleAlertIcon, XIcon } from 'lucide-react'
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type RefObject } from 'react'
import { Link, useParams, useSearchParams } from 'react-router'

import { Empty, LoadingRows, Page, PageHeader, Problem } from '@/components/common'
import { HelpButton, MissingNotice } from '@/components/feature-guide'
import Drawing from '@/components/previews/drawing'
import { ProjectNav } from '@/components/project-nav'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select'
import { request } from '@/lib/api'
import {
  findPins, LABEL_GAP, pinArea, pinFrame, pinsToCheck, pinTitle, pitchOf, shortLabel, textBox, textsOf, withRoom, type Chip, type ChipPins, type Pin, type PinCheck, type PinPlace, type Side,
} from '@/lib/pins'
import { useChange } from '@/lib/queries'
import { count, partUrl } from '@/lib/text'

const MAX_FUNCTION = 60

export default function PinsPage() {
  const { id = '' } = useParams()
  const [search, setSearch] = useSearchParams()
  const { data, error } = useQuery({
    queryKey: ['project', id, 'pins'],
    queryFn: () => request<{ name: string; chips: Chip[] }>(`projects/${encodeURIComponent(id)}/pins`),
  })
  const chips = data?.chips ?? []
  const chip = chips.find(({ line_id }) => String(line_id) === search.get('chip')) ?? chips[0]
  const piece = Math.min(Math.max(Number(search.get('piece')) || 1, 1), chip?.pieces ?? 1)
  const name = data?.name ?? 'the project'
  return (
    <Page wide className="max-w-screen-2xl">
      <Link to={`/projects/${id}`} className="-mb-3 inline-flex w-fit items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
        <ArrowLeftIcon className="size-4" aria-hidden /> {data?.name ?? 'The project'}
      </Link>
      <PageHeader
        title={`Pins of ${name}`}
        text="Click a pin of a chip and say what it does. A pin that is used twice is marked, before you find out on the board."
      >
        <HelpButton feature="pins" project={id} />
      </PageHeader>
      <ProjectNav project={id} counts={{ Pins: chips.reduce((sum, { warnings }) => sum + warnings, 0) }} />
      <Problem error={error} />
      {!data && !error && <LoadingRows label="Loading the chips" />}
      {chips.length > 0 && <MissingNotice feature="pins" project={id} />}
      {data && !chips.length && (
        <Empty icon={CpuIcon} title="No chips to plan yet">
          Add a microcontroller or another chip of your inventory to the <Link to={`/projects/${id}`} className="font-medium text-foreground underline underline-offset-4">parts of the project</Link>. Its pins come from its KiCad symbol.
        </Empty>
      )}
      {chip && (
        <>
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-sm">
            <label className="flex min-w-0 items-center gap-2">
              Chip
              <NativeSelect aria-label="Chip" value={chip.line_id} onChange={(event) => setSearch({ chip: event.target.value }, { replace: true })}>
                {chips.map((one) => (
                  <NativeSelectOption key={one.line_id} value={one.line_id}>
                    {one.part_number}
                    {one.note && ` · ${one.note}`}
                    {one.pins ? '' : ' (no symbol)'}
                  </NativeSelectOption>
                ))}
              </NativeSelect>
            </label>
            {chip.pieces > 1 && (
              <label className="flex items-center gap-2">
                Piece
                <Input
                  type="number"
                  min={1}
                  max={chip.pieces}
                  className="h-9 w-20"
                  value={piece}
                  onChange={(event) => setSearch({ chip: String(chip.line_id), piece: event.target.value }, { replace: true })}
                />
                <span className="text-muted-foreground">of {chip.pieces.toLocaleString('en-US')}, each with a plan of its own</span>
              </label>
            )}
            <Link to={partUrl(chip.part_number)} className="text-muted-foreground underline-offset-4 hover:underline">
              {chip.description || 'Show the part'}
            </Link>
          </div>
          <Planner key={`${chip.line_id} ${piece}`} project={id} chip={chip} piece={piece} />
        </>
      )}
    </Page>
  )
}

function Planner({ project, chip, piece }: { project: string; chip: Chip; piece: number }) {
  const path = `projects/${encodeURIComponent(project)}/pins/${chip.line_id}`
  const { data, error } = useQuery({
    queryKey: ['project', project, 'pins', chip.line_id, piece],
    queryFn: () => request<ChipPins>(path, { query: { piece } }),
  })
  const [selected, setSelected] = useState('')
  const [unit, setUnit] = useState(0)
  const change = useChange((pins: { pin: string; functions: string[] }[]) => request<ChipPins>(path, { method: 'PUT', body: { piece, pins } }), {
    queue: `pins ${chip.line_id}`,
  })
  if (error) return <Problem error={error} />
  if (!data) return <LoadingRows label="Loading the pins" />
  if (!data.pins.length) {
    return (
      <Empty icon={CpuIcon} title={`${chip.part_number} has no pins to show`}>
        {data.problem || 'It has no KiCad symbol yet.'} Fetch or add one under{' '}
        <Link to={partUrl(chip.part_number)} className="font-medium text-foreground underline underline-offset-4">
          the part&rsquo;s KiCad files
        </Link>
        , and its pins show up here.
      </Empty>
    )
  }
  const pin = data.pins.find(({ number }) => number === selected)
  const select = (number: string) => {
    setSelected(number)
    const places = data.pins.find((one) => one.number === number)?.places ?? []
    if (places.length && !places.some(({ view }) => view === unit)) setUnit(places[0].view)
  }
  return (
    <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_22rem]">
      <section aria-label="Symbol" className="min-w-0 space-y-2">
        {data.views.length > 1 && (
          <NativeSelect aria-label="Unit of the symbol" value={unit} onChange={(event) => setUnit(Number(event.target.value))}>
            {data.views.map(({ name }, index) => (
              <NativeSelectOption key={index} value={index}>
                {name}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        )}
        {data.views.length > 0 ? (
          <div className="h-[60dvh] overflow-hidden rounded-xl border bg-card lg:h-[calc(100dvh-19rem)] lg:min-h-96">
            <SymbolWithPins key={unit} data={data} unit={unit} selected={selected} onSelect={select} />
          </div>
        ) : (
          <Problem error={[data.problem || 'This part has no symbol any more, so only its plan is shown.']} />
        )}
      </section>
      <div className="flex min-w-0 flex-col gap-4">
        {pin ? (
          <PinEditor
            key={pin.number}
            pin={pin}
            pins={data.pins}
            checks={data.checks.filter(({ pins }) => pins.includes(pin.number))}
            isBusy={change.isPending}
            onChange={(functions) => change.mutate([{ pin: pin.number, functions }])}
            onSelect={select}
          />
        ) : (
          <p className="rounded-xl border border-dashed p-4 text-sm text-muted-foreground">Choose a pin on the symbol or in the list to say what it does.</p>
        )}
        <Checks checks={data.checks} onSelect={select} />
        <PinList data={data} selected={selected} onSelect={select} />
      </div>
    </div>
  )
}

interface SymbolProps {
  data: ChipPins
  unit: number
  selected: string
  onSelect: (pin: string) => void
}

interface TextLengths {
  /** In the order of the texts of the symbol. */
  symbol: number[]
  labels: Record<string, number>
}

/** How long the texts of the drawing came out. That depends on the font, so only the browser knows it. */
function useTextLengths(marks: RefObject<SVGGElement | null>) {
  const [lengths, setLengths] = useState<TextLengths>({ symbol: [], labels: {} })
  const measure = useCallback(() => {
    const svg = marks.current?.ownerSVGElement
    if (!svg) return
    const lengthOf = (text: SVGTextElement) => Math.round(text.getComputedTextLength() * 100) / 100
    const next: TextLengths = {
      symbol: [...svg.querySelectorAll<SVGTextElement>(':scope > text')].map(lengthOf),
      labels: Object.fromEntries([...svg.querySelectorAll<SVGTextElement>('[data-label]')].map((text) => [text.dataset.label!, lengthOf(text)])),
    }
    setLengths((old) => (JSON.stringify(old) === JSON.stringify(next) ? old : next))
  }, [marks])
  // Every change of the plan can change a label. Nothing happens if all lengths are the same.
  useLayoutEffect(measure)
  useEffect(() => {
    // The font can arrive after the drawing, and another look has another font.
    void document.fonts.ready.then(measure)
    document.fonts.addEventListener('loadingdone', measure)
    return () => document.fonts.removeEventListener('loadingdone', measure)
  }, [measure])
  return lengths
}

function SymbolWithPins({ data, unit, selected, onSelect }: SymbolProps) {
  const places = data.pins.flatMap((pin) => pin.places.filter((place) => place.view === unit))
  const pitch = pitchOf(places)
  const sides = [...new Set(places.map(({ side }) => side))].sort().join(' ')
  // It stays the same while only the plan changes, so that the symbol is not drawn again.
  const view = useMemo(() => withRoom(data.views[unit], new Set(sides.split(' ') as Side[])), [data.views, unit, sides])
  const toCheck = pinsToCheck(data.checks)
  const marks = useRef<SVGGElement>(null)
  const lengths = useTextLengths(marks)
  const shapeOf = (pin: Pin, place: PinPlace, key: string) => {
    const labelSize = Math.min(1.6, pitch * 0.75)
    const boxes = textsOf(place, view.texts).map((at) => textBox(view.texts[at], lengths.symbol[at] ?? 0))
    const label = pin.functions.length ? (lengths.labels[key] ?? 0) : 0
    return { boxes, labelSize, frame: pinFrame(place, boxes, label, labelSize, pitch) }
  }
  const chosen = data.pins.find(({ number }) => number === selected)
  return (
    <Drawing
      view={view}
      kind="symbol"
      label={`Symbol of ${data.part_number}. Its pins are in the list beside it.`}
      isLarge
      behindTexts={
        chosen && (
          <g className={cn('plan-pin', toCheck.has(chosen.number) && 'has-warning')}>
            {chosen.places
              .filter((place) => place.view === unit)
              .map((place, index) => (
                <rect key={index} className="plan-chosen" rx={0.4} {...shapeOf(chosen, place, `${chosen.number} ${index}`).frame} />
              ))}
          </g>
        )
      }
      onTap={(target) => {
        const number = target.closest('[data-pin]')?.getAttribute('data-pin')
        if (number) onSelect(number)
      }}
    >
      <g ref={marks}>
      {data.pins.flatMap((pin) =>
        pin.places
          .filter((place) => place.view === unit)
          .map((place, index) => {
            const { tip, side } = place
            const isSide = side === 'left' || side === 'right'
            const hasWarning = toCheck.has(pin.number)
            const gap = side === 'left' || side === 'bottom' ? -LABEL_GAP : LABEL_GAP
            const key = `${pin.number} ${index}`
            const { boxes, frame, labelSize } = shapeOf(pin, place, key)
            return (
              <g key={key} data-pin={pin.number} className={cn('plan-pin', pin.number === selected && 'is-selected', hasWarning && 'has-warning')}>
                <title>{pin.functions.length ? `${pinTitle(pin)}: ${pin.functions.join(', ')}` : pinTitle(pin)}</title>
                <rect className="plan-area" {...pinArea(place, pitch, boxes)} />
                <rect className="plan-frame" rx={0.4} {...frame} />
                {pin.functions.length > 0 && (
                  <>
                    <circle className="plan-dot" cx={tip[0]} cy={tip[1]} r={0.45} />
                    <text
                      className="plan-label"
                      data-label={key}
                      transform={`translate(${tip[0]} ${tip[1]}) rotate(${isSide ? 0 : -90})`}
                      x={gap}
                      y={0.45}
                      fontSize={labelSize}
                      textAnchor={gap < 0 ? 'end' : 'start'}
                    >
                      {shortLabel(pin.functions)}
                    </text>
                  </>
                )}
              </g>
            )
          }),
      )}
      </g>
    </Drawing>
  )
}

interface EditorProps {
  pin: Pin
  pins: Pin[]
  checks: PinCheck[]
  isBusy: boolean
  onChange: (functions: string[]) => void
  onSelect: (pin: string) => void
}

function PinEditor({ pin, pins, checks, isBusy, onChange, onSelect }: EditorProps) {
  const [text, setText] = useState('')
  const has = (one: Pin, wanted: string) => one.functions.some((used) => used.toLowerCase() === wanted.toLowerCase())
  const add = (wanted: string) => {
    const clean = wanted.trim()
    if (clean && !has(pin, clean)) onChange([...pin.functions, clean])
    setText('')
  }
  return (
    <section aria-label={pinTitle(pin)} className="space-y-3 rounded-xl border bg-card p-4">
      <div>
        <h2 className="font-semibold wrap-anywhere">{pin.name || `Pin ${pin.number}`}</h2>
        <p className="text-xs text-muted-foreground">
          Pin {pin.number}
          {pin.type && ` · ${pin.type.replaceAll('_', ' ')}`}
        </p>
      </div>
      {pin.functions.length > 0 && (
        <ul aria-label="What it does" className="flex flex-wrap gap-1.5">
          {pin.functions.map((used) => (
            <li key={used} className={cn('inline-flex max-w-full items-center gap-1 rounded-full py-0.5 pr-1 pl-2.5 text-sm font-medium', pin.functions.length > 1 ? 'bg-warning/16 text-warning' : 'bg-primary/10')}>
              <span className="wrap-anywhere">{used}</span>
              <button
                type="button"
                aria-label={`Remove ${used}`}
                disabled={isBusy}
                onClick={() => onChange(pin.functions.filter((other) => other !== used))}
                className="rounded-full p-1 outline-none hover:bg-foreground/10 focus-visible:ring-[3px] focus-visible:ring-ring/50 pointer-coarse:p-2"
              >
                <XIcon className="size-3.5" aria-hidden />
              </button>
            </li>
          ))}
        </ul>
      )}
      <Notes checks={checks} />
      <form
        className="flex gap-2"
        onSubmit={(event) => {
          event.preventDefault()
          if (!isBusy) add(text)
        }}
      >
        <Input
          aria-label="Function of the pin"
          placeholder={pin.functions.length ? 'Another function' : 'e.g. I2C SCL or Red LED'}
          maxLength={MAX_FUNCTION}
          value={text}
          onChange={(event) => setText(event.target.value)}
        />
        <Button type="submit" variant="outline" size="icon" aria-label="Add the function" disabled={isBusy || !text.trim()}>
          <PlusIcon />
        </Button>
      </form>
      {pin.can_be.length > 0 && (
        <div className="space-y-1.5">
          <p className="text-xs text-muted-foreground">The symbol says it can be:</p>
          <ul className="flex max-h-40 flex-wrap gap-1.5 overflow-y-auto p-0.5">
            {pin.can_be.map((option) => {
              const other = pins.find((one) => one !== pin && has(one, option))
              return (
                <li key={option}>
                  <Button
                    variant="outline"
                    size="sm"
                    className={cn('h-7 px-2 text-xs pointer-coarse:h-10', other && 'text-muted-foreground line-through')}
                    title={other && `Already on ${pinTitle(other)}`}
                    disabled={isBusy || has(pin, option)}
                    onClick={() => add(option)}
                  >
                    {option}
                    {other && <span className="sr-only"> (already on {pinTitle(other)})</span>}
                  </Button>
                </li>
              )
            })}
          </ul>
        </div>
      )}
      <Button variant="ghost" size="sm" className="-ml-2 pointer-coarse:h-10" onClick={() => onSelect('')}>
        Done
      </Button>
    </section>
  )
}

const Notes = ({ checks }: { checks: PinCheck[] }) =>
  checks.map(({ text, is_warning }) => {
    const Icon = is_warning ? TriangleAlertIcon : InfoIcon
    return (
      <p key={text} className={cn('flex items-start gap-1.5 text-xs wrap-anywhere', is_warning ? 'text-warning' : 'text-muted-foreground')}>
        <Icon className="mt-0.5 size-3.5 shrink-0" aria-hidden /> {text}
      </p>
    )
  })

function Checks({ checks, onSelect }: { checks: PinCheck[]; onSelect: (pin: string) => void }) {
  if (!checks.length) return null
  const warnings = checks.filter(({ is_warning }) => is_warning).length
  return (
    <section aria-label="To check" className="space-y-1 rounded-xl border bg-card p-4">
      <h2 className="font-semibold">{warnings ? `${count(warnings, 'thing')} to check` : 'Good to know'}</h2>
      <ul>
        {checks.map((check) => (
          <li key={check.text}>
            <button type="button" onClick={() => onSelect(check.pins[0])} className="-mx-1.5 w-full rounded-md px-1.5 py-1 text-left outline-none hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50 pointer-coarse:py-2.5">
              <Notes checks={[check]} />
            </button>
          </li>
        ))}
      </ul>
    </section>
  )
}

function PinList({ data, selected, onSelect }: { data: ChipPins; selected: string; onSelect: (pin: string) => void }) {
  const [search, setSearch] = useState('')
  const toCheck = pinsToCheck(data.checks)
  const found = findPins(data.pins, search)
  const planned = data.pins.filter(({ functions }) => functions.length).length
  return (
    <section aria-label="All pins" className="space-y-2 rounded-xl border bg-card p-4">
      <div className="flex items-baseline justify-between gap-2">
        <h2 className="font-semibold">Pins</h2>
        <p className="text-xs text-muted-foreground tabular-nums">
          {planned} of {data.pins.length} planned
        </p>
      </div>
      <Input type="search" aria-label="Find a pin" placeholder="Number, name or function" value={search} onChange={(event) => setSearch(event.target.value)} />
      <ul className="max-h-80 overflow-y-auto p-0.5">
        {found.map((pin) => (
          <li key={pin.number}>
            <button
              type="button"
              aria-pressed={pin.number === selected}
              onClick={() => onSelect(pin.number)}
              className="grid w-full grid-cols-[2.5rem_minmax(0,1fr)_minmax(0,1.2fr)] items-baseline gap-2 rounded-md px-1.5 py-1 text-left text-sm outline-none hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50 aria-pressed:bg-accent pointer-coarse:py-2.5"
            >
              <span className="text-xs text-muted-foreground tabular-nums">{pin.number}</span>
              <span className="wrap-anywhere">{pin.name}</span>
              <span className={cn('font-medium wrap-anywhere', toCheck.has(pin.number) && 'text-warning')}>{pin.functions.join(' + ')}</span>
            </button>
          </li>
        ))}
      </ul>
      {!found.length && <p className="text-sm text-muted-foreground">No pin matches.</p>}
    </section>
  )
}
