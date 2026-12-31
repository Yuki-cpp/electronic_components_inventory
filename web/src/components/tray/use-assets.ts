/** Loads the 3D models and footprints of the parts in the tray, a few at a time. */
import { useQueries, useQueryClient } from '@tanstack/react-query'
import { Box3, Vector3 } from 'three'

import { build, place } from '@/components/previews/model-view'
import { modelQuery, type Model } from '@/lib/model'
import { drawingQuery, placementQuery } from '@/lib/preview-queries'
import type { Measured, TrayPart } from '@/lib/tray'
import type { DrawingView, Part, Placement } from '@/lib/types'
import { discard } from './scene'

/** Each takes a worker with a good deal of memory. */
const AT_ONCE = 2

export interface Assets {
  model: Model | null
  placement: Placement | null
  drawing: DrawingView | null
  measured: Measured | undefined
  /** The part has a model, but it cannot be shown. */
  hasFailed: boolean
}

const measurements = new WeakMap<Model, Map<string, Measured>>()

/** Measures a model as it stands on its footprint. */
function measure(model: Model, placement: Placement): Measured {
  const known = measurements.get(model) ?? new Map<string, Measured>()
  measurements.set(model, known)
  const key = JSON.stringify(placement)
  let found = known.get(key)
  if (!found) {
    const solid = build(model)
    place(solid, placement)
    const box = new Box3().setFromObject(solid, true)
    discard(solid)
    const size = box.getSize(new Vector3())
    const middle = box.getCenter(new Vector3())
    found = { size: [size.x, size.y, Math.max(0.1, box.max.z)], middle: [middle.x, middle.y] }
    known.set(key, found)
  }
  return found
}

export function useAssets(parts: TrayPart[]) {
  const components = [...new Map(parts.flatMap(({ component }) => (component ? [[component.id, component] as [string, Part]] : []))).values()]
  const withModel = components.filter((part) => part.cad.model)
  const withFootprint = components.filter((part) => part.cad.footprint)
  const placements = useQueries({ queries: withModel.map(placementQuery) })
  const drawings = useQueries({ queries: withFootprint.map((part) => drawingQuery(part, 'footprint')) })
  // Only the first ones that are not there yet may load. Each that is done lets the next one start.
  const client = useQueryClient()
  const waiting = withModel.filter((part) => (client.getQueryState(modelQuery(part).queryKey)?.status ?? 'pending') === 'pending')
  const allowed = new Set(waiting.slice(0, AT_ONCE).map(({ id }) => id))
  const models = useQueries({ queries: withModel.map((part) => ({ ...modelQuery(part), enabled: allowed.has(part.id) })) })

  const assets: Record<string, Assets> = {}
  for (const part of components) {
    const index = withModel.indexOf(part)
    const model = (index >= 0 && models[index].data) || null
    const placement = (index >= 0 && placements[index].data?.placement) || null
    const drawing = drawings[withFootprint.indexOf(part)]?.data?.views[0] ?? null
    assets[part.id] = {
      model: placement && model,
      placement,
      drawing,
      measured: model && placement && model.positions.length ? measure(model, placement) : undefined,
      hasFailed: index >= 0 && !!(models[index].error || placements[index].error),
    }
  }
  return { assets, loading: waiting.length, total: withModel.length }
}
