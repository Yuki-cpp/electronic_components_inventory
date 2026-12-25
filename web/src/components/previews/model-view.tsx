/** A 3D model that can be turned. It only draws when something changes, so it costs nothing while it is just there. */
import { useEffect, useRef, useState } from 'react'
import {
  AmbientLight,
  Box3,
  BufferAttribute,
  BufferGeometry,
  Color,
  DirectionalLight,
  DoubleSide,
  Group,
  MathUtils,
  Mesh,
  MeshStandardMaterial,
  PerspectiveCamera,
  Scene,
  Sphere,
  Vector3,
  WebGLRenderer,
} from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'

import { Problem } from '@/components/common'
import { Button } from '@/components/ui/button'
import type { Model } from '@/lib/model'
import type { DrawingView, Placement } from '@/lib/types'
import { buildBoard } from './board'

const NO_COLOR = [0.35, 0.35, 0.37]
// Where the viewer stands. Straight from above, the camera would not know which way is up.
const SIDES = {
  '3D': [-0.6, -1, 0.8],
  Top: [0, -0.0001, 1],
  Front: [0, -1, 0],
  Side: [1, 0, 0],
} as const
type Side = keyof typeof SIDES

function build({ positions, normals, groups }: Model) {
  const corners = new BufferAttribute(positions, 3)
  const directions = new BufferAttribute(normals, 3)
  const solid = new Group()
  for (const { color, index } of groups) {
    const geometry = new BufferGeometry()
    geometry.setAttribute('position', corners)
    geometry.setAttribute('normal', directions)
    geometry.setIndex(new BufferAttribute(index, 1))
    const [red, green, blue] = color ?? NO_COLOR
    const material = new MeshStandardMaterial({ color: new Color(red, green, blue), roughness: 0.6, metalness: 0.1, side: DoubleSide })
    solid.add(new Mesh(geometry, material))
  }
  return solid
}

/** Puts an object where KiCad would. KiCad turns clockwise: first around X, then Y, then Z. */
export function place(object: Group, { offset, scale, rotate }: Placement) {
  const [x, y, z] = rotate.map((angle) => -MathUtils.degToRad(angle))
  object.rotation.set(x, y, z, 'ZYX')
  object.position.set(offset[0], offset[1], offset[2])
  object.scale.set(scale[0], scale[1], scale[2])
}

function show(canvas: HTMLCanvasElement, model: Model, view: DrawingView | null, placement: Placement, isLarge: boolean) {
  const renderer = new WebGLRenderer({ canvas, antialias: true, alpha: true })
  const scene = new Scene()
  const solid = build(model)
  place(solid, placement)
  scene.add(solid)
  const base = view && buildBoard(view)
  if (base) scene.add(base.board)
  const { center, radius } = new Box3().setFromObject(scene).getBoundingSphere(new Sphere())
  const size = radius || 1

  const camera = new PerspectiveCamera(30, 1, size / 100, size * 100)
  camera.up.set(0, 0, 1)
  // The lights move with the viewer, so that no side is ever black.
  const light = new DirectionalLight(0xffffff, 2.6)
  light.position.set(-size, size * 2, size)
  light.target.position.set(0, 0, -size * 4)
  camera.add(light, light.target)
  scene.add(camera, new AmbientLight(0xffffff, 1.4))

  const draw = () => renderer.render(scene, camera)
  const controls = new OrbitControls(camera, canvas)
  controls.minDistance = size * 0.5
  controls.maxDistance = size * 20
  // In the small picture, the wheel and swiping up or down still scroll the details.
  controls.enableZoom = isLarge
  controls.enablePan = isLarge
  if (!isLarge) canvas.style.touchAction = 'pan-y'
  controls.addEventListener('change', draw)

  const look = (side: Side) => {
    controls.target.copy(center)
    camera.position.copy(new Vector3(...SIDES[side]).normalize().multiplyScalar(size * 3.9).add(center))
    controls.update()
    draw()
  }
  look('3D')

  const resize = () => {
    const { clientWidth: width, clientHeight: height } = canvas
    if (!width || !height) return
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2))
    renderer.setSize(width, height, false)
    camera.aspect = width / height
    camera.zoom = Math.min(1, camera.aspect)
    camera.updateProjectionMatrix()
    draw()
  }
  const observer = new ResizeObserver(resize)
  observer.observe(canvas)
  resize()

  return {
    look,
    move: (next: Placement) => {
      place(solid, next)
      draw()
    },
    showBoard: (isShown: boolean) => {
      if (base) base.board.visible = isShown
      draw()
    },
    stop: () => {
      observer.disconnect()
      controls.dispose()
      base?.dispose()
      for (const mesh of solid.children as Mesh<BufferGeometry, MeshStandardMaterial>[]) {
        mesh.geometry.dispose()
        mesh.material.dispose()
      }
      renderer.dispose()
      // Browsers only allow a few of these at a time.
      renderer.forceContextLoss()
    },
  }
}

interface Props {
  model: Model
  /** The footprint, for the board under the model. */
  footprint: DrawingView | null
  placement: Placement
  label: string
  isLarge?: boolean
}

export default function ModelView({ model, footprint, placement, label, isLarge = false }: Props) {
  const holder = useRef<HTMLDivElement>(null)
  const viewer = useRef<ReturnType<typeof show>>(null)
  const latest = useRef(placement)
  const [hasFailed, setHasFailed] = useState(false)
  const [hasBoard, setHasBoard] = useState(true)
  useEffect(() => {
    // A canvas that has been given back cannot be used again, so each time gets its own.
    const canvas = document.createElement('canvas')
    canvas.className = 'size-full cursor-grab active:cursor-grabbing'
    canvas.setAttribute('role', 'img')
    canvas.setAttribute('aria-label', label)
    holder.current!.append(canvas)
    try {
      viewer.current = show(canvas, model, footprint, latest.current, isLarge)
      setHasBoard(true)
    } catch {
      setHasFailed(true)
    }
    return () => {
      viewer.current?.stop()
      viewer.current = null
      canvas.remove()
    }
  }, [model, footprint, label, isLarge])
  useEffect(() => {
    // Moving the model keeps the picture as the user has turned it.
    latest.current = placement
    viewer.current?.move(placement)
  }, [placement])
  return (
    <div className="relative size-full">
      <div ref={holder} className="size-full" />
      {hasFailed && (
        <div className="absolute inset-0 p-4">
          <Problem error={['This browser cannot show 3D graphics.']} />
        </div>
      )}
      {isLarge && !hasFailed && (
        <div className="absolute right-2 bottom-2 left-2 flex flex-wrap justify-end gap-1">
          {footprint && (
            <Button
              variant={hasBoard ? 'secondary' : 'outline'}
              size="sm"
              className="mr-auto pointer-coarse:h-10"
              aria-pressed={hasBoard}
              onClick={() => {
                viewer.current?.showBoard(!hasBoard)
                setHasBoard(!hasBoard)
              }}
            >
              Board
            </Button>
          )}
          {(Object.keys(SIDES) as Side[]).map((side) => (
            <Button key={side} variant="outline" size="sm" className="pointer-coarse:h-10" onClick={() => viewer.current?.look(side)}>
              {side}
            </Button>
          ))}
        </div>
      )}
    </div>
  )
}
