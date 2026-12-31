/** Loading a part's 3D model, with the converter that only this needs. */
import { queryOptions } from '@tanstack/react-query'
import wasmUrl from 'occt-import-js/dist/occt-import-js.wasm?url'

import { requestFile } from './api'
import ModelWorker from './model.worker?worker'
import { KEEP, usedSource } from './preview-queries'
import type { Part } from './types'
import { askWorker } from './worker'

export interface Model {
  positions: Float32Array
  normals: Float32Array
  /** The triangles of each color. Without one, the file does not say. */
  groups: { color: number[] | null; index: Uint32Array }[]
}

export interface ModelRequest {
  program: ArrayBuffer
  step: ArrayBuffer
}

export type ModelReply = { model: Model; problem?: undefined } | { model?: undefined; problem: string }

const LONGEST = 60_000

async function loadProgram(signal: AbortSignal) {
  // The browser keeps it, because its name changes with its content.
  const reply = await fetch(wasmUrl, { signal })
  if (!reply.ok) throw new Error('The 3D viewer could not be loaded. Reload the page and try again.')
  return reply.arrayBuffer()
}

/** Converts in a worker, which ends when it is done, takes too long, or the user leaves. */
export async function convert(request: ModelRequest, signal: AbortSignal, longest = LONGEST) {
  const { model, problem } = await askWorker<ModelReply>(ModelWorker, request, {
    move: [request.program, request.step],
    signal,
    longest,
    broken: 'it could not be read. It may be damaged, or too large for this device.',
    slow: 'it takes too long to show.',
  })
  if (!model) throw new Error(problem)
  return model
}

export async function loadModel(id: string, source: string, filename: string, signal: AbortSignal) {
  const [program, reply] = await Promise.all([
    loadProgram(signal),
    requestFile('part/model', { query: { id, source }, signal }),
  ])
  const step = await reply.arrayBuffer()
  try {
    return await convert({ program, step }, signal)
  } catch (error) {
    if (signal.aborted) throw error
    throw new Error(`${filename}: ${(error as Error).message}`, { cause: error })
  }
}

export function modelQuery(part: Part) {
  const filename = part.cad.model ?? ''
  const source = usedSource(part)
  return queryOptions({
    queryKey: ['preview', part.id, 'model', source, filename],
    queryFn: ({ signal }) => loadModel(part.id, source, filename, signal),
    // Typed arrays need no comparing.
    structuralSharing: false,
    ...KEEP,
  })
}
