/** The power budget in short, on the page of a project. */
import { cn } from 'cn'
import { ZapIcon, CheckIcon, TriangleAlertIcon } from 'lucide-react'
import { Link } from 'react-router'

import { Button } from '@/components/ui/button'
import { showDuration, usePower } from '@/lib/power'
import { joinNames } from '@/lib/text'

export function PowerSummary({ project }: { project: number }) {
  const { data } = usePower(String(project))
  if (!data) return null
  const over = data.rails.filter(({ state }) => state === 'over').map(({ name }) => name)
  const hasLimits = data.rails.some(({ state }) => state !== 'no-limit')
  return (
    <section aria-label="Power budget" className="space-y-2 text-sm">
      <h2 className="font-semibold">Power budget</h2>
      {data.rails.length ? (
        <>
          {data.battery_hours !== null && (
            <p>
              The battery lasts about <strong className="font-semibold">{showDuration(data.battery_hours)}</strong>.
            </p>
          )}
          {hasLimits && (
            <p className={cn('flex items-start gap-1.5', over.length ? 'text-destructive' : 'text-success')}>
              {over.length ? <TriangleAlertIcon className="mt-0.5 size-4 shrink-0" aria-hidden /> : <CheckIcon className="mt-0.5 size-4 shrink-0" aria-hidden />}
              {over.length ? `Too much load on ${joinNames(over)}` : 'No supply is overloaded'}
            </p>
          )}
        </>
      ) : (
        <p className="text-muted-foreground">See the load on each supply, and how long a battery lasts.</p>
      )}
      <Button asChild variant="outline" size="sm" className="pointer-coarse:h-11">
        <Link to={`/projects/${project}/power`}>
          <ZapIcon /> {data.rails.length ? 'Open the power budget' : 'Plan the power'}
        </Link>
      </Button>
    </section>
  )
}
