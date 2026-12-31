/** Labels with a square code for parts and storage locations, to print on sheets or a roll. */
import { useQuery } from '@tanstack/react-query'
import { cn } from 'cn'
import { PrinterIcon } from 'lucide-react'
import { useMemo, useState, type CSSProperties } from 'react'
import { createPortal } from 'react-dom'
import { useSearchParams } from 'react-router'

import { LoadingRows, Page, PageHeader, Problem } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select'
import { drawCodes, labelText, partCode, placeCode, sheets, SIZES, type LabelSize } from '@/lib/labels'
import { groupByLocation } from '@/lib/locations'
import { usePartList } from '@/lib/queries'
import { count } from '@/lib/text'

const NONE: Record<string, string> = {}

interface Item {
  code: string
  title: string
  lines: string[]
}

export function LabelsPage() {
  const [parameters] = useSearchParams()
  const ids = parameters.getAll('ids')
  const places = parameters.getAll('places')
  const isPlaces = parameters.get('kind') === 'places' || places.length > 0
  const { data, error } = usePartList(NONE)
  const [sizeKey, setSizeKey] = useState('small')
  const [withLocation, setWithLocation] = useState(true)
  const size = SIZES.find(({ key }) => key === sizeKey)!
  const items = useMemo<Item[]>(() => {
    if (!data) return []
    if (isPlaces) {
      return groupByLocation(data.parts)
        .filter(({ name }) => name && (!places.length || places.includes(name)))
        .map(({ name, parts }) => ({ code: placeCode(name), title: name, lines: [count(parts.length, 'part')] }))
    }
    const wanted = new Set(ids)
    return data.parts
      .filter(({ id }) => !wanted.size || wanted.has(id))
      .map((part) => ({
        code: partCode(part.id),
        title: part.id,
        lines: [part.specs.slice(0, 3).map(([, value]) => value).join(' · ') || part.description, ...(withLocation && part.location ? [part.location] : [])],
      }))
    // The lists in the address are the same as long as the address is.
  }, [data, isPlaces, ids.join('\n'), places.join('\n'), withLocation])
  const codes = useQuery({
    queryKey: ['labels', items.map(({ code }) => code)],
    queryFn: ({ signal }) => drawCodes(items.map(({ code }) => code), signal),
    enabled: items.length > 0,
    staleTime: Infinity,
  })
  const what = isPlaces ? 'storage location' : 'part'
  return (
    <Page>
      <div className="print:hidden">
        <PageHeader
          title={isPlaces ? 'Labels for storage locations' : 'Labels for parts'}
          text="Print them on label sheets or a label printer, and stick them on bags, boxes and drawers. Scan one in the parts list to open the part or the location."
        >
          <Button onClick={() => window.print()} disabled={!codes.data}>
            <PrinterIcon /> Print
          </Button>
        </PageHeader>
      </div>
      <div className="flex flex-wrap items-center gap-4 text-sm print:hidden">
        <div className="w-72">
          <NativeSelect aria-label="Label size" value={sizeKey} onChange={(event) => setSizeKey(event.target.value)}>
            {SIZES.map(({ key, name }) => (
              <NativeSelectOption key={key} value={key}>
                {name}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </div>
        {!isPlaces && (
          <label className="flex items-center gap-2">
            <Checkbox checked={withLocation} onCheckedChange={(checked) => setWithLocation(checked === true)} /> With the storage location
          </label>
        )}
        <span className="text-muted-foreground" role="status">
          {count(items.length, what)}
        </span>
      </div>
      <Problem error={error ?? codes.error} />
      {!data && !error && <LoadingRows label="Loading the labels" />}
      {data && !items.length && <p className="text-sm text-muted-foreground">There is nothing to make a label for. Choose parts in the list, or give parts a location.</p>}
      <LabelSheets items={items} codes={codes.data} size={size} />
      {/* Printed from a copy at the top of the page, so that nothing around it widens the page and shrinks the labels. */}
      {createPortal(<LabelSheets items={items} codes={codes.data} size={size} isCopy />, document.body)}
    </Page>
  )
}

function LabelSheets({ items, codes, size, isCopy = false }: { items: Item[]; codes?: string[]; size: LabelSize; isCopy?: boolean }) {
  return (
    <div className={isCopy ? 'print-copy' : cn('min-w-0 overflow-x-auto print:hidden', size.isRoll ? 'grid justify-start gap-[2mm]' : 'space-y-[2mm]')} data-roll={size.isRoll || undefined} aria-label={isCopy ? undefined : 'Labels'} aria-hidden={isCopy || undefined}>
      {sheets(
        items.map((item, index) => ({ item, index })),
        size,
      ).map((sheet, number) => (
        <div
          key={number}
          className="label-sheet grid justify-start gap-[2mm]"
          style={
            {
              gridTemplateColumns: `repeat(${size.columns || 1}, ${size.width}mm)`,
              // On paper, the labels are where those of a real sheet are. The printed page has no margin of its own.
              '--label-top': `${size.top}mm`,
              '--label-left': `${size.left}mm`,
              '--label-gap': `${size.gap}mm`,
            } as CSSProperties
          }
        >
          {sheet.map(({ item, index }) => (
            <div
              key={item.code}
              aria-label={isCopy ? undefined : `Label of ${item.title}`}
              className="flex items-center gap-[1.5mm] overflow-hidden rounded-sm border border-dashed border-border bg-white p-[1.5mm] text-black print:rounded-none print:border-transparent"
              style={{ width: `${size.width}mm`, height: `${size.height}mm`, breakInside: 'avoid' }}
            >
              {codes?.[index] ? (
                <img src={codes[index]} alt={isCopy ? '' : `Code of ${item.title}`} className="aspect-square h-full shrink-0" />
              ) : (
                <span className="aspect-square h-full shrink-0 animate-pulse bg-neutral-200" aria-hidden />
              )}
              <LabelText item={item} size={size} />
            </div>
          ))}
        </div>
      ))}
    </div>
  )
}

function LabelText({ item, size }: { item: Item; size: LabelSize }) {
  const { font, titleFont, titleLines, detailLines } = labelText(item.title, size)
  return (
    <span className="max-h-full min-w-0 overflow-hidden leading-tight" style={{ fontSize: `${font}mm` }}>
      <b className="line-clamp-3 font-semibold break-all" style={{ fontSize: `${titleFont}mm`, WebkitLineClamp: titleLines }}>
        {item.title}
      </b>
      {item.lines.map((line, index) => (
        <span key={index} className="line-clamp-1 wrap-anywhere" style={{ WebkitLineClamp: index ? 1 : detailLines }}>
          {line}
        </span>
      ))}
    </span>
  )
}
