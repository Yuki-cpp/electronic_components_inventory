import {
  keepPreviousData,
  QueryClient,
  queryOptions,
  useMutation,
  useQuery,
  useQueryClient,
  type UseMutationOptions,
} from '@tanstack/react-query'
import { toast } from 'sonner'

import { ApiError, errorMessages, request } from './api'
import type { Overview, PartData, PartDetails, PartList, ProjectDetails, ProjectList, ProjectValues, Session, UsablePart } from './types'

export function createQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        // The app runs on this computer or next to it, so waiting to retry only hides a problem.
        retry: (count, error) => error instanceof ApiError && error.status === 0 && count < 1,
        refetchOnWindowFocus: false,
        staleTime: 5_000,
      },
    },
  })
}

export const useSession = () =>
  useQuery({ queryKey: ['session'], queryFn: () => request<Session>('session'), staleTime: Infinity })

export const useOverview = () =>
  useQuery({
    queryKey: ['overview'],
    queryFn: () => request<Overview>('overview'),
    // Follows the work in the background while it runs.
    refetchInterval: ({ state: { data } }) => (data?.datasheet_job.running || data?.cad_job.running ? 2_000 : false),
  })

/** The overview is loaded before any page is shown, so pages can rely on it. */
export function useApp() {
  const { data } = useOverview()
  if (!data) throw new Error('The overview is not loaded yet.')
  const enabled = data.suppliers.filter((supplier) => supplier.is_on)
  // The ones that can fill in a part from its number. The others can also be searched, and have prices and datasheets.
  const lookups = enabled.filter((supplier) => supplier.is_ready)
  const shops = enabled.filter((supplier) => supplier.is_shop)
  return { ...data, enabled, lookups, shops, ready: shops.filter((supplier) => supplier.is_ready) }
}

export const usePartList = (query: Record<string, string>) =>
  useQuery({
    queryKey: ['parts', query],
    queryFn: ({ signal }) => request<PartList>('parts', { query, signal }),
    placeholderData: keepPreviousData,
  })

export const partQuery = (id: string) =>
  queryOptions({ queryKey: ['part', id], queryFn: () => request<PartDetails>('part', { query: { id } }), enabled: !!id })

export const usePart = (id: string) => useQuery(partQuery(id))

/** The datasheet values and companion parts of a part, with what is in stock for a number of pieces. */
/** What a project gives to others. */
export const useProjectValues = (id: string) =>
  useQuery({
    queryKey: ['project', id, 'values'],
    queryFn: () => request<ProjectValues>(`projects/${encodeURIComponent(id)}/values`),
  })

export const usePartData = (id: string, units = 1, size = '') =>
  useQuery({
    // Like the part itself, so that it is not loaded again after the part was deleted.
    queryKey: ['part', id, 'data', units, size],
    queryFn: () => request<PartData>('part/data', { query: { id, units, size } }),
    enabled: !!id,
    placeholderData: (old, query) => (query?.queryKey[1] === id ? old : undefined),
  })

/** The parts that a calculator can start from. */
export const useUsableParts = () =>
  useQuery({ queryKey: ['usable-parts'], queryFn: () => request<{ parts: UsablePart[] }>('calculators/parts') })

export const useProjects = (enabled = true) =>
  useQuery({ queryKey: ['projects'], queryFn: () => request<ProjectList>('projects'), enabled })

/** A project, with what is missing for a number of units. */
export const useProject = (id: string, units: number) =>
  useQuery({
    queryKey: ['project', id, units],
    queryFn: ({ signal }) => request<ProjectDetails>(`projects/${encodeURIComponent(id)}`, { query: { units }, signal }),
    // Only while the number of units changes, never from another project.
    placeholderData: (old, query) => (query?.queryKey[1] === id ? old : undefined),
  })

// These ask a supplier, take long to prepare or belong to one visit, so a change elsewhere must not load them again.
const KEPT = new Set(['session', 'preview', 'prices', 'catalog', 'review', 'lookup'])

type Gone = ['part' | 'project', string]

/** Loads everything again that a change can affect, except what has just gone while its details still show. */
export function refreshData(client: QueryClient, gone?: Gone) {
  const isGone = (key: readonly unknown[]) => !!gone && key[0] === gone[0] && key[1] === gone[1]
  return client.invalidateQueries({
    predicate: ({ queryKey }) => !KEPT.has(String(queryKey[0])) && !isGone(queryKey),
  })
}

export function showProblem(error: unknown) {
  const [first, ...others] = errorMessages(error)
  toast.error(first, { description: others.length ? others.join(' ') : undefined, duration: 10_000 })
}

/** A change to the inventory. It shows what went wrong, and loads everything it may have changed again. */
export function useChange<Reply, Input = void>(
  change: (input: Input) => Promise<Reply>,
  options: Pick<UseMutationOptions<Reply, unknown, Input>, 'onSuccess'> & {
    quiet?: boolean
    /** What no longer exists after the change, and its ID. */
    gone?: (reply: Reply) => Gone | undefined
    /** Changes with the same name wait for each other, so that they arrive in order. */
    queue?: string
  } = {},
) {
  const client = useQueryClient()
  return useMutation<Reply, unknown, Input>({
    mutationFn: change,
    scope: options.queue ? { id: options.queue } : undefined,
    onSuccess: options.onSuccess,
    onError: options.quiet ? undefined : showProblem,
    onSettled: (reply, error) => refreshData(client, error || !reply ? undefined : options.gone?.(reply)),
  })
}

/** Brings deleted parts back. Used by every Undo button. */
export function useRestore() {
  return useChange(
    (ids: number[]) =>
      request<{ message: string; is_problem: boolean }>('deleted/restore', { method: 'POST', body: { ids } }),
    { onSuccess: (reply) => void (reply.is_problem ? toast.warning(reply.message) : toast.success(reply.message)) },
  )
}
