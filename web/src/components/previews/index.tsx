/** Pictures of a part's KiCad files. This and everything it uses is only loaded once it comes into view. */
import { Maximize2Icon, Move3dIcon } from 'lucide-react'
import { lazy, Suspense, useState } from 'react'
import { Link } from 'react-router'

import { Segmented } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/components/ui/dialog'
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select'
import { useDrawing } from '@/lib/preview-queries'
import { useApp } from '@/lib/queries'
import type { FileKind, Part } from '@/lib/types'
import Drawing from './drawing'
import { Failure, Waiting } from './states'

const ModelPreview = lazy(() => import('./model-preview'))

export default function Previews({ part }: { part: Part }) {
  const { file_kinds } = useApp()
  const kinds = file_kinds.filter(({ key }) => part.cad[key])
  const [chosen, setChosen] = useState<FileKind | null>(null)
  const [isLarge, setIsLarge] = useState(false)
  // A 3D model takes more work, so it waits until it is asked for.
  const kind = kinds.find(({ key }) => key === chosen)?.key ?? kinds.find(({ key }) => key !== 'model')?.key
  const label = kinds.find(({ key }) => key === kind)?.label ?? ''
  const tabs = (
    <Segmented
      label="Preview"
      value={kind ?? ''}
      options={kinds.map(({ key, label: text }) => ({ value: key as string, label: text }))}
      onChange={(value) => setChosen(value as FileKind)}
    />
  )
  const preview = kind && <Preview key={kind} part={part} kind={kind} isLarge={isLarge} />
  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between gap-2">
        {tabs}
        <Button variant="ghost" size="icon" aria-label="Enlarge the preview" disabled={!kind} onClick={() => setIsLarge(true)}>
          <Maximize2Icon />
        </Button>
      </div>
      <div className="h-64 overflow-hidden rounded-lg border">
        {isLarge ? null : (
          preview || (
            <div className="grid size-full place-items-center">
              <Button variant="outline" onClick={() => setChosen('model')}>
                Show the 3D model
              </Button>
            </div>
          )
        )}
      </div>
      {kind === 'model' && part.cad.footprint && (
        <Button asChild variant="outline" size="sm" className="pointer-coarse:h-10">
          <Link to={`/parts/model?${new URLSearchParams({ id: part.id })}`}>
            <Move3dIcon /> Adjust position
          </Link>
        </Button>
      )}
      <Dialog open={isLarge} onOpenChange={setIsLarge}>
        <DialogContent className="flex h-[90dvh] flex-col gap-3 p-4 sm:max-w-[min(90vw,75rem)]">
          <DialogTitle className="pr-8 leading-snug wrap-anywhere">{part.id}</DialogTitle>
          <DialogDescription className="sr-only">
            {label} of {part.id}
          </DialogDescription>
          <div className="flex">{tabs}</div>
          <div className="min-h-0 flex-1 overflow-hidden rounded-lg border">{preview}</div>
        </DialogContent>
      </Dialog>
    </div>
  )
}

interface PreviewProps {
  part: Part
  kind: FileKind
  isLarge: boolean
}

function Preview(props: PreviewProps) {
  if (props.kind !== 'model') return <DrawingPreview {...props} kind={props.kind} />
  return (
    <Suspense fallback={<Waiting>Loading the 3D viewer…</Waiting>}>
      <ModelPreview part={props.part} isLarge={props.isLarge} />
    </Suspense>
  )
}

function DrawingPreview({ part, kind, isLarge }: PreviewProps & { kind: 'symbol' | 'footprint' }) {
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
