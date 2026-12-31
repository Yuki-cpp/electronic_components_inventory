/** All parts of a project in 3D at their true size, to try out on the outline of a board whether they fit. */
import { useQuery } from '@tanstack/react-query'
import { cn } from 'cn'
import { ArrowLeftIcon, BoxIcon, CircleCheckIcon, InboxIcon, LayoutGridIcon, PlusIcon, RotateCwIcon, RulerIcon, TriangleAlertIcon, XIcon } from 'lucide-react'
import { useEffect, useEffectEvent, useMemo, useRef, useState, type KeyboardEvent } from 'react'
import { Link, useParams } from 'react-router'
import { toast } from 'sonner'

import { Empty, Loading, LoadingRows, Page, PageHeader, Problem, Segmented } from '@/components/common'
import { HelpButton } from '@/components/feature-guide'
import { ProjectNav } from '@/components/project-nav'
import { Millimeters } from '@/components/tray/millimeters'
import { VIEWS, type Mark, type ShownPiece, type View } from '@/components/tray/scene'
import TrayView, { type SizedPart } from '@/components/tray/tray-view'
import { useAssets } from '@/components/tray/use-assets'
import { Button } from '@/components/ui/button'
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select'
import { request } from '@/lib/api'
import { showProblem } from '@/lib/queries'
import { count, detailsUrl } from '@/lib/text'
import {
  arrange,
  buildTray,
  findPlace,
  GRID,
  judge,
  LARGEST_BOARD,
  listPieces,
  PRESETS,
  showSize,
  sizeOf,
  SMALLEST_BOARD,
  snap,
  suggestBoard,
  touchesBoard,
  toRect,
  type Board,
  type Piece,
  type Place,
  type Size,
  type TrayData,
  type TrayLayout,
  type Verdict,
} from '@/lib/tray'

const SOURCES = {
  footprint: 'Room of its footprint',
  model: 'Measured from its 3D model',
  typed: 'Size you entered',
  package: 'Typical size of',
  unknown: 'Size not known',
}

export default function ProjectTrayPage() {
  const { id = '' } = useParams()
  const { data, error } = useQuery({
    queryKey: ['project', id, 'tray'],
    queryFn: ({ signal }) => request<TrayData>(`projects/${encodeURIComponent(id)}/tray`, { signal }),
    // The page keeps the layout itself while it is open, so it must start from the saved one.
    gcTime: 0,
  })
  return (
    <Page wide>
      <Link to={`/projects/${id}`} className="-mb-3 inline-flex w-fit items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
        <ArrowLeftIcon className="size-4" aria-hidden /> {data?.name ?? 'The project'}
      </Link>
      <PageHeader
        title={`3D tray of ${data?.name ?? 'the project'}`}
        text="The parts of one unit at their true size. Drag them onto the board to see whether they would fit, long before you draw a layout."
      >
        <HelpButton feature="tray" project={id} />
      </PageHeader>
      <ProjectNav project={id} />
      {data ? (
        data.parts.length ? (
          <Workbench key={id} project={id} data={data} />
        ) : (
          <Empty icon={BoxIcon} title="No parts yet">
            Add parts to <Link to={`/projects/${id}`}>the project</Link>, and they lie here in a tray.
          </Empty>
        )
      ) : error ? (
        <Problem error={error} />
      ) : (
        <LoadingRows label="Loading the tray" />
      )}
    </Page>
  )
}

/** The same object as long as its content is the same, so that nothing is built again without a need. */
function useSteady<Value>(value: Value): Value {
  const text = JSON.stringify(value)
  return useMemo(() => JSON.parse(text) as Value, [text])
}

/** Saves the layout a moment after the last change, and at once when the user leaves. */
function useSaving(project: string, layout: TrayLayout) {
  const saved = useRef(layout)
  const last = useRef(Promise.resolve())
  const save = useEffectEvent(() => {
    if (saved.current === layout) return
    saved.current = layout
    // One after the other, so that the latest is the one that stays.
    last.current = last.current
      .then(() => request(`projects/${encodeURIComponent(project)}/tray`, { method: 'PUT', body: layout }))
      .then(() => undefined, showProblem)
  })
  useEffect(() => {
    const timer = setTimeout(() => save(), 400)
    return () => clearTimeout(timer)
  }, [layout])
  const latest = useRef({ project, layout })
  useEffect(() => {
    latest.current = { project, layout }
  })
  useEffect(
    () => () => {
      if (saved.current === latest.current.layout) return
      const { layout: body } = latest.current
      void last.current.then(() => request(`projects/${encodeURIComponent(latest.current.project)}/tray`, { method: 'PUT', body })).catch(showProblem)
    },
    [],
  )
}

function Workbench({ project, data }: { project: string; data: TrayData }) {
  const { parts } = data
  const [layout, setLayout] = useState(data.layout)
  useSaving(project, layout)
  const [selected, setSelected] = useState<string | null>(null)
  const [view, setView] = useState<{ side: View }>({ side: '3D' })
  // A piece that is being dragged may be anywhere until it is dropped.
  const [dragged, setDragged] = useState<{ key: string; place: Place } | null>(null)
  const { assets, loading, total } = useAssets(parts)

  const pieces = useMemo(() => listPieces(parts), [parts])
  const sized: (SizedPart & { isHeightSure: boolean })[] = parts.map((part) => {
    const own = part.component ? assets[part.component.id] : undefined
    return { part, assets: own, ...sizeOf(part, layout.sizes[part.key], own?.measured) }
  })
  const sizes = useSteady(Object.fromEntries(sized.map(({ part, size }) => [part.key, size])))
  // Not from the 3D models, so that the board does not grow while they load.
  const suggested = useSteady(suggestBoard(pieces.map(({ part }) => sizeOf(parts.find(({ key }) => key === part)!).size)))
  const board = layout.board ?? suggested
  const tray = useMemo(() => buildTray(pieces, sizes, board), [pieces, sizes, board])
  const places = dragged ? { ...layout.pieces, [dragged.key]: dragged.place } : layout.pieces
  if (dragged && !touchesBoard(toRect(dragged.place, sizes[partOf(dragged.key)]), board)) delete places[dragged.key]
  const verdict = judge(pieces, sizes, places, board)

  const change = (next: Partial<TrayLayout>) => setLayout((old) => ({ ...old, board: old.board ?? board, ...next }))
  /** A change of many pieces at once, which can be taken back. */
  const changeMany = (next: Partial<TrayLayout>, message: string, isProblem = false) => {
    const before = layout.pieces
    change(next)
    ;(isProblem ? toast.warning : toast.success)(message, { action: { label: 'Undo', onClick: () => change({ pieces: before }) } })
  }
  const move = (key: string, place: Place | null) => {
    const next = { ...layout.pieces }
    if (place) next[key] = place
    else delete next[key]
    change({ pieces: next })
  }
  const draggedTo = (key: string, x: number, y: number): Place => [snap(x), snap(y), (layout.pieces[key] ?? tray.slots[key])[2]]
  const turn = (key: string, by: number) => {
    const [x, y, old] = layout.pieces[key]
    move(key, [x, y, (old + by + 360) % 360])
  }
  const putOnBoard = (piece: Piece | undefined) => {
    if (!piece) return
    const taken = pieces.filter(({ key }) => layout.pieces[key]).map(({ key, part }) => toRect(layout.pieces[key], sizes[part]))
    const place = findPlace(sizes[piece.part], taken, board)
    setSelected(piece.key)
    if (place) move(piece.key, place)
    else toast.warning('There is no free place on the board for it.')
  }
  const arrangeAll = () => {
    const { pieces: next, left } = arrange(pieces, sizes, layout.pieces, board)
    if (left) changeMany({ pieces: next }, `There is no room for ${count(left, 'more part')}. Try a larger board.`, true)
    else changeMany({ pieces: next }, 'All parts have a place on the board.')
  }
  const onKeyDown = (event: KeyboardEvent) => {
    if (!selected || (event.target as HTMLElement).closest('button, input, select, a') || event.ctrlKey || event.metaKey || event.altKey) return
    const place = layout.pieces[selected]
    const arrows: Record<string, [number, number]> = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, 1], ArrowDown: [0, -1] }
    const arrow = arrows[event.key]
    if (event.key === 'Escape') setSelected(null)
    else if (!place) return
    else if (arrow) {
      const step = event.shiftKey ? 5 : GRID
      const next: Place = [place[0] + arrow[0] * step, place[1] + arrow[1] * step, place[2]]
      // The keys never lose a piece from the board.
      if (touchesBoard(toRect(next, sizes[partOf(selected)]), board)) move(selected, next)
    } else if (event.key.toLowerCase() === 'r') turn(selected, event.shiftKey ? 15 : -90)
    else if (event.key === 'Delete' || event.key === 'Backspace') move(selected, null)
    else return
    event.preventDefault()
  }

  const shown: ShownPiece[] = pieces.map(({ key, part }) => {
    const isDragged = dragged?.key === key
    const marks: Mark[] = []
    if (key === selected) marks.push('selected')
    if (verdict.overlapping.has(key)) marks.push('overlapping')
    else if (verdict.overEdge.has(key)) marks.push('over-edge')
    return { key, part, place: isDragged ? dragged.place : (places[key] ?? tray.slots[key]), isPlaced: !!places[key], marks }
  })
  const chosen = selected ? sized.find(({ part }) => part.key === partOf(selected)) : undefined
  const listed = parts.reduce((sum, { quantity }) => sum + quantity, 0)
  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
      {/* The picture stays while the list of parts beside it scrolls. */}
      <div className="min-w-0 space-y-3 self-start lg:sticky lg:top-4">
        <div className="flex flex-wrap items-center gap-2">
          <Segmented
            label="View"
            value={view.side}
            options={(Object.keys(VIEWS) as View[]).map((side) => ({ value: side, label: side }))}
            // Also when it is the same one, to see everything again.
            onChange={(side) => setView({ side })}
          />
          <div className="ml-auto flex flex-wrap gap-2">
            <Button variant="outline" className="pointer-coarse:h-11" disabled={verdict.placed === pieces.length} onClick={arrangeAll}>
              <LayoutGridIcon /> Arrange on the board
            </Button>
            <Button
              variant="outline"
              className="pointer-coarse:h-11"
              disabled={!verdict.placed}
              onClick={() => changeMany({ pieces: {} }, 'All parts are back in the tray.')}
            >
              <InboxIcon /> Empty the board
            </Button>
          </div>
        </div>
        {/* The keys move the chosen piece, so this can be reached with the keyboard. */}
        <div
          role="group"
          aria-label="Board and tray"
          // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex
          tabIndex={0}
          onKeyDown={onKeyDown}
          className="relative h-[60dvh] min-h-80 overflow-hidden rounded-xl border bg-gradient-to-b from-muted/30 to-muted outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50 lg:h-[calc(100dvh-17rem)]"
        >
          <TrayView
            board={board}
            tray={tray}
            parts={sized}
            pieces={shown}
            selected={selected}
            view={view}
            onSelect={setSelected}
            onDrag={(key, x, y) => setDragged({ key, place: draggedTo(key, x, y) })}
            onDrop={(key, x, y) => {
              const place = draggedTo(key, x, y)
              move(key, touchesBoard(toRect(place, sizes[partOf(key)]), board) ? place : null)
              setDragged(null)
            }}
          />
          {loading > 0 && (
            <div className="pointer-events-none absolute bottom-3 left-3 rounded-lg border bg-background/90 px-3 py-2">
              <Loading>{`Loading 3D models: ${total - loading} of ${total}`}</Loading>
            </div>
          )}
          {selected && chosen && (
            <section
              aria-label="Chosen part"
              className="absolute top-3 left-3 max-w-[min(20rem,calc(100%-1.5rem))] space-y-2 rounded-lg border bg-background/95 p-3 text-sm shadow-sm"
            >
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <PartName sized={chosen} />
                  <p className="text-xs text-muted-foreground">{describeSize(chosen)}</p>
                </div>
                <Button variant="ghost" size="icon" className="-mt-1 -mr-1 size-7 pointer-coarse:size-10" aria-label="Choose nothing" onClick={() => setSelected(null)}>
                  <XIcon />
                </Button>
              </div>
              {(verdict.overlapping.has(selected) || verdict.overEdge.has(selected)) && (
                <p className={cn('text-xs font-medium', verdict.overlapping.has(selected) ? 'text-destructive' : 'text-warning')}>
                  {verdict.overlapping.has(selected) ? 'It overlaps another part.' : 'It sticks out over the edge of the board.'}
                </p>
              )}
              <div className="flex flex-wrap gap-2">
                {layout.pieces[selected] ? (
                  <>
                    <Button variant="outline" size="sm" className="pointer-coarse:h-10" onClick={() => turn(selected, -90)}>
                      <RotateCwIcon /> Turn
                    </Button>
                    <Button variant="outline" size="sm" className="pointer-coarse:h-10" onClick={() => move(selected, null)}>
                      <InboxIcon /> Back to the tray
                    </Button>
                  </>
                ) : (
                  <Button variant="outline" size="sm" className="pointer-coarse:h-10" onClick={() => putOnBoard(pieces.find(({ key }) => key === selected))}>
                    <PlusIcon /> Put on the board
                  </Button>
                )}
              </div>
            </section>
          )}
        </div>
        <p className="text-xs text-muted-foreground">
          Drag beside the parts to turn the picture, and scroll or pinch to zoom. The arrow keys move the chosen part by {GRID} mm, with Shift by 5 mm. R turns it by
          90°, Shift+R by 15°, and Delete puts it back. Each square on the board is 10 mm.
        </p>
      </div>
      <aside className="min-w-0 space-y-6">
        <BoardSize board={board} onChange={(next) => change({ board: next })} />
        <Result verdict={verdict} total={pieces.length} hasUnknown={sized.some(({ source }) => source === 'unknown')} />
        <section aria-label="Parts" className="space-y-2 text-sm">
          <h2 className="font-semibold">Parts</h2>
          {listed > pieces.length && (
            <p className="text-xs text-muted-foreground">
              Shows {pieces.length.toLocaleString('en-US')} of the {listed.toLocaleString('en-US')} pieces.
            </p>
          )}
          <ul className="divide-y rounded-lg border">
            {sized.map((own) => (
              <PartRow
                key={own.part.key}
                sized={own}
                pieces={pieces.filter(({ part }) => part === own.part.key)}
                places={places}
                isChosen={chosen?.part.key === own.part.key}
                onChoose={setSelected}
                onPut={putOnBoard}
                onSize={(size) => {
                  const next = { ...layout.sizes }
                  if (size) next[own.part.key] = size
                  else delete next[own.part.key]
                  change({ sizes: next })
                }}
                isTyped={!!layout.sizes[own.part.key]}
              />
            ))}
          </ul>
        </section>
      </aside>
    </div>
  )
}

/** The key of the part that a piece is one of. */
const partOf = (piece: string) => piece.slice(0, piece.lastIndexOf('.'))

function PartName({ sized: { part } }: { sized: SizedPart }) {
  return (
    <p className="font-medium wrap-anywhere">
      {part.component ? (
        <Link to={detailsUrl(part.component.id)} className="hover:underline">
          {part.part_number}
        </Link>
      ) : (
        part.part_number
      )}
      {part.note && <span className="font-normal text-muted-foreground"> · {part.note}</span>}
    </p>
  )
}

function describeSize({ part, size, source, assets, isHeightSure }: SizedPart & { isHeightSure: boolean }) {
  if (source === 'unknown') return `${SOURCES.unknown}. Shown as a block of ${showSize(size)}.`
  const text = source === 'package' ? `${SOURCES.package} ${part.package!.name}` : SOURCES[source]
  const height = isHeightSure ? '' : ', height is a guess'
  return `${showSize(size)} · ${text}${height}${assets?.hasFailed ? '. Its 3D model cannot be shown' : ''}`
}

function PartRow({
  sized,
  pieces,
  places,
  isChosen,
  isTyped,
  onChoose,
  onPut,
  onSize,
}: {
  sized: SizedPart & { isHeightSure: boolean }
  pieces: Piece[]
  places: Record<string, Place>
  isChosen: boolean
  isTyped: boolean
  onChoose: (key: string) => void
  onPut: (piece: Piece | undefined) => void
  onSize: (size: Size | null) => void
}) {
  const { part, size, source, assets } = sized
  const [isEditing, setIsEditing] = useState(false)
  const placed = pieces.filter(({ key }) => places[key]).length
  const next = pieces.find(({ key }) => !places[key])
  // A model knows its own size, and a footprint how much room it needs.
  const canEdit = !assets?.measured
  const fields = part.footprint ? ([[2, 'Height']] as const) : ([[0, 'Width'], [1, 'Depth'], [2, 'Height']] as const)
  return (
    <li className={cn('space-y-2 p-3', isChosen && 'bg-accent')}>
      <div className="flex items-start gap-2">
        <button
          type="button"
          className="min-w-0 flex-1 rounded-sm text-left outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
          aria-label={`Show ${part.part_number} in the picture`}
          onClick={() => onChoose((next ?? pieces[0]).key)}
        >
          <p className="font-medium wrap-anywhere">
            {part.part_number}
            {part.quantity > 1 && <span className="font-normal text-muted-foreground"> × {part.quantity.toLocaleString('en-US')}</span>}
          </p>
          <p className="text-xs text-muted-foreground">
            {part.module && `From ${part.module}. `}
            {describeSize(sized)}
          </p>
          <p className="text-xs text-muted-foreground tabular-nums">
            {placed} of {pieces.length} on the board
          </p>
        </button>
        {canEdit && (
          <Button
            variant="ghost"
            size="icon"
            className="size-8 pointer-coarse:size-11"
            aria-label={`Enter the size of ${part.part_number}`}
            title="Enter its size"
            aria-expanded={isEditing}
            onClick={() => setIsEditing(!isEditing)}
          >
            <RulerIcon />
          </Button>
        )}
        <Button
          variant="outline"
          size="icon"
          className="size-8 pointer-coarse:size-11"
          aria-label={`Put ${part.part_number} on the board`}
          title="Put one on the board"
          disabled={!next}
          onClick={() => onPut(next)}
        >
          <PlusIcon />
        </Button>
      </div>
      {canEdit && (isEditing || source === 'unknown') && (
        <div className="flex flex-wrap items-end gap-2">
          {fields.map(([index, label]) => (
            <label key={label} className="w-16 space-y-1 text-xs text-muted-foreground">
              {label}
              <Millimeters
                label={`${label} of ${part.part_number} in mm`}
                value={size[index]}
                low={0.1}
                high={500}
                onSave={(value) => {
                  setIsEditing(true)
                  onSize(size.map((old, at) => (at === index ? value : Math.min(500, Math.max(0.1, old)))) as Size)
                }}
              />
            </label>
          ))}
          <span className="pb-2 text-xs text-muted-foreground">mm</span>
          {isTyped && (
            <Button variant="ghost" size="sm" className="pointer-coarse:h-11" onClick={() => onSize(null)}>
              Reset
            </Button>
          )}
        </div>
      )}
    </li>
  )
}

function BoardSize({ board, onChange }: { board: Board; onChange: (board: Board) => void }) {
  const same = PRESETS.find(({ board: other }) => other.shape === board.shape && other.width === board.width && other.height === board.height)
  const field = (name: 'width' | 'height', label: string) => (
    <label className="min-w-0 flex-1 space-y-1 text-xs text-muted-foreground">
      {label} (mm)
      <Millimeters
        label={`${label} of the board in mm`}
        value={board[name]}
        low={SMALLEST_BOARD}
        high={LARGEST_BOARD}
        onSave={(value) => onChange(board.shape === 'round' ? { ...board, width: value, height: value } : { ...board, [name]: value })}
      />
    </label>
  )
  return (
    <section aria-label="Board" className="space-y-3 text-sm">
      <div className="flex items-center justify-between gap-2">
        <h2 className="font-semibold">Board</h2>
        <Segmented
          label="Shape of the board"
          value={board.shape}
          options={[
            { value: 'rectangle', label: 'Rectangle' },
            { value: 'round', label: 'Round' },
          ]}
          onChange={(shape) => shape !== board.shape && onChange({ shape, width: board.width, height: board.shape === 'round' ? board.height : shape === 'round' ? board.width : board.height })}
        />
      </div>
      <div className="flex gap-2">
        {board.shape === 'round' ? (
          field('width', 'Diameter')
        ) : (
          <>
            {field('width', 'Width')}
            {field('height', 'Height')}
          </>
        )}
      </div>
      <NativeSelect
        aria-label="Usual board sizes"
        className="pointer-coarse:h-11"
        value={same?.name ?? ''}
        onChange={(event) => {
          const chosen = PRESETS.find(({ name }) => name === event.target.value)
          if (chosen) onChange(chosen.board)
        }}
      >
        <NativeSelectOption value="">Your own size</NativeSelectOption>
        {PRESETS.map(({ name }) => (
          <NativeSelectOption key={name} value={name}>
            {name}
          </NativeSelectOption>
        ))}
      </NativeSelect>
    </section>
  )
}

function Result({ verdict, total, hasUnknown }: { verdict: Verdict; total: number; hasUnknown: boolean }) {
  const { placed, overlapping, overEdge, covered, tallest } = verdict
  const isGood = placed === total && !overlapping.size && !overEdge.size
  const text = overlapping.size
    ? `${count(overlapping.size, 'part overlaps', 'parts overlap')}`
    : placed < total
      ? `${placed} of ${count(total, 'part')} on the board`
      : overEdge.size
        ? `${count(overEdge.size, 'part sticks', 'parts stick')} out over the edge`
        : 'All parts fit on the board'
  return (
    <section aria-label="Does it fit?" className="space-y-2 text-sm">
      <h2 className="font-semibold">Does it fit?</h2>
      <p
        role="status"
        className={cn('flex items-center gap-2 font-medium', isGood ? 'text-success' : overlapping.size ? 'text-destructive' : overEdge.size && 'text-warning')}
      >
        {isGood ? <CircleCheckIcon className="size-4 shrink-0" aria-hidden /> : (overlapping.size > 0 || overEdge.size > 0) && <TriangleAlertIcon className="size-4 shrink-0" aria-hidden />}
        {text}
      </p>
      <div className="h-2 overflow-hidden rounded-full bg-muted" aria-hidden>
        <div className={cn('h-full rounded-full', covered > 1 ? 'bg-destructive' : 'bg-primary')} style={{ width: `${Math.min(100, covered * 100)}%` }} />
      </div>
      <p className="text-xs text-muted-foreground">
        The parts on it cover {Math.round(covered * 100)}% of the board. Traces, vias and mounting holes need room too.
        {placed > 0 && ` The tallest part on it is ${showSize([tallest])} high.`}
        {hasUnknown && ' Enter the sizes that are not known to be sure.'}
      </p>
    </section>
  )
}
