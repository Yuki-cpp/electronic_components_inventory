/** The board, the tray in front of it and the pieces that can be dragged between them. It only draws when something changes. */
import {
  AmbientLight,
  BoxGeometry,
  CanvasTexture,
  DirectionalLight,
  DoubleSide,
  ExtrudeGeometry,
  Group,
  HemisphereLight,
  InstancedMesh,
  MathUtils,
  Matrix4,
  Mesh,
  MeshBasicMaterial,
  MeshStandardMaterial,
  PCFSoftShadowMap,
  PerspectiveCamera,
  Plane,
  PlaneGeometry,
  Raycaster,
  Scene,
  Shape,
  SRGBColorSpace,
  Vector2,
  Vector3,
  WebGLRenderer,
  type Material,
  type Object3D,
} from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'

import { MASK } from '@/components/previews/board'
import type { Board, Place, Size, Tray } from '@/lib/tray'

const THICKNESS = 1.6
export const VIEWS = {
  '3D': [-0.25, -1, 1.15],
  Top: [0, -0.0001, 1],
  Side: [0, -1, 0.12],
} as const
export type View = keyof typeof VIEWS
export type Mark = 'selected' | 'overlapping' | 'over-edge' | null
const MARKS: Record<string, string> = { selected: '#3b82f6', overlapping: '#ef4444', 'over-edge': '#f59e0b' }

export interface ShownPiece {
  key: string
  part: string
  place: Place
  isPlaced: boolean
  marks: Mark[]
}

/** What a part looks like. The pads only show on the board. */
export interface Look {
  size: Size
  solid: Object3D
  pads: Object3D | null
}

export interface Handlers {
  onSelect: (key: string | null) => void
  /** While a piece is dragged, with the point where its middle is. */
  onDrag: (key: string, x: number, y: number) => void
  /** Where it was let go. The page may not have shown the last drag yet, so it must not go by that. */
  onDrop: (key: string, x: number, y: number) => void
}

interface Entry {
  group: Group
  look: Look
  pads: Object3D | null
  marks: Mesh[]
}

/** Gives back what an object holds on the graphics card. */
export function discard(object: Object3D) {
  object.traverse((child) => {
    if (!(child instanceof Mesh)) return
    child.geometry.dispose()
    for (const material of [child.material].flat() as (Material & { map?: CanvasTexture | null })[]) {
      material.map?.dispose()
      material.dispose()
    }
    if (child instanceof InstancedMesh) child.dispose()
  })
}

function paintCanvas(width: number, height: number, most: number, draw: (context: CanvasRenderingContext2D) => void) {
  const canvas = document.createElement('canvas')
  const scale = Math.min(most, 4096 / Math.max(width, height))
  canvas.width = Math.max(1, Math.round(width * scale))
  canvas.height = Math.max(1, Math.round(height * scale))
  const context = canvas.getContext('2d')!
  context.scale(scale, scale)
  draw(context)
  const texture = new CanvasTexture(canvas)
  texture.colorSpace = SRGBColorSpace
  texture.anisotropy = 8
  return texture
}

/** The board, with a line for each centimeter and a ruler along two of its edges. */
function buildBoard({ shape: form, width, height }: Board) {
  const shape = new Shape()
  if (form === 'round') shape.absarc(0, 0, width / 2, 0, Math.PI * 2)
  else {
    const [x, y, r] = [width / 2, height / 2, Math.min(2, width / 8, height / 8)]
    shape.moveTo(-x + r, -y).lineTo(x - r, -y).absarc(x - r, -y + r, r, -Math.PI / 2, 0)
    shape.lineTo(x, y - r).absarc(x - r, y - r, r, 0, Math.PI / 2)
    shape.lineTo(-x + r, y).absarc(-x + r, y - r, r, Math.PI / 2, Math.PI)
    shape.lineTo(-x, -y + r).absarc(-x + r, -y + r, r, Math.PI, Math.PI * 1.5)
  }
  const texture = paintCanvas(width, height, 20, (context) => {
    context.fillStyle = MASK
    context.fillRect(0, 0, width, height)
    const line = (x1: number, y1: number, x2: number, y2: number, thick: number, color: string) => {
      context.strokeStyle = color
      context.lineWidth = thick
      context.beginPath()
      context.moveTo(x1, y1)
      context.lineTo(x2, y2)
      context.stroke()
    }
    const thin = Math.max(0.08, Math.max(width, height) / 1500)
    for (let x = 10; x < width; x += 10) line(x, 0, x, height, thin, 'rgb(255 255 255 / 0.13)')
    for (let y = 10; y < height; y += 10) line(0, height - y, width, height - y, thin, 'rgb(255 255 255 / 0.13)')
    if (form === 'rectangle') {
      const silk = 'rgb(244 244 240 / 0.75)'
      const step = Math.max(width, height) > 300 ? 10 : 1
      const long = Math.max(1, Math.max(width, height) / 90)
      for (let at = step; at < width; at += step) line(at, height, at, height - long * (at % 10 ? 0.5 : 1), thin, silk)
      for (let at = step; at < height; at += step) line(0, height - at, long * (at % 10 ? 0.5 : 1), height - at, thin, silk)
    }
  })
  // The places in the picture come in millimeters from the middle.
  texture.repeat.set(1 / width, 1 / height)
  texture.offset.set(0.5, 0.5)
  const top = new MeshStandardMaterial({ map: texture, roughness: 0.55 })
  const side = new MeshStandardMaterial({ color: '#c9b27a', roughness: 0.8 })
  const board = new Mesh(new ExtrudeGeometry(shape, { depth: THICKNESS, bevelEnabled: false, curveSegments: 48 }), [top, side])
  board.position.z = -THICKNESS
  board.receiveShadow = true
  board.castShadow = true
  return board
}

function buildTray(tray: Tray, names: Record<string, string>) {
  const group = new Group()
  const { x, y, width, depth, label, compartments } = tray
  const texture = paintCanvas(width, depth, 24, (context) => {
    context.fillStyle = '#2b2f38'
    context.fillRect(0, 0, width, depth)
    context.textBaseline = 'middle'
    for (const own of compartments) {
      const [left, top] = [own.x - x, y + depth - own.y - own.depth]
      context.fillStyle = '#3a404c'
      context.fillRect(left, top, own.width, own.depth)
      context.fillStyle = '#d5dbe7'
      let size = label * 0.62
      context.font = `600 ${size}px sans-serif`
      const wide = context.measureText(names[own.part]).width
      const room = own.width - label * 0.2
      if (wide > room) size = Math.max(size * 0.6, (size * room) / wide)
      context.font = `600 ${size}px sans-serif`
      let text = names[own.part]
      while (text.length > 1 && context.measureText(text).width > room) text = `${text.replace(/…$/, '').slice(0, -1)}…`
      context.fillText(text, left + label * 0.1, top + own.depth + label * 0.55)
    }
  })
  const floor = new Mesh(new PlaneGeometry(width, depth), new MeshStandardMaterial({ map: texture, roughness: 0.9 }))
  floor.position.set(x + width / 2, y + depth / 2, 0)
  floor.receiveShadow = true
  const base = new Mesh(new BoxGeometry(width, depth, 2), new MeshStandardMaterial({ color: '#22252c', roughness: 0.9 }))
  base.position.set(x + width / 2, y + depth / 2, -1.01)
  // A low wall around each compartment.
  const thick = label * 0.16
  const high = Math.min(1.2, label * 0.4)
  const walls = compartments.flatMap((own) => [
    [own.x + own.width / 2, own.y, own.width + thick, thick],
    [own.x + own.width / 2, own.y + own.depth, own.width + thick, thick],
    [own.x, own.y + own.depth / 2, thick, own.depth],
    [own.x + own.width, own.y + own.depth / 2, thick, own.depth],
  ])
  const rims = new InstancedMesh(new BoxGeometry(1, 1, 1), new MeshStandardMaterial({ color: '#4a5160', roughness: 0.7 }), walls.length)
  walls.forEach(([left, front, across, along], index) =>
    rims.setMatrixAt(index, new Matrix4().makeScale(across, along, high).setPosition(left, front, high / 2)),
  )
  rims.castShadow = rims.receiveShadow = true
  group.add(floor, base, rims)
  return group
}

export class TrayScene {
  private renderer: WebGLRenderer
  private scene = new Scene()
  private camera = new PerspectiveCamera(30, 1, 1, 5000)
  private controls: OrbitControls
  private light = new DirectionalLight(0xffffff, 2.4)
  private entries = new Map<string, Entry>()
  private looks = new Map<string, Look>()
  private board: Mesh | null = null
  private tray: Group | null = null
  private bounds = { x: 10, top: 10, bottom: -10 }
  private view: View = '3D'
  private isTurned = false
  private drag: { key: string; pointer: number; dx: number; dy: number; from: Vector2; isMoving: boolean; at: Vector2 } | null = null
  private selected: string | null = null
  private observer: ResizeObserver
  private frame = 0
  private ray = new Raycaster()
  private canvas: HTMLCanvasElement
  private handlers: Handlers

  constructor(canvas: HTMLCanvasElement, handlers: Handlers) {
    this.canvas = canvas
    this.handlers = handlers
    this.renderer = new WebGLRenderer({ canvas, antialias: true, alpha: true })
    this.renderer.shadowMap.enabled = true
    this.renderer.shadowMap.type = PCFSoftShadowMap
    this.camera.up.set(0, 0, 1)
    this.light.castShadow = true
    this.light.shadow.mapSize.set(2048, 2048)
    this.light.shadow.radius = 3
    this.scene.add(this.light, this.light.target, new AmbientLight(0xffffff, 0.8), new HemisphereLight(0xffffff, 0x8890a0, 1.1))
    // Before the controls listen, so that a drag of a piece does not turn the picture too.
    canvas.addEventListener('pointerdown', this.onDown)
    canvas.addEventListener('pointermove', this.onMove)
    canvas.addEventListener('pointerup', this.onUp)
    canvas.addEventListener('pointercancel', this.onUp)
    this.controls = new OrbitControls(this.camera, canvas)
    this.controls.zoomToCursor = true
    // Never from below, where there is nothing to see.
    this.controls.maxPolarAngle = Math.PI * 0.49
    this.controls.addEventListener('change', this.redraw)
    this.controls.addEventListener('start', () => (this.isTurned = true))
    this.observer = new ResizeObserver(this.resize)
    this.observer.observe(canvas)
    this.resize()
  }

  setBoard(board: Board) {
    this.board = this.swap(this.board, buildBoard(board))
    this.bounds.x = board.width / 2
    this.bounds.top = board.height / 2
    this.fit()
  }

  setTray(tray: Tray, names: Record<string, string>) {
    this.tray = this.swap(this.tray, buildTray(tray, names))
    this.bounds.x = Math.max(this.bounds.x, tray.width / 2)
    this.bounds.bottom = tray.y
    this.fit()
  }

  /** Puts an object in the place of an old one, and returns it. */
  private swap<Kind extends Object3D>(old: Object3D | null, object: Kind) {
    if (old) {
      this.scene.remove(old)
      discard(old)
    }
    this.scene.add(object)
    return object
  }

  /** Shows the pieces. The looks stay the same objects as long as nothing about them changes. */
  setPieces(pieces: ShownPiece[], looks: Map<string, Look>, selected: string | null) {
    const gone = new Set(this.entries.keys())
    this.selected = selected
    for (const { key, part, place, isPlaced, marks } of pieces) {
      gone.delete(key)
      const look = looks.get(part)!
      let entry = this.entries.get(key)
      if (entry?.look !== look) {
        if (entry) this.remove(key)
        entry = this.add(key, look)
      }
      const [x, y, turn] = place
      const isLifted = this.drag?.key === key && this.drag.isMoving
      entry!.group.position.set(x, y, isLifted ? 1 : 0)
      entry!.group.rotation.z = MathUtils.degToRad(turn)
      if (entry!.pads) entry!.pads.visible = isPlaced
      for (const mark of entry!.marks) mark.visible = marks.includes(mark.name as Mark)
    }
    gone.forEach((key) => this.remove(key))
    for (const [part, look] of this.looks) {
      if (looks.get(part) === look) continue
      discard(look.solid)
      if (look.pads) discard(look.pads)
    }
    this.looks = new Map(looks)
    this.redraw()
  }

  private add(key: string, look: Look) {
    const group = new Group()
    const solid = look.solid.clone()
    solid.traverse((child) => {
      child.castShadow = child.receiveShadow = true
    })
    const pads = look.pads?.clone() ?? null
    if (pads) group.add(pads)
    const [width, depth, height] = look.size
    const marks = Object.entries(MARKS).map(([name, color], index) => {
      // A little larger than the piece, or it would hide them. The one of the chosen piece shows around the others.
      const wider = (name === 'selected' ? 1.6 : 0.8) + Math.max(width, depth) * 0.04
      const material = new MeshBasicMaterial({ color, transparent: true, opacity: 0.55, depthWrite: false, side: DoubleSide })
      const mark = new Mesh(new PlaneGeometry(width + wider, depth + wider), material)
      mark.position.z = 0.03 + index * 0.02
      mark.name = name
      return mark
    })
    const hit = new Mesh(new BoxGeometry(width, depth, height), new MeshBasicMaterial())
    hit.material.visible = false
    hit.position.z = height / 2
    hit.name = 'hit'
    group.add(solid, hit, ...marks)
    group.name = key
    this.scene.add(group)
    const entry = { group, look, pads, marks }
    this.entries.set(key, entry)
    return entry
  }

  private remove(key: string) {
    const { group, marks } = this.entries.get(key)!
    this.scene.remove(group)
    // The rest belongs to the look, which other pieces may still use.
    for (const mesh of [...marks, group.getObjectByName('hit') as Mesh]) discard(mesh)
    this.entries.delete(key)
  }

  look(view: View) {
    this.view = view
    this.isTurned = false
    this.fit()
  }

  /** Shows everything, unless the user has turned the picture. */
  private fit() {
    const { x, top, bottom } = this.bounds
    const reach = Math.max(x, (top - bottom) / 2)
    this.light.position.set(-reach * 0.7, (top + bottom) / 2 + reach * 0.5, reach * 2)
    this.light.target.position.set(0, (top + bottom) / 2, 0)
    const { camera } = this.light.shadow
    camera.left = camera.bottom = -reach * 1.5
    camera.right = camera.top = reach * 1.5
    camera.near = reach * 0.5
    camera.far = reach * 4
    camera.updateProjectionMatrix()
    this.light.shadow.normalBias = reach / 2500
    if (!this.isTurned) {
      const target = new Vector3(0, (top + bottom) / 2, 0)
      const away = new Vector3(...VIEWS[this.view]).normalize()
      const right = new Vector3(0, 0, 1).cross(away).normalize()
      const up = away.clone().cross(right)
      const slope = Math.tan(MathUtils.degToRad(this.camera.fov / 2))
      const corners = [x, -x].flatMap((side) => [new Vector3(side, top, 0), new Vector3(side, bottom, 0)])
      let distance = reach * 6
      // What is close looks larger, so the middle of the picture is not that of the tray. A few steps find it.
      for (let step = 0; step < 12; step += 1) {
        const seen = corners.map((corner) => {
          const from = corner.clone().sub(target)
          const depth = distance - from.dot(away)
          return [from.dot(right) / depth / slope / this.camera.aspect, from.dot(up) / depth / slope]
        })
        const [[left, wide], [low, high]] = [0, 1].map((axis) => {
          const values = seen.map((at) => at[axis])
          return [Math.min(...values), Math.max(...values)]
        })
        target.addScaledVector(right, ((left + wide) / 2) * distance * slope * this.camera.aspect)
        target.addScaledVector(up, ((low + high) / 2) * distance * slope)
        distance = Math.max(distance * Math.max((wide - left) / 2, (high - low) / 2) * 1.08, reach * 1.5)
      }
      this.controls.target.copy(target)
      this.controls.minDistance = Math.min(8, distance)
      this.controls.maxDistance = distance * 4
      this.camera.position.copy(away).multiplyScalar(distance).add(target)
      this.camera.near = Math.max(0.5, distance / 200)
      this.camera.far = distance * 10
      this.camera.updateProjectionMatrix()
      this.controls.update()
    }
    this.redraw()
  }

  private resize = () => {
    const { clientWidth: width, clientHeight: height } = this.canvas
    if (!width || !height) return
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2))
    this.renderer.setSize(width, height, false)
    this.camera.aspect = width / height
    this.camera.updateProjectionMatrix()
    this.fit()
  }

  private redraw = () => {
    // Several changes at once are one picture.
    this.frame ||= requestAnimationFrame(() => {
      this.frame = 0
      this.renderer.render(this.scene, this.camera)
      const at = this.selected && this.entries.get(this.selected)
      // Where the chosen piece is in the picture, for the browser tests.
      this.canvas.dataset.selectedAt = at ? this.onScreen(at.group).toArray().map(Math.round).join() : ''
    })
  }

  private onScreen(object: Object3D) {
    const { x, y } = object.position.clone().project(this.camera)
    return new Vector2(((x + 1) / 2) * this.canvas.clientWidth, ((1 - y) / 2) * this.canvas.clientHeight)
  }

  private aim(event: PointerEvent) {
    const { left, top, width, height } = this.canvas.getBoundingClientRect()
    const at = new Vector2(event.clientX - left, event.clientY - top)
    this.ray.setFromCamera(new Vector2((at.x / width) * 2 - 1, 1 - (at.y / height) * 2), this.camera)
    return at
  }

  /** The point of the board or tray under the pointer. */
  private ground() {
    return this.ray.ray.intersectPlane(new Plane(new Vector3(0, 0, 1), 0), new Vector3())
  }

  /** The piece under the pointer, or a small one just beside it. */
  private pick(event: PointerEvent) {
    const at = this.aim(event)
    const hits = [...this.entries.values()].map(({ group }) => group.getObjectByName('hit')!)
    const hit = this.ray.intersectObjects(hits, false)[0]
    if (hit) return hit.object.parent!.name
    let [closest, distance]: [string | null, number] = [null, event.pointerType === 'mouse' ? 8 : 20]
    for (const [key, { group }] of this.entries) {
      const away = this.onScreen(group).distanceTo(at)
      if (away < distance) [closest, distance] = [key, away]
    }
    return closest
  }

  private onDown = (event: PointerEvent) => {
    if (this.drag || !event.isPrimary || event.button !== 0) return
    const key = this.pick(event)
    const from = new Vector2(event.clientX, event.clientY)
    const ground = this.ground()
    if (key && ground) {
      const { x, y } = this.entries.get(key)!.group.position
      this.drag = { key, pointer: event.pointerId, dx: x - ground.x, dy: y - ground.y, from, isMoving: false, at: new Vector2(x, y) }
      this.controls.enabled = false
      this.canvas.setPointerCapture(event.pointerId)
      this.handlers.onSelect(key)
    } else {
      // A click beside the pieces, unless it becomes a turn.
      const isClick = (up: PointerEvent) => {
        if (from.distanceTo(new Vector2(up.clientX, up.clientY)) < 4) this.handlers.onSelect(null)
      }
      this.canvas.addEventListener('pointerup', isClick, { once: true })
    }
  }

  private onMove = (event: PointerEvent) => {
    if (!this.drag) {
      if (event.pointerType === 'mouse' && !event.buttons) this.canvas.style.cursor = this.pick(event) ? 'grab' : ''
      return
    }
    if (event.pointerId !== this.drag.pointer) return
    // A tap that shakes a little does not move anything.
    if (!this.drag.isMoving && this.drag.from.distanceTo(new Vector2(event.clientX, event.clientY)) < 4) return
    this.drag.isMoving = true
    this.canvas.style.cursor = 'grabbing'
    this.aim(event)
    const ground = this.ground()
    if (!ground) return
    this.drag.at.set(ground.x + this.drag.dx, ground.y + this.drag.dy)
    this.handlers.onDrag(this.drag.key, this.drag.at.x, this.drag.at.y)
  }

  private onUp = (event: PointerEvent) => {
    if (this.drag?.pointer !== event.pointerId) return
    const { key, isMoving, at } = this.drag
    this.drag = null
    this.controls.enabled = true
    this.canvas.style.cursor = ''
    if (isMoving) this.handlers.onDrop(key, at.x, at.y)
  }

  stop() {
    cancelAnimationFrame(this.frame)
    this.observer.disconnect()
    this.controls.dispose()
    for (const key of this.entries.keys()) this.remove(key)
    for (const { solid, pads } of this.looks.values()) {
      discard(solid)
      if (pads) discard(pads)
    }
    if (this.board) discard(this.board)
    if (this.tray) discard(this.tray)
    this.light.dispose()
    this.renderer.dispose()
    // Browsers only allow a few of these at a time.
    this.renderer.forceContextLoss()
  }
}
