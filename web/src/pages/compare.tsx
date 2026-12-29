/** Two to four parts beside each other. */
import { useQueries, useQuery } from '@tanstack/react-query'
import { cn } from 'cn'
import { ColumnsIcon, XIcon } from 'lucide-react'
import { lazy, Suspense, useEffect, useId, useState, type ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router'

import { Empty, LoadingRows, OutLink, Page, PageHeader, Problem, Segmented, Spinner, StockNumber } from '@/components/common'
import { FindButton } from '@/components/find-button'
import { DatasheetLink, KicadFlags, OrderMark } from '@/components/part-marks'
import { PartPicker } from '@/components/part-picker'
import Drawing from '@/components/previews/drawing'
import { Failure, Waiting } from '@/components/previews/states'
import { ViewLink } from '@/components/previews/view-link'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Switch } from '@/components/ui/switch'
import { errorMessages, request } from '@/lib/api'
import { describeExtent, fieldRows, frameAlike, isDifferent, MOST_COMPARED, specRows, type TextRow } from '@/lib/compare'
import { useDebounced, useMedia, useStored } from '@/lib/hooks'
import { drawingQuery } from '@/lib/preview-queries'
import { partQuery, useApp } from '@/lib/queries'
import { partUrl, safeUrl } from '@/lib/text'
import type { ComparedPrices, Part } from '@/lib/types'

const ModelPreview = lazy(() => import('@/components/previews/model-preview'))

const MOST_PIECES = 1_000_000

export default function ComparePage() {
  const [parameters, setParameters] = useSearchParams()
  const ids = [...new Set(parameters.getAll('id'))].filter(Boolean).slice(0, MOST_COMPARED)
  const loaded = useQueries({ queries: ids.map(partQuery) })
  const parts = loaded.flatMap(({ data }) => (data ? [data.part] : []))
  const [onlyDifferent, setOnlyDifferent] = useStored('compare-only-different', false)
  const switchId = useId()
  // Replaces the address, so that Back leaves the page.
  const show = (next: string[]) => setParameters(next.map((id): [string, string] => ['id', id]), { replace: true })
  const remove = (id: string) => show(ids.filter((other) => other !== id))
  return (
    <Page wide>
      <PageHeader title="Compare parts" text={parts.length > 1 ? 'What is the same for all of them is gray.' : undefined}>
        {parts.length > 1 && (
          <label htmlFor={switchId} className="flex items-center gap-2 text-sm pointer-coarse:min-h-11">
            <Switch id={switchId} checked={onlyDifferent} onCheckedChange={setOnlyDifferent} /> Only differences
          </label>
        )}
        {ids.length < MOST_COMPARED && <PartPicker label="Add a part" like={parts[0]} without={ids} onChoose={(id) => show([...ids, id])} />}
      </PageHeader>
      {loaded.map(
        ({ error }, index) =>
          error && (
            <Problem key={ids[index]} error={errorMessages(error).map((message) => `${ids[index]}: ${message}`)}>
              <Button variant="outline" size="sm" onClick={() => remove(ids[index])}>
                Leave it out
              </Button>
            </Problem>
          ),
      )}
      {!ids.length && (
        <Empty icon={ColumnsIcon} title="Nothing to compare yet">
          Add up to {MOST_COMPARED} parts here, or tick them in <Link to="/parts">the parts list</Link> and choose “Compare”.
        </Empty>
      )}
      {loaded.some(({ isPending }) => isPending) && !parts.length && <LoadingRows label="Loading the parts" />}
      {parts.length > 0 && <Comparison parts={parts} onlyDifferent={onlyDifferent && parts.length > 1} onRemove={remove} />}
      {parts.length === 1 && ids.length === 1 && (
        <p className="text-sm text-muted-foreground">Add another part to see how they differ.</p>
      )}
    </Page>
  )
}

function Comparison({ parts, onlyDifferent, onRemove }: { parts: Part[]; onlyDifferent: boolean; onRemove: (id: string) => void }) {
  // Measured once a model is shown.
  const [extents, setExtents] = useState<Record<string, string>>({})
  const isWide = useMedia('(min-width: 768px)')
  const row = { ids: parts.map(({ id }) => id), isWide }

  const textRow = ({ label, texts }: TextRow, show: (part: Part, index: number) => ReactNode = (_part, index) => texts[index]) => {
    const differs = isDifferent(texts)
    if (!texts.some(Boolean) || (onlyDifferent && !differs)) return null
    return (
      <Row key={label} {...row} label={label} isSame={parts.length > 1 && !differs}>
        {parts.map((part, index) => (texts[index] ? show(part, index) : <Missing />))}
      </Row>
    )
  }
  const fromEach = (label: string, read: (part: Part) => string): TextRow => ({ label, texts: parts.map(read) })
  const extentRow = fromEach('Size of the 3D model', ({ id }) => extents[id] ?? '')
  const linkOr = (text: string) => (safeUrl(text) ? <OutLink href={text}>{text}</OutLink> : text)

  return (
    <div className="overflow-x-auto rounded-lg border">
      <table
        className="w-full table-fixed text-sm"
        style={{ minWidth: isWide ? `${10 + parts.length * 13}rem` : `${parts.length * 10}rem` }}
      >
        <caption className="sr-only">The parts beside each other</caption>
        {isWide && (
          <colgroup>
            <col className="w-40 lg:w-52" />
            {parts.map(({ id }) => (
              <col key={id} />
            ))}
          </colgroup>
        )}
        <thead>
          <tr className="border-b align-top">
            {isWide && <td />}
            {parts.map((part) => (
              <th key={part.id} scope="col" className="p-3 text-left font-normal">
                <div className="flex items-start justify-between gap-1">
                  <Link to={partUrl(part.id)} className="font-semibold wrap-anywhere underline-offset-4 hover:underline">
                    {part.id}
                  </Link>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="-mt-1.5 -mr-1.5 shrink-0 pointer-coarse:size-11"
                    aria-label={`Leave out ${part.id}`}
                    onClick={() => onRemove(part.id)}
                  >
                    <XIcon />
                  </Button>
                </div>
                <p className="text-muted-foreground wrap-anywhere">{part.description}</p>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          <Pictures parts={parts} row={row} onMeasure={(id, extent) => setExtents((old) => ({ ...old, [id]: extent }))} />
          {textRow(fromEach('Stock', ({ quantity }) => String(quantity)), (part) => (
            <span className="inline-flex items-center gap-2">
              <StockNumber quantity={part.quantity} isLow={part.is_low} minimum={part.minimum_quantity} />
              <OrderMark part={part} />
            </span>
          ))}
          {textRow(fromEach('Location', ({ location }) => location ?? ''), (part) => (
            <span className="flex flex-wrap items-center gap-2">
              {part.location}
              <FindButton id={part.id} location={part.location!} />
            </span>
          ))}
          <Prices parts={parts} row={row} />
          {textRow(fromEach('Category', ({ category_text, component_type }) => category_text || component_type))}
          {specRows(parts).map((specs) => textRow(specs))}
          {textRow(extentRow)}
          {fieldRows(parts).map(({ label, texts }) =>
            textRow({ label, texts }, (_part, index) => linkOr(texts[index])),
          )}
          {textRow(
            fromEach('Datasheet', (part) => (part.has_datasheet ? 'PDF' : safeUrl(part.datasheet_url) ? 'Link' : '')),
            (part) => <DatasheetLink part={part} />,
          )}
          {textRow(fromEach('KiCad files', ({ cad }) => Object.keys(cad).sort().join(' ')), (part) => <KicadFlags part={part} />)}
        </tbody>
      </table>
    </div>
  )
}

const Missing = () => (
  <span className="text-muted-foreground">
    <span aria-hidden>—</span>
    <span className="sr-only">Not filled in</span>
  </span>
)

interface RowShape {
  /** The parts, one for each cell. */
  ids: string[]
  isWide: boolean
}

/** On a phone the label stands above the values, so that two parts fit beside each other. */
function Row({ label, isSame, ids, isWide, children }: RowShape & { label: ReactNode; isSame?: boolean; children: ReactNode[] }) {
  const cells = children.map((child, index) => (
    // By part, so that a 3D model stays as it is when the part before it goes.
    <td key={ids[index]} className={cn('px-3 wrap-anywhere', isWide ? 'py-2.5' : 'pb-2.5')}>
      {child}
    </td>
  ))
  if (isWide) {
    return (
      <tr className={cn('border-b align-top last:border-0', isSame && 'text-muted-foreground')}>
        <th scope="row" className="px-3 py-2.5 text-left font-medium text-muted-foreground">
          {label}
        </th>
        {cells}
      </tr>
    )
  }
  return (
    <>
      <tr>
        <th scope="rowgroup" colSpan={ids.length} className="px-3 pt-2.5 pb-0.5 text-left text-xs font-medium text-muted-foreground">
          <div className="sticky left-3 inline-block">{label}</div>
        </th>
      </tr>
      <tr className={cn('border-b align-top last:border-0', isSame && 'text-muted-foreground')}>{cells}</tr>
    </>
  )
}

type Kind = 'model' | 'footprint'

function Pictures({ parts, row, onMeasure }: { parts: Part[]; row: RowShape; onMeasure: (id: string, extent: string) => void }) {
  const [chosen, setChosen] = useState<Kind>('model')
  const [isSameScale, setIsSameScale] = useState(true)
  const [link] = useState(() => new ViewLink(true))
  useEffect(() => link.setSameScale(isSameScale), [link, isSameScale])
  const scaleId = useId()
  const kinds = (['model', 'footprint'] as const).filter((kind) => parts.some(({ cad }) => cad[kind]))
  const kind = kinds.includes(chosen) ? chosen : kinds[0]
  const drawings = useQueries({
    queries: parts.map((part) => ({ ...drawingQuery(part, 'footprint'), enabled: kind === 'footprint' && !!part.cad.footprint })),
  })
  if (!kind) return null
  const views = drawings.map(({ data }) => data?.views[0])
  const known = views.filter((view) => !!view)
  const framed = isSameScale ? frameAlike(known) : known

  const picture = (part: Part, index: number) => {
    if (!part.cad[kind]) {
      return (
        <p className="grid size-full place-items-center p-4 text-center text-muted-foreground">
          {kind === 'model' ? 'No 3D model' : 'No footprint'}
        </p>
      )
    }
    if (kind === 'model') {
      return (
        <Suspense fallback={<Waiting>Loading the 3D viewer…</Waiting>}>
          <ModelPreview part={part} isLarge={false} link={link} onMeasure={(extent) => onMeasure(part.id, describeExtent(extent))} />
        </Suspense>
      )
    }
    const view = views[index]
    if (drawings[index].error) return <Failure error={drawings[index].error} />
    if (!view) return <Waiting>Loading the footprint…</Waiting>
    return <Drawing view={framed[known.indexOf(view)]} kind="footprint" label={`Footprint of ${part.id}`} />
  }
  const controls = (
    <div className={cn('flex gap-3', row.isWide ? 'flex-col items-start' : 'flex-wrap items-center pb-2')}>
      {kinds.length > 1 ? (
        <Segmented
          label="Picture"
          value={kind}
          options={[
            { value: 'model', label: '3D' },
            { value: 'footprint', label: 'Footprint' },
          ]}
          onChange={setChosen}
        />
      ) : (
        <span>{kind === 'model' ? '3D model' : 'Footprint'}</span>
      )}
      {parts.length > 1 && (
        <label htmlFor={scaleId} className="flex items-center gap-2 text-sm text-foreground">
          <Switch id={scaleId} checked={isSameScale} onCheckedChange={setIsSameScale} /> Same scale
        </label>
      )}
    </div>
  )
  return (
    <Row {...row} label={controls}>
      {parts.map((part, index) => (
        <div key={part.id} className="h-44 overflow-hidden rounded-lg border bg-muted/20 md:h-60">
          {picture(part, index)}
        </div>
      ))}
    </Row>
  )
}

function Prices({ parts, row }: { parts: Part[]; row: RowShape }) {
  const { ready } = useApp()
  const [text, setText] = useState('10')
  const quantity = Number(useDebounced(text, 500))
  const isValid = Number.isInteger(quantity) && quantity > 0 && quantity <= MOST_PIECES
  const inputId = useId()
  const { ids } = row
  const { data, error, isFetching } = useQuery({
    queryKey: ['prices', 'compare', ids, quantity, ready.map(({ key }) => key)],
    queryFn: ({ signal }) => request<ComparedPrices>('compare/prices', { query: { id: ids, quantity }, signal }),
    enabled: isValid && ready.length > 0,
    placeholderData: (old) => old,
    staleTime: 60_000,
    retry: false,
  })
  const label = (
    <div className={cn('flex gap-2', row.isWide ? 'flex-col items-start' : 'items-center')}>
      <label htmlFor={inputId}>Price for</label>
      <span className="flex items-center gap-2">
        <Input
          id={inputId}
          type="number"
          min={1}
          max={MOST_PIECES}
          step={1}
          aria-invalid={!isValid}
          className="h-8 w-20 font-normal text-foreground pointer-coarse:h-10"
          value={text}
          onChange={(event) => setText(event.target.value)}
        />
        <span className="font-normal">pieces</span>
        {isFetching && <Spinner label="Getting prices" />}
      </span>
    </div>
  )
  if (!ready.length) {
    return (
      <Row {...row} label="Price">
        {parts.map(({ id }, index) =>
          index ? null : (
            <span key={id} className="text-muted-foreground">
              Connect to a supplier in <Link to="/settings">Settings</Link> to see prices.
            </span>
          ),
        )}
      </Row>
    )
  }
  const problem = error ? errorMessages(error).join(' ') : data?.problem
  return (
    <>
      <Row {...row} label={label}>
        {parts.map(({ id }) => {
          const prices = error ? undefined : data?.rows.find((item) => item.id === id)
          if (!prices) return isFetching ? <span key={id} className="text-muted-foreground">…</span> : <Missing key={id} />
          return (
            <div key={id} className={cn('space-y-2', isFetching && 'opacity-60')}>
              {data!.cheapest.includes(id) && <Badge className="bg-success/15 text-success">Cheapest</Badge>}
              {ready.map(({ key, name }) => {
                const offer = prices.offers[key]
                if (!offer) return null
                return (
                  <div key={key}>
                    <OutLink href={offer.url} className="text-muted-foreground">
                      {name}
                    </OutLink>
                    {offer.total && (
                      <p className="tabular-nums">
                        <b className="font-semibold">{offer.total}</b>{' '}
                        <span className="text-muted-foreground">{offer.unit} each</span>
                      </p>
                    )}
                    {offer.note && <p className="text-xs text-muted-foreground">{offer.note}</p>}
                  </div>
                )
              })}
            </div>
          )
        })}
      </Row>
      {problem && (
        <tr className="border-b">
          <td colSpan={row.ids.length + (row.isWide ? 1 : 0)} className="p-3">
            <Problem error={[problem]} />
          </td>
        </tr>
      )}
    </>
  )
}
