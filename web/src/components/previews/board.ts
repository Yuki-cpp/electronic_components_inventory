/** A piece of circuit board with the pads, holes and silkscreen of a footprint. */
import { BoxGeometry, CanvasTexture, Mesh, MeshStandardMaterial, SRGBColorSpace } from 'three'

import type { DrawingView } from '@/lib/types'

// In millimeters. Under a small part it is drawn thinner, because it would hide the part from most sides.
const THICKNESS = 1.6
export const MASK = '#1d6b3c'
const COLORS: Record<string, string> = { pad: '#d6b25e', through: '#d6b25e', back: '#d6b25e', hole: '#17211b', silk: '#f4f4f0' }
export const TOP = ['pad', 'through', 'hole', 'silk']
const BOTTOM = ['back', 'through', 'hole']
// Sharp enough for the smallest pads, and small enough for a phone.
const MOST_PIXELS = 2048

/** Without a background, only the metal and the print are there. */
export function paint(
  { shapes }: DrawingView,
  [left, top, width, height]: number[],
  styles: string[],
  isMirrored: boolean,
  background: string | null = MASK,
) {
  const canvas = document.createElement('canvas')
  const scale = Math.min(MOST_PIXELS / Math.max(width, height), 120)
  canvas.width = Math.max(1, Math.round(width * scale))
  canvas.height = Math.max(1, Math.round(height * scale))
  const context = canvas.getContext('2d')!
  if (background) {
    context.fillStyle = background
    context.fillRect(0, 0, canvas.width, canvas.height)
  }
  if (isMirrored) context.transform(-1, 0, 0, 1, canvas.width, 0)
  context.scale(scale, scale)
  context.translate(-left, -top)
  context.lineCap = context.lineJoin = 'round'
  for (const { style, d, width: line, fill } of shapes) {
    if (!styles.includes(style)) continue
    const path = new Path2D(d)
    context.fillStyle = context.strokeStyle = COLORS[style]
    if (fill !== 'none') context.fill(path)
    if (line) {
      context.lineWidth = line
      context.stroke(path)
    }
  }
  const texture = new CanvasTexture(canvas)
  texture.colorSpace = SRGBColorSpace
  texture.anisotropy = 8
  return texture
}

/** The top of the board is at zero, where KiCad puts the models. */
export function buildBoard(view: DrawingView) {
  const [x, y, width, height] = view.box
  const margin = Math.max(width, height) * 0.06
  const box = [x - margin, y - margin, width + 2 * margin, height + 2 * margin]
  const thickness = Math.min(THICKNESS, Math.max(width, height) * 0.12)
  const side = new MeshStandardMaterial({ color: MASK, roughness: 0.8 })
  const top = new MeshStandardMaterial({ map: paint(view, box, TOP, false), roughness: 0.6 })
  const bottom = new MeshStandardMaterial({ map: paint(view, box, BOTTOM, true), roughness: 0.6 })
  const board = new Mesh(new BoxGeometry(box[2], box[3], thickness), [side, side, side, side, top, bottom])
  // Footprints count downwards, models upwards.
  board.position.set(box[0] + box[2] / 2, -(box[1] + box[3] / 2), -thickness / 2)
  return {
    board,
    dispose: () => {
      board.geometry.dispose()
      for (const material of [side, top, bottom]) {
        material.map?.dispose()
        material.dispose()
      }
    },
  }
}
