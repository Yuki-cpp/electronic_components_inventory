/** The block diagram of a project: plan it as blocks, link them, and fill them with parts. */
import { useQueryClient } from '@tanstack/react-query'
import { cn } from 'cn'
import { ArrowLeftIcon, CheckIcon, MaximizeIcon, PlusIcon, SparklesIcon, TriangleAlertIcon, WorkflowIcon, ZoomInIcon, ZoomOutIcon } from 'lucide-react'
import { useId, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { Link, useParams } from 'react-router'
import { toast } from 'sonner'

import { BusyButton, Empty, LoadingRows, Page, PageHeader, Problem } from '@/components/common'
import { CompanionOffer, useAddParts, type Offer } from '@/components/companion-offer'
import { BLOCK_KINDS, DiagramCanvas, type Dragged, type Selection } from '@/components/diagram-canvas'
import { LinkDialog } from '@/components/diagram-link'
import { BlockPanel, PartSource, SupplyPanel, WirePanel } from '@/components/diagram-panel'
import { HelpButton } from '@/components/feature-guide'
import { ProjectNav } from '@/components/project-nav'
import { QuantityInput } from '@/components/quantity-input'
import { Button } from '@/components/ui/button'
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from '@/components/ui/dropdown-menu'
import { request } from '@/lib/api'
import {
  diagramKey,
  extent,
  freeSpot,
  listWires,
  placeSupplies,
  stateOf,
  useConnections,
  useDiagram,
  type Block,
  type BlockKind,
  type BlockLink,
  type Box,
  type Connection,
  type Diagram,
} from '@/lib/diagram'
import { MAX_UNITS } from '@/lib/projects'
import { useChange, useProject } from '@/lib/queries'
import { count } from '@/lib/text'
import type { ProjectDetails } from '@/lib/types'
import { useUnits } from './project'

export function DiagramPage() {
  const { id = '' } = useParams()
  const [units, setUnits] = useUnits()
  const project = useProject(id, units)
  const diagram = useDiagram(id)
  const connections = useConnections(id)
  const error = project.error ?? diagram.error ?? connections.error
  return (
    <Page wide>
      <Link to="/projects" className="-mb-3 inline-flex w-fit items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
        <ArrowLeftIcon className="size-4" aria-hidden /> All projects
      </Link>
      {project.data && (
        <>
          <PageHeader title={project.data.project.name} text="Drop parts on the blocks to fill the parts list. A block turns green when you have everything for it.">
            <HelpButton feature="diagram" project={id} />
          </PageHeader>
          <ProjectNav project={id} />
        </>
      )}
      {error ? (
        <Problem error={error} />
      ) : project.data && diagram.data && connections.data ? (
        <Editor key={id} id={id} data={project.data} diagram={diagram.data} connections={connections.data.connections} units={units} onUnits={setUnits} />
      ) : (
        <LoadingRows label="Loading the diagram" />
      )}
    </Page>
  )
}

const READABLE = 0.65
const SCALES = [0.3, 0.4, 0.5, 0.65, 0.8, 1, 1.25, 1.5]

interface Props {
  id: string
  data: ProjectDetails
  diagram: Diagram
  connections: Connection[]
  units: number
  onUnits: (units: number) => void
}

function Editor({ id, data, diagram, connections, units, onUnits }: Props) {
  const client = useQueryClient()
  const field = useId()
  const scroller = useRef<HTMLDivElement>(null)
  const [scale, setScale] = useState(1)
  const [selection, setSelection] = useState<Selection>(null)
  const [joining, setJoining] = useState<{ ends: [number, number]; planned?: BlockLink } | null>(null)
  const [offer, setOffer] = useState<Offer | null>(null)
  const { blocks } = diagram
  const path = `projects/${id}/blocks`
  const lines = useMemo(() => new Map(data.lines.map((line) => [line.id, line])), [data.lines])
  const supplies = useMemo(() => placeSupplies(diagram.supplies, blocks, diagram.power), [diagram.supplies, blocks, diagram.power])
  const wires = listWires(diagram, connections)
  const block = selection && 'block' in selection ? blocks.find((one) => one.id === selection.block) : undefined
  const wire = selection && 'wire' in selection ? wires.find(({ key }) => key === selection.wire) : undefined
  const supply = selection && 'block' in selection ? supplies.find((one) => one.id === selection.block) : undefined
  const find = (wanted: number) => blocks.find((one) => one.id === wanted)
  const nameOf = (wanted: number) => [...blocks, ...supplies].find((one) => one.id === wanted)!.name
  const ready = blocks.filter((one) => stateOf(one, lines) === 'ready').length

  const add = useChange((body: object[]) => request<{ ids: number[]; message: string }>(path, { method: 'POST', body: { blocks: body } }))
  const change = useChange(({ block: one, ...body }: { block: number; name?: string; kind?: BlockKind; x?: number; y?: number }) => request(`${path}/${one}`, { method: 'PATCH', body }), {
    // One drag after another must not be saved in the wrong order.
    queue: `diagram ${id}`,
  })
  const moveSupply = useChange(({ rail, x, y }: { rail: number; x: number; y: number }) => request(`${path}/supplies/${rail}`, { method: 'PATCH', body: { x, y } }), {
    queue: `diagram ${id}`,
  })
  const remove = useChange((one: number) => request<{ message: string; restore: object }>(`${path}/${one}`, { method: 'DELETE' }))
  const move = useChange(({ to, line, from }: { to: number; line: number; from?: number }) => request(`${path}/${to}/lines`, { method: 'POST', body: { line_id: line, from_block: from } }))
  const setQuantity = useChange(({ line, quantity }: { line: number; quantity: number }) => request(`${path}/${block!.id}/lines/${line}`, { method: 'PATCH', body: { quantity } }))
  const takeOut = useChange((line: number) => request(`${path}/${block!.id}/lines/${line}`, { method: 'DELETE' }))
  const changeLink = useChange(({ link, ...body }: { link: number; kind?: string; label?: string }) => request(`${path}/links/${link}`, { method: 'PATCH', body }))
  const addLink = useChange((body: object) => request(`${path}/links`, { method: 'POST', body }))
  const removeLink = useChange((link: number) => request<{ message: string; restore: object }>(`${path}/links/${link}`, { method: 'DELETE' }))
  const addParts = useAddParts({ onDone: setOffer })

  /** Shows all of it, but no smaller than the smallest scale. */
  const fit = (smallest = SCALES[0]) => {
    const box = scroller.current
    if (!box) return
    const size = extent([...blocks, ...supplies])
    const wanted = Math.min(box.clientWidth / size.width, box.clientHeight / size.height, 1)
    setScale(Math.max(smallest, Math.floor(wanted * 100) / 100))
    box.scrollTo(0, 0)
  }
  // Starts so that all of it shows, unless the names would be too small to read, as on a phone.
  const hasBlocks = blocks.length > 0
  const fitOnce = useRef(fit)
  fitOnce.current = fit
  useLayoutEffect(() => {
    if (hasBlocks) fitOnce.current(READABLE)
  }, [hasBlocks])

  const place = async (one: Box, x: number, y: number) => {
    // Shown at once, rather than back at the old place until the answer is there.
    await client.cancelQueries({ queryKey: diagramKey(id) })
    const put = <Moved extends { id: number }>(other: Moved) => (other.id === one.id ? { ...other, x, y } : other)
    client.setQueryData<Diagram>(diagramKey(id), (old) => old && { ...old, blocks: old.blocks.map(put), supplies: old.supplies.map(put) })
    if (one.id < 0) moveSupply.mutate({ rail: -one.id, x, y })
    else change.mutate({ block: one.id, x, y })
  }
  const put = (to: Block, dragged: Dragged) => {
    if ('part' in dragged) addParts.mutate({ project: id, parts: [{ component_id: dragged.part, quantity: 1, block_id: to.id }] })
    else if (dragged.from !== to.id) move.mutate({ to: to.id, line: dragged.line, from: dragged.from })
  }
  const addBlock = (kind: BlockKind) =>
    add.mutate([{ kind, name: BLOCK_KINDS[kind].label, ...freeSpot([...blocks, ...supplies]) }], { onSuccess: ({ ids }) => setSelection({ block: ids[0] }) })
  const deleteBlock = (one: Block) =>
    remove.mutate(one.id, {
      onSuccess: ({ message, restore }) => void toast.success(message, { duration: 15_000, action: { label: 'Undo', onClick: () => add.mutate([restore]) } }),
    })
  const deleteLink = (link: BlockLink) =>
    removeLink.mutate(link.id, {
      onSuccess: ({ message, restore }) => void toast.success(message, { duration: 15_000, action: { label: 'Undo', onClick: () => addLink.mutate(restore) } }),
    })
  const ends = joining && ([find(joining.ends[0]), find(joining.ends[1])] as const)
  const zoom = (step: number) => {
    const next = step > 0 ? SCALES.find((one) => one > scale + 0.01) : SCALES.findLast((one) => one < scale - 0.01)
    if (next) setScale(next)
  }

  const addMenu = (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button className="pointer-coarse:h-11" disabled={add.isPending}>
          <PlusIcon /> Add a block
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="power-flow">
        {Object.entries(BLOCK_KINDS).map(([kind, { label, icon: Icon, color }]) => (
          <DropdownMenuItem key={kind} className="pointer-coarse:py-2.5" onSelect={() => addBlock(kind as BlockKind)}>
            <Icon style={{ color }} aria-hidden /> {label}
          </DropdownMenuItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  )
  return (
    <>
      {!blocks.length ? (
        <Empty icon={WorkflowIcon} title="No blocks yet">
          <p>Draw the project as blocks, such as its power, its microcontroller and its sensors, before you choose any part.</p>
          <div className="mt-4 flex flex-wrap justify-center gap-2">
            <BusyButton className="pointer-coarse:h-11" busy={add.isPending} onClick={() => add.mutate(USUAL)}>
              <SparklesIcon /> Start with the usual blocks
            </BusyButton>
            {addMenu}
          </div>
        </Empty>
      ) : (
        <>
          <div className="flex flex-wrap items-center gap-x-5 gap-y-3">
            {addMenu}
            <div className="flex items-center gap-2 text-sm">
              <label htmlFor={field} className="font-medium">
                Units to build
              </label>
              <QuantityInput id={field} className="w-20 pointer-coarse:h-11" value={units} max={MAX_UNITS} onSave={onUnits} />
            </div>
            <p role="status" className={cn('flex items-center gap-2 text-sm font-medium', ready === blocks.length ? 'text-success' : 'text-muted-foreground')}>
              {ready === blocks.length ? <CheckIcon className="size-4" aria-hidden /> : <TriangleAlertIcon className="size-4" aria-hidden />}
              {ready} of {count(blocks.length, 'block')} ready
            </p>
            <div role="group" aria-label="Zoom" className="ml-auto flex items-center gap-1">
              <Button variant="outline" size="icon" className="pointer-coarse:size-11" aria-label="Smaller" disabled={scale <= SCALES[0]} onClick={() => zoom(-1)}>
                <ZoomOutIcon />
              </Button>
              <span className="w-12 text-center text-sm text-muted-foreground tabular-nums">{Math.round(scale * 100)} %</span>
              <Button variant="outline" size="icon" className="pointer-coarse:size-11" aria-label="Larger" disabled={scale >= SCALES[SCALES.length - 1]} onClick={() => zoom(1)}>
                <ZoomInIcon />
              </Button>
              <Button variant="outline" size="icon" className="pointer-coarse:size-11" aria-label="Show all of it" title="Show all of it" onClick={() => fit()}>
                <MaximizeIcon />
              </Button>
            </div>
          </div>
          <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_21rem]">
            <DiagramCanvas
              scroller={scroller}
              blocks={blocks}
              supplies={supplies}
              wires={wires}
              lines={lines}
              scale={scale}
              selection={selection}
              onSelect={setSelection}
              onMove={place}
              onLink={(from, to) => setJoining({ ends: [from, to] })}
              onDrop={put}
            />
            <div className="min-w-0 space-y-4">
              {block && (
                <BlockPanel
                  key={block.id}
                  project={id}
                  block={block}
                  others={blocks.filter((one) => one.id !== block.id)}
                  lines={lines}
                  onChange={(changes) => change.mutate({ block: block.id, ...changes })}
                  onQuantity={(line, quantity) => setQuantity.mutate({ line, quantity })}
                  onTakeOut={(line) => takeOut.mutate(line)}
                  onLink={(to) => setJoining({ ends: [block.id, to] })}
                  onDelete={() => deleteBlock(block)}
                  onClose={() => setSelection(null)}
                />
              )}
              {supply && <SupplyPanel project={id} supply={supply} onClose={() => setSelection(null)} />}
              {wire && (
                <WirePanel
                  key={wire.key}
                  project={id}
                  wire={wire}
                  names={[nameOf(wire.from), nameOf(wire.to)]}
                  onChange={(changes) => changeLink.mutate({ link: wire.link!.id, ...changes })}
                  onChips={() => setJoining({ ends: [wire.from, wire.to], planned: wire.link })}
                  onDelete={() => deleteLink(wire.link!)}
                  onClose={() => setSelection(null)}
                />
              )}
              <PartSource
                project={data.project.id}
                lines={data.lines}
                blocks={blocks}
                block={block}
                onPut={(dragged) => block && put(block, dragged)}
                onBuy={(part) => block && addParts.mutate({ project: id, parts: [{ part_number: part, quantity: 1, block_id: block.id }] })}
              />
            </div>
          </div>
        </>
      )}
      {ends?.[0] && ends[1] && (
        <LinkDialog project={id} ends={[ends[0], ends[1]]} blocks={blocks} lines={lines} connections={connections} planned={joining!.planned} onClose={() => setJoining(null)} />
      )}
      {offer && <CompanionOffer offer={offer} onClose={() => setOffer(null)} />}
    </>
  )
}

/** Around the microcontroller, with what feeds it on the left and what it talks to on the right. */
const USUAL = [
  { name: 'Power', kind: 'power', x: 40, y: 40 },
  { name: 'Connectors', kind: 'connector', x: 40, y: 240 },
  { name: 'Microcontroller', kind: 'controller', x: 320, y: 140 },
  { name: 'Sensors', kind: 'sensor', x: 600, y: 40 },
  { name: 'Outputs', kind: 'output', x: 600, y: 240 },
]
