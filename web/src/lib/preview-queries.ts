/** What the previews load. */
import { useQuery } from '@tanstack/react-query'

import { request } from './api'
import type { DrawingView, Part, Placement } from './types'

// Kept for a few minutes, so going back to a part shows it at once. New files clear it.
export const KEEP = { staleTime: Infinity, retry: false } as const

export const useDrawing = (part: Part, kind: 'symbol' | 'footprint') =>
  useQuery({
    queryKey: ['preview', part.id, kind, part.cad[kind]],
    queryFn: ({ signal }) => request<{ views: DrawingView[] }>('part/drawing', { query: { id: part.id, kind }, signal }),
    enabled: !!part.cad[kind],
    ...KEEP,
  })

export const usePlacement = (part: Part) =>
  useQuery({
    queryKey: ['placement', part.id],
    queryFn: ({ signal }) => request<{ placement: Placement; supplied: Placement }>('part/placement', { query: { id: part.id }, signal }),
    retry: false,
  })
