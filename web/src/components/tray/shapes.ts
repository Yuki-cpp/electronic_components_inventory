/** Draws a part from the name of its package, for parts without a 3D model. Sizes are in millimeters, and it stands on zero. */
import { CanvasTexture, CapsuleGeometry, CylinderGeometry, Group, Mesh, MeshStandardMaterial, PlaneGeometry, SRGBColorSpace, type BufferGeometry } from 'three'
import { RoundedBoxGeometry } from 'three/examples/jsm/geometries/RoundedBoxGeometry.js'

import type { Package, Size } from '@/lib/tray'

const METAL = '#c9ccd1'
const BLACK = '#26282c'
const LED_COLORS: Record<string, string> = {
  red: '#ef4444',
  orange: '#f97316',
  amber: '#f59e0b',
  yellow: '#fde047',
  green: '#22c55e',
  blue: '#3b82f6',
  white: '#f8fafc',
  'warm white': '#fef3c7',
  rgb: '#f1f5f9',
  infrared: '#312e4b',
}

type Point = [x: number, y: number, z: number]

class Builder {
  group = new Group()

  add(geometry: BufferGeometry, color: string, [x, y, z]: Point, look: { opacity?: number; metal?: boolean } = {}) {
    const material = new MeshStandardMaterial({ color, roughness: look.metal ? 0.35 : 0.65, metalness: look.metal ? 0.3 : 0 })
    if (look.opacity) Object.assign(material, { transparent: true, opacity: look.opacity })
    const mesh = new Mesh(geometry, material)
    mesh.position.set(x, y, z)
    this.group.add(mesh)
    return mesh
  }

  /** A box around a point of the board, from one height to another. */
  box(size: Size, color: string, [x, y, z]: Point = [0, 0, 0], look = {}) {
    const [width, depth, height] = size.map((value) => Math.max(value, 0.02))
    return this.add(new RoundedBoxGeometry(width, depth, height, 1, Math.min(width, depth, height) * 0.08), color, [x, y, z + height / 2], look)
  }

  leg(size: Size, at: Point) {
    this.box(size, METAL, at, { metal: true })
  }

  /** Prints on top of a body, as the makers do. */
  print(text: string, width: number, depth: number, height: number, hasDot = true, ink = '#c3c8d0') {
    if (Math.min(width, depth) < 1.2) return
    const canvas = document.createElement('canvas')
    const scale = 256 / Math.max(width, depth)
    canvas.width = width * scale
    canvas.height = depth * scale
    const context = canvas.getContext('2d')!
    context.fillStyle = ink
    if (hasDot) {
      const radius = Math.min(canvas.width, canvas.height) * 0.06
      context.beginPath()
      context.arc(radius * 2.2, radius * 2.2, radius, 0, 7)
      context.fill()
    }
    // Along the longer side.
    const isTall = canvas.height > canvas.width * 1.2
    const [long, short] = isTall ? [canvas.height, canvas.width] : [canvas.width, canvas.height]
    context.translate(canvas.width / 2, canvas.height / 2)
    if (isTall) context.rotate(-Math.PI / 2)
    context.textAlign = 'center'
    context.textBaseline = 'middle'
    context.font = `600 100px sans-serif`
    const size = Math.min(short * 0.32, (100 * long * 0.82) / (context.measureText(text).width || 1))
    context.font = `600 ${size}px sans-serif`
    context.fillText(text, 0, 0)
    const texture = new CanvasTexture(canvas)
    texture.colorSpace = SRGBColorSpace
    texture.anisotropy = 8
    const material = new MeshStandardMaterial({ map: texture, transparent: true, roughness: 0.7 })
    const mesh = new Mesh(new PlaneGeometry(width, depth), material)
    mesh.position.z = height + 0.015
    this.group.add(mesh)
  }
}

interface Labels {
  name: string
  color?: string | null
}

export function buildPackage({ look, pins, ...size }: Package, { name, color }: Labels) {
  const { width, depth, height } = size
  const builder = new Builder()
  const whole: Size = [width, depth, height]
  if (['chip', 'capacitor', 'inductor', 'chip-led'].includes(look)) {
    const end = width * 0.2
    const body = { chip: '#1f2124', capacitor: '#b08a5e', inductor: '#5b6069', 'chip-led': '#f3f1ea' }[look]!
    const [inner, slim]: [Size, number] = [[width - end, depth * 0.96, height * 0.96], look === 'chip-led' ? 0.35 : 1]
    builder.box([inner[0], inner[1], inner[2] * slim], body)
    for (const side of [-1, 1]) builder.leg([end, depth, height * slim], [(side * (width - end)) / 2, 0, 0])
    if (look === 'chip-led') builder.box([width * 0.62, depth * 0.94, height * 0.65], ledColor(color), [0, 0, height * 0.35], { opacity: 0.85 })
  } else if (look === 'round-led') {
    const radius = (width - 0.9) / 2
    const lens = ledColor(color)
    upright(builder.add(new CylinderGeometry(width / 2, width / 2, 1, 32), lens, [0, 0, 1.5], { opacity: 0.9 }))
    const dome = builder.add(new CapsuleGeometry(radius, height - 1 - 2 * radius, 12, 32), lens, [0, 0, 1 + (height - 1) / 2], { opacity: 0.85 })
    upright(dome)
    for (const side of [-1, 1]) builder.leg([0.5, 0.5, 1], [side * 1.27, 0, 0])
  } else if (look === 'quad' || look === 'leadless') {
    const isFlat = look === 'leadless'
    const reach = isFlat ? 0 : Math.min(1, width * 0.12)
    const body: Size = [width - 2 * reach, depth - 2 * reach, height - (isFlat ? 0.02 : 0.1)]
    builder.box(body, BLACK, [0, 0, isFlat ? 0.02 : 0.1])
    const perSide = Math.floor(pins / 4)
    const pitch = (Math.min(body[0], body[1]) * 0.82) / Math.max(1, perSide - 1)
    for (let index = 0; index < perSide; index += 1) {
      const along = (index - (perSide - 1) / 2) * pitch
      for (const side of [-1, 1]) {
        const long = isFlat ? 0.4 : reach + 0.1
        const [x, y] = [(side * (width - long)) / 2, (side * (depth - long)) / 2]
        const thick = isFlat ? 0.2 : 0.15
        builder.leg([long + (isFlat ? 0.04 : 0), pitch * 0.45, thick], [x, along, 0])
        builder.leg([pitch * 0.45, long + (isFlat ? 0.04 : 0), thick], [along, y, 0])
        if (!isFlat) {
          builder.leg([0.15, pitch * 0.45, height * 0.5], [side * (body[0] / 2 + 0.12), along, 0])
          builder.leg([pitch * 0.45, 0.15, height * 0.5], [along, side * (body[1] / 2 + 0.12), 0])
        }
      }
    }
    builder.print(name, body[0], body[1], height)
  } else if (['gullwing', 'gullwing-long', 'dip', 'tab'].includes(look)) {
    twoRows(builder, look, pins, whole, name)
  } else if (look === 'diode') {
    const body: Size = [width * 0.76, depth, height - 0.05]
    builder.box(body, BLACK, [0, 0, 0.05])
    builder.box([body[0] * 0.14, depth * 1.005, height - 0.04], '#b9bdc4', [-body[0] * 0.36, 0, 0.05])
    for (const side of [-1, 1]) builder.leg([width * 0.2, depth * 0.55, height * 0.25], [side * width * 0.4, 0, 0])
  } else if (look === 'axial') {
    const long = width - 2.6
    const lying = (radius: number, length: number, tint: string, x: number, metal = false) => {
      const rod = builder.add(new CylinderGeometry(radius, radius, length, 24), tint, [x, 0, depth / 2], { metal })
      rod.rotation.z = Math.PI / 2
    }
    lying(depth / 2, long, depth < 2.2 ? '#c2763a' : BLACK, 0)
    lying(depth / 2 + 0.01, long * 0.12, depth < 2.2 ? '#1b1b1b' : '#c9ccd1', -long * 0.34)
    lying(0.35, width, METAL, 0, true)
    for (const side of [-1, 1]) builder.leg([0.7, 0.7, depth / 2], [side * (width / 2 - 0.35), 0, 0])
  } else if (look === 'to92') {
    const body = builder.add(new CylinderGeometry(width / 2, width / 2, height - 2, 24, 1, false, -Math.PI * 0.7, Math.PI * 1.4), BLACK, [0, 0, 2 + (height - 2) / 2])
    upright(body)
    builder.box([width * 0.8, depth * 0.62, height - 2.02], BLACK, [0, 0, 2])
    for (const x of [-1.27, 0, 1.27]) builder.leg([0.45, 0.45, 2.1], [x, 0, 0])
  } else if (look === 'to220') {
    builder.box([width, depth * 0.95, height * 0.48], BLACK, [0, 0, height * 0.18])
    builder.leg([width, depth * 0.28, height * 0.8], [0, depth * 0.35, height * 0.2])
    for (const side of [-1, 0, 1]) builder.leg([0.9, 0.5, height * 0.2], [side * width * 0.25, 0, 0])
  } else if (look === 'module') {
    builder.box([width, depth, 0.8], '#1c1d20')
    builder.leg([width * 0.88, depth * 0.68, height - 0.8], [0, -depth * 0.11, 0.8])
    // The antenna.
    for (const side of [-1, 0, 1]) builder.box([width * 0.07, depth * 0.15, 0.03], '#d6b25e', [side * width * 0.25, depth * 0.38, 0.8])
    builder.print(name, width * 0.86, depth * 0.66, height, false, '#3f444d')
    builder.group.children.at(-1)!.position.y = -depth * 0.11
  } else {
    builder.box(whole, '#454b57')
    builder.print(name, width, depth, height, false)
  }
  return builder.group
}

const ledColor = (color?: string | null) => LED_COLORS[color?.toLowerCase() ?? ''] ?? '#fca5a5'

/** Cylinders lie along Y. */
function upright(mesh: Mesh) {
  mesh.rotation.x = Math.PI / 2
}

/** Packages with legs at the left and right, or with a large tab at one side. */
function twoRows(builder: Builder, look: string, pins: number, [width, depth, height]: Size, name: string) {
  if (look === 'tab') {
    // The tab is at the far side.
    const body: Size = [width, depth * 0.55, height - 0.05]
    builder.box(body, BLACK, [0, 0, 0.05])
    builder.leg([width * 0.5, depth * 0.24, height * 0.15], [0, depth * 0.38, 0])
    for (const side of [-1, 0, 1]) builder.leg([width * 0.11, depth * 0.24, height * 0.15], [side * width * 0.35, -depth * 0.38, 0])
    builder.print(name, body[0], body[1], height, false)
    return
  }
  const isHole = look === 'dip'
  const reach = isHole ? 0.6 : width * (look === 'gullwing' ? 0.25 : 0.16)
  const lift = isHole ? 0.8 : 0.1
  const body: Size = [width - 2 * reach, depth, height - lift]
  builder.box(body, BLACK, [0, 0, lift])
  const right = Math.floor(pins / 2)
  // Of three or five legs, the side with fewer has them where the others would be.
  for (const [side, rows] of [
    [-1, pins === 3 ? 2 : pins - right],
    [1, right],
  ]) {
    const most = Math.max(2, pins - right)
    const pitch = isHole ? 2.54 : (depth * 0.78) / (most - 1)
    const wide = Math.min(pitch * 0.45, isHole ? 0.5 : 0.45)
    for (let index = 0; index < rows; index += 1) {
      const y = (rows === 1 ? 0 : index - (rows - 1) / 2) * pitch * (pins === 5 && rows === 2 ? 2 : 1)
      if (isHole) {
        builder.leg([0.3, wide, height * 0.6], [side * (width / 2 - 0.15), y, 0])
        builder.leg([reach, wide * 2, 0.3], [side * (width / 2 - reach / 2), y, height * 0.5])
      } else {
        builder.leg([reach * 0.7, wide, 0.15], [side * (width / 2 - reach * 0.35), y, 0])
        builder.leg([0.15, wide, height * 0.5], [side * (width / 2 - reach * 0.6), y, 0])
        builder.leg([reach * 0.5, wide, 0.15], [side * (width / 2 - reach * 0.8), y, height * 0.45])
      }
    }
  }
  builder.print(name, body[0], body[1], height)
}

/** A plain block, for a part of which only the size is known. Without even that, it is see-through. */
export function buildBlock(size: Size, name: string, isKnown: boolean) {
  const builder = new Builder()
  builder.box(size, isKnown ? '#454b57' : '#7c8aa5', [0, 0, 0], isKnown ? {} : { opacity: 0.45 })
  builder.print(isKnown ? name : '?', size[0], size[1], size[2], false)
  return builder.group
}
