import { cn } from 'cn'

import { Checkbox } from '@/components/ui/checkbox'
import { apiUrl, request } from '@/lib/api'
import { useApp, useChange } from '@/lib/queries'
import type { Part } from '@/lib/types'
import { OutLink } from './common'

const SHORT = { symbol: 'S', footprint: 'F', model: '3D' }

export function KicadFlags({ part }: { part: Part }) {
  const { file_kinds } = useApp()
  return (
    <span className="inline-flex gap-1">
      {file_kinds.map(({ key, label }) => {
        const text = `${label} ${key in part.cad ? 'added' : 'missing'}`
        return (
          <span
            key={key}
            title={text}
            className={cn(
              'grid h-5 min-w-5 place-items-center rounded border px-1 text-[0.65rem] font-medium',
              key in part.cad ? 'border-transparent bg-success/15 text-success' : 'text-muted-foreground/60',
            )}
          >
            <span aria-hidden>{SHORT[key]}</span>
            <span className="sr-only">{text}</span>
          </span>
        )
      })}
    </span>
  )
}

export function DatasheetLink({ part }: { part: Part }) {
  if (part.has_datasheet) {
    return (
      <a
        href={apiUrl('part/datasheet', { id: part.id })}
        target="_blank"
        rel="noopener noreferrer"
        className="font-medium underline-offset-4 hover:underline"
      >
        PDF
      </a>
    )
  }
  return part.datasheet_url ? <OutLink href={part.datasheet_url}>Link</OutLink> : null
}

/** A tick for being on the refill list or in the KiCad library. */
export function ListTick({ part, list, id }: { part: Part; list: 'refill' | 'library'; id?: string }) {
  const isOn = list === 'refill' ? part.in_refill : part.in_library
  const change = useChange((add: boolean) => {
    const name = list === 'refill' ? 'component_id' : 'id'
    return request(
      `${list}/items`,
      add ? { method: 'POST', body: { [name]: part.id } } : { method: 'DELETE', query: { [name]: part.id } },
    )
  })
  return (
    <Checkbox
      id={id}
      checked={change.isPending ? change.variables : isOn}
      disabled={change.isPending}
      onCheckedChange={(checked) => change.mutate(checked === true)}
      aria-label={list === 'refill' ? `Refill ${part.id}` : `Add ${part.id} to the KiCad library`}
    />
  )
}
