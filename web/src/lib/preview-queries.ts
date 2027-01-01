/** What the previews load. */
import { queryOptions, useQuery } from '@tanstack/react-query'

import { request } from './api'
import type { DrawingView, Part, Placement } from './types'

// Kept for a few minutes, so going back to a part shows it at once. New files clear it.
export const KEEP = { staleTime: Infinity, retry: false } as const

/** The name of the source whose files a part uses. */
export const usedSource = (part: Part) => part.cad_sources.find((source) => source.is_used)?.name ?? ''

export const drawingQuery = (part: Part, kind: 'symbol' | 'footprint') =>
  queryOptions({
    // The name of the file stays when its pins are changed in the app.
    queryKey: ['preview', part.id, kind, usedSource(part), part.cad[kind], kind === 'symbol' ? part.cad_sources.find((source) => source.is_used)?.pins_version : 0],
    queryFn: ({ signal }) =>
      request<{ views: DrawingView[] }>('part/drawing', { query: { id: part.id, kind, source: usedSource(part) }, signal }),
    enabled: !!part.cad[kind],
    ...KEEP,
  })

export const useDrawing = (part: Part, kind: 'symbol' | 'footprint') => useQuery(drawingQuery(part, kind))

export const placementQuery = (part: Part) =>
  queryOptions({
    queryKey: ['placement', part.id, usedSource(part)],
    queryFn: ({ signal }) =>
      request<{ placement: Placement; supplied: Placement }>('part/placement', {
        query: { id: part.id, source: usedSource(part) },
        signal,
      }),
    retry: false,
  })

export const usePlacement = (part: Part) => useQuery(placementQuery(part))
