/** What was imported before, so that no order is imported twice. */
import { useQuery } from '@tanstack/react-query'
import { HistoryIcon } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'

import { Problem } from '@/components/common'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { request } from '@/lib/api'
import { count, partUrl } from '@/lib/text'
import type { ImportedOrder, ReviewRow } from '@/lib/types'

const FIRST = 5

export const showDay = (time: string) =>
  new Date(time).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })

/** Tells above the lines of an order that some or all were imported before. */
export function ImportedNote({ rows }: { rows: ReviewRow[] }) {
  const imported = rows.filter((row) => row.imported)
  if (!imported.length) return null
  const done = imported.filter((row) => !row.imported!.left).length
  const isAll = done === rows.length
  return (
    <Alert>
      <HistoryIcon />
      <AlertTitle>{isAll ? 'You already imported this' : 'You already imported some of this'}</AlertTitle>
      <AlertDescription>
        {done > 0 && (
          <p>
            {isAll ? 'Every line' : count(done, 'line')} {isAll || done === 1 ? 'is' : 'are'} skipped, so that nothing is counted twice. If
            you do want to add {isAll || done > 1 ? 'one' : 'it'} again, change what happens with it below.
          </p>
        )}
        {done < imported.length && <p>Where only a part of the pieces was imported, the quantity is what is left.</p>}
      </AlertDescription>
    </Alert>
  )
}

/** The orders that were imported, with their parts. */
export function ImportedOrders() {
  const [showsAll, setShowsAll] = useState(false)
  const { data, error } = useQuery({
    queryKey: ['imported-orders'],
    queryFn: () => request<{ orders: ImportedOrder[] }>('orders/history'),
  })
  if (error) return <Problem error={error} />
  if (!data?.orders.length) return null
  const orders = showsAll ? data.orders : data.orders.slice(0, FIRST)
  return (
    <Card role="region" aria-label="Imported orders">
      <CardHeader>
        <CardTitle>Imported orders</CardTitle>
        <CardDescription>If you open one of these again, the app skips what you already imported.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        <ul className="divide-y rounded-lg border text-sm">
          {orders.map((order) => (
            <li key={`${order.supplier_name} ${order.order_number}`}>
              <details>
                <summary className="px-4 py-3">
                  <span className="font-medium wrap-anywhere">
                    {order.supplier_name} {order.order_number}
                  </span>
                  <span className="text-muted-foreground">
                    {' '}
                    · {count(order.parts.length, 'part')} · {showDay(order.imported_at)}
                  </span>
                </summary>
                <ul className="space-y-1.5 border-t px-4 py-3">
                  {order.parts.map((part) => (
                    <li key={part.id} className="flex justify-between gap-4">
                      <Link to={partUrl(part.id)} className="wrap-anywhere underline-offset-4 hover:underline">
                        {part.id}
                      </Link>
                      <span className="shrink-0 text-muted-foreground tabular-nums">{part.quantity.toLocaleString('en-US')}</span>
                    </li>
                  ))}
                </ul>
              </details>
            </li>
          ))}
        </ul>
        {data.orders.length > orders.length && (
          <Button variant="outline" onClick={() => setShowsAll(true)}>
            Show all {data.orders.length}
          </Button>
        )}
      </CardContent>
    </Card>
  )
}
