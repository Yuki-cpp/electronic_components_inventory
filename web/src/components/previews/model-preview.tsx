/** The 3D model of a part. Loaded, together with the 3D viewer, when the user asks for it. */
import { useQuery } from '@tanstack/react-query'

import { loadModel } from '@/lib/model'
import type { Part } from '@/lib/types'
import { Failure, Waiting } from './index'
import ModelView from './model-view'

export default function ModelPreview({ part, isLarge, options }: { part: Part; isLarge: boolean; options: { staleTime: number; retry: false } }) {
  const filename = part.cad.model ?? ''
  const { data, error } = useQuery({
    queryKey: ['preview', part.id, 'model', filename],
    queryFn: ({ signal }) => loadModel(part.id, filename, signal),
    // Typed arrays need no comparing.
    structuralSharing: false,
    ...options,
  })
  if (error) return <Failure error={error} />
  if (!data) return <Waiting>Preparing the 3D model…</Waiting>
  return <ModelView model={data} label={`3D model of ${part.id}`} isLarge={isLarge} />
}
