/** Loading a part's 3D model, with the converter that only this needs. */
import wasmUrl from 'occt-import-js/dist/occt-import-js.wasm?url'

import { requestFile } from './api'
import ModelWorker from './model.worker?worker'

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

/** Converts in a worker, which ends with the reply, when it takes too long, and when the user leaves. */
export function convert(request: ModelRequest, signal: AbortSignal, longest = LONGEST) {
  return new Promise<Model>((resolve, reject) => {
    const worker = new ModelWorker()
    const end = (finish: () => void) => {
      clearTimeout(timer)
      signal.removeEventListener('abort', stop)
      worker.terminate()
      finish()
    }
    const fail = (text: string) => end(() => reject(new Error(text)))
    const stop = () => end(() => reject(new DOMException('Stopped', 'AbortError')))
    const timer = setTimeout(() => fail('it takes too long to show.'), longest)
    signal.addEventListener('abort', stop)
    if (signal.aborted) return stop()
    worker.onmessage = ({ data }: MessageEvent<ModelReply>) =>
      data.model ? end(() => resolve(data.model)) : fail(data.problem)
    worker.onerror = (event) => {
      event.preventDefault()
      fail('it could not be read. It may be damaged, or too large for this device.')
    }
    worker.postMessage(request, [request.program, request.step])
  })
}

export async function loadModel(id: string, filename: string, signal: AbortSignal) {
  const [program, reply] = await Promise.all([loadProgram(signal), requestFile('part/model', { query: { id }, signal })])
  const step = await reply.arrayBuffer()
  try {
    const model = await convert({ program, step }, signal)
    return { ...model, standsOnY: reply.headers.get('X-Stands-On-Y') === 'yes' }
  } catch (error) {
    if (signal.aborted) throw error
    throw new Error(`${filename}: ${(error as Error).message}`, { cause: error })
  }
}

export type LoadedModel = Awaited<ReturnType<typeof loadModel>>
