import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { cn } from 'cn'
import { Grid3x3Icon, PlusIcon } from 'lucide-react'
import { useState } from 'react'
import { Link, useLocation, useSearchParams } from 'react-router'

import { Empty, LoadingRows, Page, PageHeader, Problem, Segmented, StockNumber } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from '@/components/ui/sheet'
import { request } from '@/lib/api'
import { useApp } from '@/lib/queries'
import { count, joinNames, partUrl } from '@/lib/text'
import type { Matrix, MatrixCell } from '@/lib/types'

interface Chosen {
  title: string
  cell: MatrixCell
}

export function MatrixPage() {
  const { matrix_types, ready, enabled } = useApp()
  const [parameters, setParameters] = useSearchParams()
  const { pathname, search } = useLocation()
  const type = parameters.get('type') ?? matrix_types[0]
  const columns = parameters.get('columns') ?? ''
  const [chosen, setChosen] = useState<Chosen | null>(null)
  const [isOpen, setIsOpen] = useState(false)
  const { data, error, isPending, isPlaceholderData } = useQuery({
    queryKey: ['matrix', type, columns],
    queryFn: () => request<Matrix>('matrix', { query: { type, columns } }),
    placeholderData: keepPreviousData,
  })
  const most = Math.max(1, ...(data?.rows ?? []).flatMap((row) => row.cells.map((cell) => cell.total)))
  const suppliers = ready.length ? ready : enabled
  const names = suppliers.map(({ name }) => name)
  const back = { back: pathname + search }
  const open = (title: string, cell: MatrixCell) => {
    setChosen({ title, cell })
    setIsOpen(true)
  }
  return (
    <Page wide>
      <PageHeader
        title="Stock matrix"
        text={`Each cell shows the total stock for that combination. Choose one to see its parts, or an empty one to find a part${names.length ? ` on ${joinNames(names, 'or')}` : ''} or add one.`}
      />
      <div className="flex flex-wrap items-center gap-3">
        <Segmented
          label="Component type"
          value={type}
          options={matrix_types.map((name) => ({ value: name, label: name }))}
          onChange={(name) => setParameters({ type: name })}
        />
        {data && data.column_choices.length > 1 && (
          <div className="flex max-w-full items-center gap-2 text-sm text-muted-foreground">
            Columns
            <Segmented
              label="Columns"
              value={data.columns_by}
              options={data.column_choices.map(({ key, label }) => ({ value: key, label }))}
              onChange={(key) => setParameters({ type, columns: key })}
            />
          </div>
        )}
      </div>
      <Problem error={error} />
      {isPending ? (
        <LoadingRows label="Loading the matrix" />
      ) : data?.rows.length ? (
        <>
          <div
            className={cn('relative max-h-[calc(100svh-15rem)] w-fit max-w-full overflow-auto rounded-lg border', isPlaceholderData && 'opacity-60')}
          >
            <table className="border-separate border-spacing-0 text-sm">
              <thead>
                <tr>
                  <th scope="col" className="sticky top-0 left-0 z-20 border-r border-b bg-muted px-3 py-2 text-left font-medium">
                    {data.value_label}
                  </th>
                  {data.columns.map((column) => (
                    <th key={column} scope="col" className="sticky top-0 z-10 min-w-18 border-b bg-muted px-3 py-2 font-medium whitespace-nowrap">
                      {column}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {data.rows.map((row) => (
                  <tr key={row.label}>
                    <th scope="row" className="sticky left-0 z-10 border-r border-b bg-background px-3 text-left font-medium whitespace-nowrap">
                      {row.label}
                    </th>
                    {row.cells.map((cell, index) => {
                      const column = data.columns[index]
                      const hasParts = cell.parts.length > 0
                      return (
                        <td key={column} className="border-b p-0">
                          <button
                            type="button"
                            onClick={() => open(`${row.label} · ${column}`, cell)}
                            aria-label={
                              hasParts
                                ? `${row.label}, ${column}: ${cell.total} in stock${cell.is_low ? ', running low' : ''}`
                                : `Find or add a part: ${row.label}, ${column}`
                            }
                            className={cn(
                              'grid h-10 w-full place-items-center px-3 tabular-nums outline-none hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:ring-inset pointer-coarse:h-12',
                              !hasParts && 'bg-muted/40 text-muted-foreground/40 hover:text-foreground',
                              hasParts && 'font-medium',
                            )}
                            style={hasParts && cell.total && !cell.is_low ? { background: shade(cell.total, most) } : undefined}
                          >
                            {hasParts ? (
                              <StockNumber
                                quantity={cell.total}
                                isLow={cell.is_low}
                                // Several parts share the cell, and each has its own minimum.
                                minimum={cell.parts.length === 1 ? cell.parts[0].minimum_quantity : null}
                              />
                            ) : <PlusIcon className="size-3.5" />}
                          </button>
                        </td>
                      )
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="flex flex-wrap items-center gap-x-5 gap-y-2 text-xs text-muted-foreground">
            <span className="flex items-center gap-2">
              <PlusIcon className="size-5 rounded border bg-muted/40 p-1" /> No such part
            </span>
            <span className="flex items-center gap-2">
              <StockNumber quantity={0} isLow={false} minimum={null} /> You have the part, but none in stock
            </span>
            <span className="flex items-center gap-2">
              <span className="rounded-full bg-warning/16 px-2.5 leading-6 font-semibold text-warning">3 of 5</span> Below the
              minimum stock
            </span>
            <span className="flex items-center gap-2">
              <span className="flex overflow-hidden rounded border" aria-hidden>
                {[1, 10, 100].map((amount) => (
                  <span key={amount} className="size-5" style={{ background: shade(amount, 100) }} />
                ))}
              </span>
              The more in stock, the darker
            </span>
          </p>
        </>
      ) : (
        data && (
          <Empty icon={Grid3x3Icon} title={`No ${type === 'LEDs' ? type : type.toLowerCase()} yet`}>
            <Link to="/import">Import an order</Link>, or{' '}
            <Link to={`/parts/new?${newPart(type)}`} state={back}>
              add one by hand
            </Link>
            .
          </Empty>
        )
      )}

      <Sheet open={isOpen} onOpenChange={setIsOpen}>
        <SheetContent className="w-full gap-0 overflow-y-auto sm:max-w-md">
          {chosen && (
            <>
              <SheetHeader className="p-6 pb-4">
                <SheetTitle className="pr-6">{chosen.title}</SheetTitle>
                <SheetDescription>
                  {chosen.cell.parts.length
                    ? `${count(chosen.cell.parts.length, 'part')}, ${chosen.cell.total.toLocaleString('en-US')} in stock`
                    : 'You have no part like this yet.'}
                </SheetDescription>
              </SheetHeader>
              <div className="space-y-2 px-6 pb-8">
                {chosen.cell.parts.map((part) => (
                  <Link
                    key={part.id}
                    to={partUrl(part.id)}
                    className="block space-y-1 rounded-lg border p-3 text-sm outline-none hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50"
                  >
                    <span className="flex justify-between gap-3">
                      <span className="font-medium wrap-anywhere">{part.id}</span>
                      <span className="shrink-0">
                        <StockNumber quantity={part.quantity} isLow={part.is_low} minimum={part.minimum_quantity} /> in stock
                      </span>
                    </span>
                    <span className="block text-muted-foreground">{part.description}</span>
                    {part.location && <span className="block text-muted-foreground">Location: {part.location}</span>}
                    <span className="block text-muted-foreground">{part.specs.map(([, text]) => text).join(' · ')}</span>
                  </Link>
                ))}
                {!chosen.cell.parts.length && (
                  <div className="grid gap-2">
                    {suppliers.map(({ key, name }) => (
                      <Button asChild key={key}>
                        <Link to={`/supplier-search?${new URLSearchParams({ ...chosen.cell.new_part, supplier: key })}`} state={back}>
                          Search {name} for matching parts
                        </Link>
                      </Button>
                    ))}
                    <Button asChild variant="outline">
                      <Link to={`/parts/new?${new URLSearchParams(chosen.cell.new_part)}`} state={back}>
                        Add a part by hand
                      </Link>
                    </Button>
                  </div>
                )}
              </div>
            </>
          )}
        </SheetContent>
      </Sheet>
    </Page>
  )
}

/** A stronger green for more pieces. Ten times as many is one step, because stocks differ that much. */
function shade(total: number, most: number) {
  const part = most > 1 ? Math.log(total) / Math.log(most) : 1
  return `color-mix(in oklab, var(--success) ${Math.round(8 + 26 * part)}%, transparent)`
}

/** The three kinds of diodes are one type of part. */
function newPart(type: string) {
  const diode = /^(\w+) diodes$/.exec(type)
  return new URLSearchParams(diode ? { component_type: 'Diodes', diode_type: diode[1] } : { component_type: type })
}
