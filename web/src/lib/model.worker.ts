/**
 * Turns a STEP file into triangles. It runs beside the page, so a large or broken file cannot freeze the page, and the
 * page can stop it. The app lets it contact nothing, because the files come from outside.
 */
import openCascade, { type StepResult } from 'occt-import-js'

import type { ModelReply, ModelRequest } from './model'

const MAX_TRIANGLES = 1_500_000

/** One list of corners for the whole model, and the triangles of each color. */
export function join({ success, meshes }: StepResult): ModelReply {
  if (!success || !meshes?.length) return { problem: 'it is damaged, or not a STEP file.' }
  const corners = meshes.reduce((sum, mesh) => sum + mesh.attributes.position.array.length, 0)
  const indexes = meshes.reduce((sum, mesh) => sum + mesh.index.array.length, 0)
  if (!indexes) return { problem: 'it holds no solid shapes.' }
  if (indexes / 3 > MAX_TRIANGLES) return { problem: 'it has too many details for a preview.' }
  const positions = new Float32Array(corners)
  const normals = new Float32Array(corners)
  const byColor = new Map<string, { color: number[] | null; index: number[] }>()
  let offset = 0
  for (const mesh of meshes) {
    positions.set(mesh.attributes.position.array, offset)
    if (mesh.attributes.normal) normals.set(mesh.attributes.normal.array, offset)
    const first = offset / 3
    const faces = mesh.brep_faces.length ? mesh.brep_faces : [{ first: 0, last: mesh.index.array.length / 3 - 1, color: null }]
    for (const face of faces) {
      const color = face.color ?? mesh.color ?? null
      const key = String(color)
      let group = byColor.get(key)
      if (!group) byColor.set(key, (group = { color, index: [] }))
      for (let place = face.first * 3; place < (face.last + 1) * 3; place++) group.index.push(first + mesh.index.array[place])
    }
    offset += mesh.attributes.position.array.length
  }
  const groups = [...byColor.values()].map(({ color, index }) => ({ color, index: new Uint32Array(index) }))
  return { model: { positions, normals, groups } }
}

async function convert({ program, step }: ModelRequest) {
  const library = await openCascade({ wasmBinary: program, print: () => {}, printErr: () => {} })
  return join(
    library.ReadStepFile(new Uint8Array(step), {
      linearUnit: 'millimeter',
      linearDeflectionType: 'bounding_box_ratio',
      linearDeflection: 0.001,
      angularDeflection: 0.5,
    }),
  )
}

self.onmessage = async ({ data }: MessageEvent<ModelRequest>) => {
  let reply: ModelReply
  try {
    reply = await convert(data)
  } catch {
    reply = { problem: 'it could not be read. It may be damaged, or too large for this device.' }
  }
  const { model } = reply
  const moved = model ? [model.positions.buffer, model.normals.buffer, ...model.groups.map(({ index }) => index.buffer)] : []
  self.postMessage(reply, { transfer: moved })
}
