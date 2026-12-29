/** The 3D model of a part on its footprint. Loaded, together with the 3D viewer, when the user asks for it. */
import { useQuery } from '@tanstack/react-query'

import { loadModel } from '@/lib/model'
import { KEEP, useDrawing, usedSource, usePlacement } from '@/lib/preview-queries'
import type { Part, Placement } from '@/lib/types'
import ModelView, { type Linking } from './model-view'
import { Failure, Waiting } from './states'

/** Shows the model where it was saved, or where a page that changes the placement wants it. */
export default function ModelPreview({ part, isLarge, placement, ...linking }: { part: Part; isLarge: boolean; placement?: Placement } & Linking) {
  const filename = part.cad.model ?? ''
  const source = usedSource(part)
  const model = useQuery({
    queryKey: ['preview', part.id, 'model', source, filename],
    queryFn: ({ signal }) => loadModel(part.id, source, filename, signal),
    // Typed arrays need no comparing.
    structuralSharing: false,
    ...KEEP,
  })
  const footprint = useDrawing(part, 'footprint')
  const saved = usePlacement(part)
  const error = model.error ?? saved.error
  if (error) return <Failure error={error} />
  // A footprint that cannot be drawn only means that there is no board.
  if (!model.data || !saved.data || footprint.isLoading) return <Waiting>Preparing the 3D model…</Waiting>
  return (
    <ModelView
      model={model.data}
      footprint={footprint.data?.views[0] ?? null}
      placement={placement ?? saved.data.placement}
      label={`3D model of ${part.id}`}
      isLarge={isLarge}
      {...linking}
    />
  )
}
