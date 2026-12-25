/** What takes the place of a preview while it loads, or when there is none. */
import { Loading, Problem } from '@/components/common'

export function Waiting({ children }: { children: string }) {
  return (
    <div className="grid size-full place-items-center p-4">
      <Loading>{children}</Loading>
    </div>
  )
}

export function Failure({ error }: { error: unknown }) {
  return (
    <div className="size-full overflow-y-auto p-4">
      <Problem error={error}>
        <p>There is no preview, but the file itself is kept as it is.</p>
      </Problem>
    </div>
  )
}
