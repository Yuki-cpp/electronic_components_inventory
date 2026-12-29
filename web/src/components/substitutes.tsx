import { ColumnsIcon } from 'lucide-react'
import { Link } from 'react-router'

import { StockNumber } from '@/components/common'
import { FindButton } from '@/components/find-button'
import { ValueAndSpecs } from '@/components/part-marks'
import { Button } from '@/components/ui/button'
import { MOST_COMPARED } from '@/lib/compare'
import { compareUrl, detailsUrl } from '@/lib/text'
import type { Substitute } from '@/lib/types'

/** Parts of the inventory that can take the place of one that ran out or low. Without any, nothing shows. */
export function Substitutes({ id, parts }: { id: string; parts: Substitute[] }) {
  if (!parts.length) return null
  return (
    <section aria-label="Substitutes in stock" className="rounded-xl border">
      <div className="flex items-center gap-2 border-b px-4 py-3">
        <div className="min-w-0 flex-1">
          <h3 className="text-sm font-semibold">Substitutes in stock</h3>
          <p className="text-xs text-muted-foreground">Same value and size, with equal or better ratings.</p>
        </div>
        <Button asChild variant="outline" size="sm" className="pointer-coarse:h-10">
          <Link to={compareUrl([id, ...parts.map((part) => part.id)].slice(0, MOST_COMPARED))}>
            <ColumnsIcon /> Compare
          </Link>
        </Button>
      </div>
      <ul className="divide-y">
        {parts.map((part) => (
          <li key={part.id} className="flex items-center gap-2 pr-4">
            <Link
              to={detailsUrl(part.id)}
              className="flex min-w-0 flex-1 items-center justify-between gap-3 rounded-lg py-2.5 pl-4 text-sm outline-none hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/50"
            >
              <span className="min-w-0">
                <span className="block wrap-anywhere">
                  <ValueAndSpecs part={part} />
                </span>
                <span className="block text-xs wrap-anywhere text-muted-foreground">
                  {part.id}
                  {part.location && ` · ${part.location}`}
                </span>
                {part.unchecked.length > 0 && (
                  <span className="block text-xs text-warning">Not filled in, so check: {part.unchecked.join(', ')}</span>
                )}
              </span>
              <StockNumber quantity={part.quantity} isLow={part.is_low} minimum={part.minimum_quantity} />
            </Link>
            {part.location && <FindButton id={part.id} location={part.location} />}
          </li>
        ))}
      </ul>
    </section>
  )
}
