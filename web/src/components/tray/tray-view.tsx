/** The picture of the board and the tray. What is where comes from the page around it. */
import { useEffect, useEffectEvent, useRef, useState } from 'react'
import { Group, Mesh, MeshStandardMaterial, PlaneGeometry, type Object3D } from 'three'

import { Problem } from '@/components/common'
import { paint, TOP } from '@/components/previews/board'
import { build, place } from '@/components/previews/model-view'
import type { Board, Size, SizeSource, Tray, TrayPart } from '@/lib/tray'
import { TrayScene, type Handlers, type Look, type ShownPiece, type View } from './scene'
import { buildBlock, buildPackage } from './shapes'
import type { Assets } from './use-assets'

export interface SizedPart {
  part: TrayPart
  size: Size
  source: SizeSource
  assets: Assets | undefined
}

/** Builds what a part looks like, with its middle at zero. */
function buildLook({ part, size, source, assets }: SizedPart): Look {
  const { footprint } = part
  const middle = footprint ? [footprint.x + footprint.width / 2, -(footprint.y + footprint.height / 2)] : (assets?.measured?.middle ?? [0, 0])
  let solid: Object3D
  if (assets?.model && assets.placement) {
    const model = build(assets.model)
    place(model, assets.placement)
    model.position.x -= middle[0]
    model.position.y -= middle[1]
    solid = new Group().add(model)
  } else if (part.package && source !== 'typed') {
    const known = part.package
    solid = buildPackage(footprint ? known : { ...known, width: size[0], depth: size[1] }, {
      name: part.part_number,
      color: part.component?.specs.find(([label]) => /colou?r/i.test(label))?.[1],
    })
    // Some footprints have the part the other way around.
    if (footprint && (known.width > size[0] || known.depth > size[1]) && known.width <= size[1] && known.depth <= size[0]) {
      solid.rotation.z = Math.PI / 2
      solid = new Group().add(solid)
    }
  } else {
    // A courtyard is a little larger than the part in it.
    const body: Size = footprint ? [size[0] * 0.88, size[1] * 0.88, size[2]] : size
    solid = buildBlock(body, part.part_number, source !== 'unknown')
  }
  let pads: Object3D | null = null
  if (assets?.drawing) {
    const [left, top, width, height] = assets.drawing.box
    const map = paint(assets.drawing, assets.drawing.box, TOP, false, null)
    const plane = new Mesh(new PlaneGeometry(width, height), new MeshStandardMaterial({ map, transparent: true, roughness: 0.5 }))
    plane.position.set(left + width / 2 - middle[0], -(top + height / 2) - middle[1], 0.02)
    pads = new Group().add(plane)
  }
  return { size, solid, pads }
}

interface Props extends Handlers {
  board: Board
  tray: Tray
  parts: SizedPart[]
  pieces: ShownPiece[]
  selected: string | null
  view: { side: View }
}

export default function TrayView({ board, tray, parts, pieces, selected, view, ...handlers }: Props) {
  const holder = useRef<HTMLDivElement>(null)
  const scene = useRef<TrayScene>(null)
  // What each part looks like now, and what that was made from.
  const looks = useRef(new Map<string, { from: unknown[]; look: Look }>())
  const [hasFailed, setHasFailed] = useState(false)
  const onSelect = useEffectEvent((key: string | null) => handlers.onSelect(key))
  const onDrag = useEffectEvent((key: string, x: number, y: number) => handlers.onDrag(key, x, y))
  const onDrop = useEffectEvent((key: string, x: number, y: number) => handlers.onDrop(key, x, y))
  useEffect(() => {
    // A canvas that has been given back cannot be used again, so each time gets its own.
    const canvas = document.createElement('canvas')
    canvas.className = 'size-full'
    canvas.setAttribute('role', 'img')
    canvas.setAttribute('aria-label', 'The board with the tray of parts in front of it')
    holder.current!.append(canvas)
    const known = looks.current
    try {
      scene.current = new TrayScene(canvas, {
        onSelect: (key) => onSelect(key),
        onDrag: (key, x, y) => onDrag(key, x, y),
        onDrop: (key, x, y) => onDrop(key, x, y),
      })
    } catch {
      setHasFailed(true)
    }
    return () => {
      scene.current?.stop()
      scene.current = null
      known.clear()
      canvas.remove()
    }
  }, [])
  useEffect(() => {
    scene.current?.setBoard(board)
    scene.current?.setTray(tray, Object.fromEntries(parts.map(({ part }) => [part.key, part.part_number])))
    // The names of the parts only change together with the tray.
    // oxlint-disable-next-line react-hooks/exhaustive-deps
  }, [board, tray])
  useEffect(() => {
    if (!scene.current) return
    const next = new Map<string, Look>()
    for (const sized of parts) {
      const { part, size, source, assets } = sized
      const from = [size.join(), source, assets?.model, assets?.drawing, JSON.stringify([assets?.placement, part.package, part.footprint])]
      let known = looks.current.get(part.key)
      if (!known || known.from.some((value, index) => value !== from[index])) {
        known = { from, look: buildLook(sized) }
        looks.current.set(part.key, known)
      }
      next.set(part.key, known.look)
    }
    for (const key of looks.current.keys()) if (!next.has(key)) looks.current.delete(key)
    scene.current.setPieces(pieces, next, selected)
  }, [parts, pieces, selected])
  useEffect(() => scene.current?.look(view.side), [view])
  return (
    <>
      <div ref={holder} className="size-full" />
      {hasFailed && (
        <div className="absolute inset-0 p-4">
          <Problem error={['This browser cannot show 3D graphics. The list of parts still works, and tells whether they fit.']} />
        </div>
      )}
    </>
  )
}
