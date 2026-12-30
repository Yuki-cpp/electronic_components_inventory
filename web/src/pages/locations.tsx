import { ArchiveIcon, PrinterIcon, SearchIcon } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link } from 'react-router'

import { Empty, LoadingRows, Page, PageHeader, Problem, StockNumber } from '@/components/common'
import { FindButton } from '@/components/find-button'
import { OrderMark, ValueAndSpecs } from '@/components/part-marks'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { groupByLocation } from '@/lib/locations'
import { usePartList } from '@/lib/queries'
import { count, partUrl } from '@/lib/text'

const NONE: Record<string, string> = {}

export function LocationsPage() {
  const { data, error } = usePartList(NONE)
  const [text, setText] = useState('')
  const places = useMemo(() => groupByLocation(data?.parts ?? []), [data])
  const wanted = text.trim().toLowerCase()
  const shown = places.filter(({ name }) => name.toLowerCase().includes(wanted))
  return (
    <Page>
      <PageHeader title="Storage locations" text="Every drawer, box or shelf with what is in it.">
        <Button asChild variant="outline" className="pointer-coarse:h-11">
          <Link to="/labels?kind=places">
            <PrinterIcon /> Print labels
          </Link>
        </Button>
        <div role="search" className="relative w-full sm:w-64">
          <SearchIcon className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            type="search"
            aria-label="Find a location"
            placeholder="Find a location…"
            autoComplete="off"
            className="pl-9 pointer-coarse:h-11"
            value={text}
            onChange={(event) => setText(event.target.value)}
          />
        </div>
      </PageHeader>
      <Problem error={error} />
      {!data && !error && <LoadingRows label="Loading the locations" />}
      {data && !shown.length && (
        <Empty icon={ArchiveIcon} title={places.length ? 'No such location' : 'No parts yet'}>
          {places.length ? 'Change what you typed above.' : <Link to="/parts/new">Add a part</Link>}
        </Empty>
      )}
      <div className="columns-1 gap-4 md:columns-2 2xl:columns-3">
        {shown.map(({ name, parts }) => (
          <section key={name} aria-label={name || 'Without a location'} className="mb-4 break-inside-avoid rounded-lg border">
            <header className="flex min-h-12 items-center justify-between gap-3 border-b bg-muted/40 px-4 py-2">
              <h2 className="min-w-0 font-semibold wrap-anywhere">
                {name || 'Without a location'}{' '}
                <span className="text-sm font-normal text-muted-foreground">{count(parts.length, 'part')}</span>
              </h2>
              {name && <FindButton location={name} />}
            </header>
            <ul className="divide-y">
              {parts.map((part) => (
                <li key={part.id}>
                  <Link
                    to={partUrl(part.id)}
                    className="flex items-center justify-between gap-3 px-4 py-2 text-sm outline-none hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50"
                  >
                    <span className="min-w-0">
                      <span className="block truncate">
                        <ValueAndSpecs part={part} />
                      </span>
                      <span className="block truncate text-xs text-muted-foreground">{part.id}</span>
                    </span>
                    <span className="flex shrink-0 items-center gap-2">
                      <OrderMark part={part} />
                      <StockNumber quantity={part.quantity} isLow={part.is_low} minimum={part.minimum_quantity} />
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        ))}
      </div>
    </Page>
  )
}
