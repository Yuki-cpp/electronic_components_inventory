/** The symbol or footprint of a part. */
import { useState } from 'react'

import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select'
import { useDrawing } from '@/lib/preview-queries'
import type { Part } from '@/lib/types'
import Drawing from './drawing'
import { Failure, Waiting } from './states'

interface Props {
  part: Part
  kind: 'symbol' | 'footprint'
  isLarge?: boolean
}

export default function DrawingPreview({ part, kind, isLarge = false }: Props) {
  const [unit, setUnit] = useState(0)
  const { data, error } = useDrawing(part, kind)
  if (error) return <Failure error={error} />
  if (!data) return <Waiting>{`Loading the ${kind}…`}</Waiting>
  const view = data.views[unit] ?? data.views[0]
  return (
    <div className="flex size-full flex-col">
      {data.views.length > 1 && (
        <NativeSelect aria-label="Unit of the symbol" value={unit} onChange={(event) => setUnit(Number(event.target.value))} className="m-2">
          {data.views.map(({ name }, index) => (
            <NativeSelectOption key={index} value={index}>
              {name}
            </NativeSelectOption>
          ))}
        </NativeSelect>
      )}
      <div className="min-h-0 flex-1">
        <Drawing key={unit} view={view} kind={kind} label={`${kind === 'symbol' ? 'Symbol' : 'Footprint'} of ${part.id}`} isLarge={isLarge} />
      </div>
    </div>
  )
}
