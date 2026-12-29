/** Moving, turning and scaling a part's 3D model on its footprint, like in KiCad. */
import { MinusIcon, PlusIcon } from 'lucide-react'
import { useId, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'
import { toast } from 'sonner'

import { BusyButton, LoadingRows, Page, PageHeader, Problem } from '@/components/common'
import ModelPreview from '@/components/previews/model-preview'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { request } from '@/lib/api'
import { PLACEMENT_GROUPS as GROUPS, readNumber, round, stepBy } from '@/lib/placement'
import { usedSource, usePlacement } from '@/lib/preview-queries'
import { useChange, usePart } from '@/lib/queries'
import { detailsUrl } from '@/lib/text'
import type { Part, Placement } from '@/lib/types'

const AXES = ['X', 'Y', 'Z']
type Fields = Record<keyof Placement, string[]>

const toFields = ({ offset, rotate, scale }: Placement): Fields => ({
  offset: offset.map((value) => String(round(value))),
  rotate: rotate.map((value) => String(round(value))),
  scale: scale.map((value) => String(round(value))),
})

export default function AdjustModelPage() {
  const id = useSearchParams()[0].get('id') ?? ''
  const { data, error } = usePart(id)
  return (
    <Page>
      <PageHeader title="Adjust the 3D model" text={<Link to={detailsUrl(id)}>{id}</Link>} />
      <Problem error={error} />
      {data ? (
        data.part.cad.model && data.part.cad.footprint ? (
          <Loaded part={data.part} />
        ) : (
          <Problem error={['This part needs a footprint and a 3D model. Add them in its details first.']} />
        )
      ) : (
        !error && <LoadingRows label="Loading the part" />
      )}
    </Page>
  )
}

function Loaded({ part }: { part: Part }) {
  const { data, error } = usePlacement(part)
  if (error) return <Problem error={error} />
  if (!data) return <LoadingRows label="Loading the placement" />
  return <Editor part={part} saved={data.placement} supplied={data.supplied} />
}

function Editor({ part, saved, supplied }: { part: Part; saved: Placement; supplied: Placement }) {
  const navigate = useNavigate()
  const [fields, setFields] = useState(() => toFields(saved))
  // The picture follows every valid number, and stays as it is while one is being typed.
  const [placement, setPlacement] = useState(saved)
  const leave = ({ message }: { message: string }) => {
    toast.success(message)
    void navigate(detailsUrl(part.id))
  }
  const query = { id: part.id, source: usedSource(part) }
  const save = useChange(
    () => request<{ message: string }>('part/placement', { method: 'PUT', query, body: placement }),
    { onSuccess: leave },
  )
  const reset = useChange(() => request<{ message: string }>('part/placement', { method: 'DELETE', query }), { onSuccess: leave })

  const change = (key: keyof Placement, axis: number, text: string) => {
    const group = GROUPS.find((item) => item.key === key)!
    setFields((old) => ({ ...old, [key]: old[key].with(axis, text) }))
    const value = readNumber(text, group.low, group.high)
    if (value !== null) setPlacement((old) => ({ ...old, [key]: old[key].with(axis, value) }))
  }
  const isValid = GROUPS.every(({ key, low, high }) => fields[key].every((text) => readNumber(text, low, high) !== null))
  const isBusy = save.isPending || reset.isPending
  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_22rem]">
      {/* On a phone it stays in view while the numbers are changed. */}
      <div className="sticky top-16 z-10 h-[40dvh] min-h-64 overflow-hidden rounded-lg border bg-background lg:h-[70dvh]">
        <ModelPreview part={part} isLarge placement={placement} />
      </div>
      <form
        aria-label="Placement of the 3D model"
        className="space-y-5"
        onSubmit={(event) => {
          event.preventDefault()
          if (isValid) save.mutate()
        }}
      >
        {GROUPS.map((group) => (
          <fieldset key={group.key} className="space-y-2">
            <legend className="text-sm font-semibold">{group.title}</legend>
            {AXES.map((axis, index) => (
              <Stepper
                key={axis}
                axis={axis}
                name={`${group.name} ${axis}`}
                text={fields[group.key][index]}
                isWrong={readNumber(fields[group.key][index], group.low, group.high) === null}
                onChange={(text) => change(group.key, index, text)}
                onStep={(direction) =>
                  change(group.key, index, String(stepBy(placement[group.key][index], direction * group.step, group)))
                }
              />
            ))}
          </fieldset>
        ))}
        <div className="flex flex-wrap gap-2">
          <BusyButton type="submit" className="pointer-coarse:h-11" busy={save.isPending} disabled={!isValid || isBusy}>
            Save
          </BusyButton>
          <Button asChild variant="outline" className="pointer-coarse:h-11">
            <Link to={detailsUrl(part.id)}>Cancel</Link>
          </Button>
          <BusyButton
            variant="ghost"
            className="pointer-coarse:h-11"
            busy={reset.isPending}
            disabled={isBusy || JSON.stringify(saved) === JSON.stringify(supplied)}
            onClick={() => reset.mutate()}
          >
            Use the supplier’s placement
          </BusyButton>
        </div>
        <p className="text-xs text-muted-foreground">
          The numbers mean the same as in KiCad. The KiCad library you download uses them too. Adding a new footprint or 3D
          model starts over.
        </p>
      </form>
    </div>
  )
}

function Stepper({
  axis,
  name,
  text,
  isWrong,
  onChange,
  onStep,
}: {
  axis: string
  name: string
  text: string
  isWrong: boolean
  onChange: (text: string) => void
  onStep: (direction: 1 | -1) => void
}) {
  const id = useId()
  return (
    <div className="flex items-center gap-2">
      <label htmlFor={id} className="w-5 text-sm text-muted-foreground" aria-label={name}>
        {axis}
      </label>
      <Button type="button" variant="outline" size="icon" className="pointer-coarse:size-11" aria-label={`Decrease ${name}`} onClick={() => onStep(-1)}>
        <MinusIcon />
      </Button>
      <Input
        id={id}
        inputMode="text"
        autoComplete="off"
        aria-label={name}
        aria-invalid={isWrong}
        className="min-w-0 flex-1 text-center tabular-nums pointer-coarse:h-11"
        value={text}
        onChange={(event) => onChange(event.target.value)}
      />
      <Button type="button" variant="outline" size="icon" className="pointer-coarse:size-11" aria-label={`Increase ${name}`} onClick={() => onStep(1)}>
        <PlusIcon />
      </Button>
    </div>
  )
}
