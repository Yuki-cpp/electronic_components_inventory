import { LightbulbIcon } from 'lucide-react'
import { toast } from 'sonner'

import { request } from '@/lib/api'
import { useApp, useChange } from '@/lib/queries'
import { BusyButton } from './common'

/** Asks the address from Settings to show where something is. Without an address there is no button. */
export function FindButton({ id, location }: { id?: string; location: string }) {
  const { can_find } = useApp()
  const find = useChange(
    () => request<{ message: string }>('find', { method: 'POST', body: id ? { id } : { location } }),
    { onSuccess: ({ message }) => void toast.success(message) },
  )
  if (!can_find) return null
  return (
    <BusyButton
      variant="outline"
      size="sm"
      className="bg-background pointer-coarse:h-10"
      aria-label={`Find ${id ?? location}`}
      busy={find.isPending}
      onClick={() => find.mutate()}
    >
      <LightbulbIcon /> Find
    </BusyButton>
  )
}
