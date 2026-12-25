import { afterEach, describe, expect, it, vi } from 'vitest'

import type { ModelReply } from './model'

const workers: FakeWorker[] = []

class FakeWorker {
  onmessage: ((event: { data: ModelReply }) => void) | null = null
  onerror: ((event: { preventDefault: () => void }) => void) | null = null
  postMessage = vi.fn()
  terminate = vi.fn()
  constructor() {
    workers.push(this)
  }
}
vi.mock('./model.worker?worker', () => ({ default: FakeWorker }))
vi.mock('occt-import-js', () => ({ default: vi.fn() }))

const { convert } = await import('./model')
const { join } = await import('./model.worker')
const { zoom } = await import('@/components/previews/drawing')

const start = (longest?: number) => {
  const controller = new AbortController()
  const result = convert({ program: new ArrayBuffer(1), step: new ArrayBuffer(1) }, controller.signal, longest)
  return { controller, result, worker: workers.at(-1)! }
}

afterEach(() => void (workers.length = 0))

describe('converting a 3D model', () => {
  it('ends the worker with its reply', async () => {
    const { result, worker } = start()
    const model = { positions: new Float32Array(), normals: new Float32Array(), groups: [] }
    worker.onmessage!({ data: { model } })
    expect(await result).toBe(model)
    expect(worker.terminate).toHaveBeenCalledOnce()
  })

  it('says what is wrong with the file, also when the worker breaks down', async () => {
    const damaged = start()
    damaged.worker.onmessage!({ data: { problem: 'it is damaged.' } })
    await expect(damaged.result).rejects.toThrow('it is damaged.')
    const crashed = start()
    crashed.worker.onerror!({ preventDefault() {} })
    await expect(crashed.result).rejects.toThrow('could not be read')
    expect(crashed.worker.terminate).toHaveBeenCalledOnce()
  })

  it('stops a file that takes forever', async () => {
    vi.useFakeTimers()
    const { result, worker } = start(5_000)
    const outcome = expect(result).rejects.toThrow('takes too long')
    await vi.advanceTimersByTimeAsync(5_000)
    await outcome
    expect(worker.terminate).toHaveBeenCalledOnce()
  })

  it('stops when the user leaves', async () => {
    const { controller, result, worker } = start()
    controller.abort()
    await expect(result).rejects.toThrow('Stopped')
    expect(worker.terminate).toHaveBeenCalledOnce()
  })
})

describe('the triangles of a model', () => {
  const mesh = (color: [number, number, number] | undefined, faceColor: [number, number, number] | null) => ({
    color,
    brep_faces: [{ first: 0, last: 0, color: faceColor }],
    attributes: { position: { array: [0, 0, 0, 1, 0, 0, 0, 1, 0] }, normal: { array: [0, 0, 1, 0, 0, 1, 0, 0, 1] } },
    index: { array: [0, 1, 2] },
  })

  it('are joined by color', () => {
    const { model } = join({ success: true, meshes: [mesh([1, 0, 0], null), mesh(undefined, [1, 0, 0]), mesh(undefined, null)] })
    expect(model!.positions).toHaveLength(27)
    expect(model!.groups.map(({ color, index }) => [color, [...index]])).toEqual([
      [[1, 0, 0], [0, 1, 2, 3, 4, 5]],
      [null, [6, 7, 8]],
    ])
  })

  it('are refused when there are none or far too many', () => {
    expect(join({ success: false }).problem).toMatch(/damaged/)
    expect(join({ success: true, meshes: [] }).problem).toBeTruthy()
    const huge = { ...mesh(undefined, null), index: { array: { length: 6_000_000 } as number[] } }
    expect(join({ success: true, meshes: [huge] }).problem).toMatch(/too many details/)
  })
})

it('zooms around a point, within limits', () => {
  const whole: [number, number, number, number] = [0, 0, 100, 50]
  expect(zoom(whole, whole, 0.5, [100, 0])).toEqual([50, 0, 50, 25])
  expect(zoom(whole, whole, 0.0001, [0, 0])[2]).toBeCloseTo(100 / 40)
  expect(zoom(whole, whole, 100, [0, 0])[2]).toBeCloseTo(150)
})
