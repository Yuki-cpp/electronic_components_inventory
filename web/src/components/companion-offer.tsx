/** After parts went into a project: offers the parts that they need around them. */
import { CheckIcon, PlusIcon } from 'lucide-react'
import { useId, useState } from 'react'
import { useNavigate } from 'react-router'
import { toast } from 'sonner'

import { BusyButton, StockNumber } from '@/components/common'
import { ValueAndSpecs } from '@/components/part-marks'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select'
import { request } from '@/lib/api'
import { missingFor, toAdd, type CompanionGroup, type NeededCompanion, type NewLine } from '@/lib/companions'
import { useChange } from '@/lib/queries'
import { count } from '@/lib/text'

export interface Offer {
  project: number | string
  groups: CompanionGroup[]
  /** The block of the diagram that the parts went in, so that their companions do too. */
  block?: number
}

interface Added {
  project: number | string
  parts: NewLine[]
}

const send = ({ project, parts }: Added) =>
  request<{ message: string; ids: number[] }>(`projects/${project}/parts`, { method: 'POST', body: { parts } })

/** Adds parts to a project. onDone then gets what they need around them and the project does not have, if anything. */
export function useAddParts({ canOpen, onDone }: { canOpen?: boolean; onDone?: (offer: Offer | null) => void } = {}) {
  const navigate = useNavigate()
  return useChange(
    async ({ project, parts }: Added) => {
      const { message, ids } = await send({ project, parts })
      // The parts are added already, so a problem with their companions is not one of adding them.
      const found = await request<{ parts: CompanionGroup[] }>(`projects/${project}/companions`).catch(() => null)
      return { message, project, block: parts[0]?.block_id, groups: missingFor(found?.parts ?? [], ids) }
    },
    {
      onSuccess: ({ message, project, groups, block }) => {
        toast.success(message, canOpen ? { action: { label: 'Open project', onClick: () => void navigate(`/projects/${project}`) } } : undefined)
        onDone?.(groups.length ? { project, groups, block } : null)
      },
    },
  )
}

const BUY = ''

export function CompanionOffer({ offer: { project, groups, block }, onClose }: { offer: Offer; onClose: () => void }) {
  const [left, setLeft] = useState<Set<string>>(new Set())
  const [picks, setPicks] = useState<Record<string, string>>({})
  const add = useChange((parts: NewLine[]) => send({ project, parts }), {
    onSuccess: ({ message }) => {
      toast.success(message)
      onClose()
    },
  })
  const rows = groups.flatMap((group) =>
    group.companions.map((companion) => {
      const id = `${group.line_id} ${companion.key}`
      return { id, group, companion, pick: picks[id] ?? companion.choices[0]?.id ?? BUY }
    }),
  )
  const chosen = rows.filter(({ id }) => !left.has(id))
  const names = groups.map(({ part_number }) => part_number)
  const toggle = (id: string, isOn: boolean) => {
    const next = new Set(left)
    if (isOn) next.delete(id)
    else next.add(id)
    setLeft(next)
  }
  return (
    <Dialog open onOpenChange={(isOpen) => !isOpen && onClose()}>
      <DialogContent className="flex max-h-[90svh] flex-col sm:max-w-2xl" onInteractOutside={(event) => event.preventDefault()}>
        <DialogHeader>
          <DialogTitle>{names.length === 1 ? `Parts that go with ${names[0]}` : 'Parts that go with them'}</DialogTitle>
          <DialogDescription>
            {names.length === 1 ? 'It is' : 'They are'} in the project now. Choose what else to add. What you leave out stays listed under Companions.
          </DialogDescription>
        </DialogHeader>
        <form
          className="flex min-h-0 flex-col gap-4"
          onSubmit={(event) => {
            event.preventDefault()
            add.mutate(chosen.map(({ group, companion, pick }) => ({ ...toAdd(group, companion, pick || undefined), block_id: block })))
          }}
        >
          <div className="-mx-1 min-h-0 space-y-4 overflow-y-auto px-1">
            {groups.map((group) => (
              <section key={group.line_id} aria-label={`For ${group.part_number}`} className="space-y-2">
                {groups.length > 1 && <h3 className="text-sm font-semibold wrap-anywhere">For {group.part_number}</h3>}
                <ul className="divide-y rounded-lg border">
                  {rows
                    .filter((row) => row.group === group)
                    .map(({ id, companion, pick }) => (
                      <Row
                        key={id}
                        companion={companion}
                        pick={pick}
                        isOn={!left.has(id)}
                        onToggle={(isOn) => toggle(id, isOn)}
                        onPick={(part) => setPicks({ ...picks, [id]: part })}
                      />
                    ))}
                </ul>
              </section>
            ))}
          </div>
          <DialogFooter>
            <Button type="button" variant="outline" className="pointer-coarse:h-11" onClick={onClose}>
              Not now
            </Button>
            <BusyButton type="submit" className="pointer-coarse:h-11" busy={add.isPending} disabled={!chosen.length}>
              <PlusIcon /> Add {count(chosen.length, 'companion')}
            </BusyButton>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

interface RowProps {
  companion: NeededCompanion
  pick: string
  isOn: boolean
  onToggle: (isOn: boolean) => void
  onPick: (part: string) => void
}

function Row({ companion, pick, isOn, onToggle, onPick }: RowProps) {
  const field = useId()
  const part = companion.choices.find(({ id }) => id === pick)
  return (
    <li className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-2 p-3 text-sm">
      <Checkbox id={field} className="mt-0.5" checked={isOn} onCheckedChange={(checked) => onToggle(checked === true)} />
      <label htmlFor={field} className="min-w-0">
        <span className="block wrap-anywhere">
          <span className="text-muted-foreground">{companion.short.toLocaleString('en-US')} × </span>
          <b className="font-semibold">{companion.text}</b>
        </span>
        <span className="block text-xs text-muted-foreground wrap-anywhere">{companion.purpose}</span>
      </label>
      {isOn && (
        <div className="col-start-2 min-w-0 space-y-1.5">
          {companion.choices.length > 0 ? (
            <>
              <NativeSelect className="pointer-coarse:h-11" aria-label={`Part for ${companion.text}`} value={pick} onChange={(event) => onPick(event.target.value)}>
                {companion.choices.map((one) => (
                  <NativeSelectOption key={one.id} value={one.id}>
                    {one.id} ({one.quantity.toLocaleString('en-US')} in stock)
                  </NativeSelectOption>
                ))}
                <NativeSelectOption value={BUY}>None of these, I will buy one</NativeSelectOption>
              </NativeSelect>
              {part && (
                <p className="flex items-center justify-between gap-3 text-xs">
                  <span className="min-w-0 wrap-anywhere">
                    <ValueAndSpecs part={part} />
                    {part.location && <span className="text-muted-foreground"> · {part.location}</span>}
                  </span>
                  <StockNumber quantity={part.quantity} isLow={part.is_low} minimum={part.minimum_quantity} />
                </p>
              )}
              {part && part.unchecked.length > 0 && <p className="text-xs text-warning">Not filled in, so check: {part.unchecked.join(', ')}</p>}
              {companion.choices.length > 1 && (
                <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
                  <CheckIcon className="size-3.5" aria-hidden /> {companion.choices.length} parts in stock suit
                </p>
              )}
            </>
          ) : (
            <p className="text-xs text-warning">Not in your stock, so it is added as a part to buy.</p>
          )}
        </div>
      )}
    </li>
  )
}
