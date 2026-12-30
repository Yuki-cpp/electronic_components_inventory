/** When a part's stock changed, and undoing it. */
import { Undo2Icon } from 'lucide-react'
import { toast } from 'sonner'

import { Button } from '@/components/ui/button'
import { request } from '@/lib/api'
import { useChange } from '@/lib/queries'
import type { StockChange } from '@/lib/types'

const REASONS: Record<StockChange['reason'], string> = {
  added: 'Part added',
  step: '',
  change: '',
  edit: 'Changed in the form',
  order: 'Order imported',
  build: 'Built',
  agent: 'Agent',
  undo: 'Undone',
  import: 'Added from a file',
  earlier: 'In the inventory it came from',
}

const numbers = new Intl.NumberFormat('en-US', { signDisplay: 'exceptZero' })
export const showDelta = (delta: number) => numbers.format(delta).replace('-', '−')
export const showTime = (time: string) =>
  new Date(time).toLocaleString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })

export function useUndo(id: string) {
  return useChange(
    (change: number) => request<{ message: string }>('part/stock/undo', { method: 'POST', query: { id }, body: { change } }),
    { onSuccess: ({ message }) => void toast.success(message) },
  )
}

export function StockHistory({ id, changes }: { id: string; changes: StockChange[] }) {
  const undo = useUndo(id)
  if (!changes.length) return <p className="text-sm text-muted-foreground">No changes since the app keeps a history.</p>
  return (
    <ul className="divide-y text-sm" aria-label="Changes of the stock">
      {changes.map((change) => (
        <li key={change.id} className="flex items-center gap-3 py-2">
          <span
            className={`w-14 shrink-0 text-right font-semibold tabular-nums ${change.is_undone ? 'text-muted-foreground line-through' : ''}`}
          >
            {showDelta(change.delta)}
          </span>
          <span className="min-w-0 flex-1">
            <span className="block wrap-anywhere">
              {[REASONS[change.reason], change.note].filter(Boolean).join(': ') || (change.delta > 0 ? 'Added' : 'Removed')}
              {change.is_undone && ', undone later'}
            </span>
            <span className="block text-xs text-muted-foreground">
              {showTime(change.changed_at)} · {change.quantity.toLocaleString('en-US')} in stock then
            </span>
          </span>
          {change.can_undo && (
            <Button
              variant="ghost"
              size="sm"
              className="pointer-coarse:h-10"
              aria-label={`Undo ${showDelta(change.delta)}`}
              disabled={undo.isPending}
              onClick={() => undo.mutate(change.id)}
            >
              <Undo2Icon /> Undo
            </Button>
          )}
        </li>
      ))}
    </ul>
  )
}
