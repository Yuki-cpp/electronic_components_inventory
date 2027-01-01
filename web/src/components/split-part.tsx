/** Splitting the pieces of a part over several panels of the power page, so that each can be on another rail. */
import { MergeIcon, SplitIcon } from 'lucide-react'
import { useRef, useState } from 'react'
import { toast } from 'sonner'

import { BusyButton, ConfirmDialog, Problem } from '@/components/common'
import { LabeledField } from '@/components/part-fields'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select'
import { joinParts, railTree, splitPart, type Load, type Rail } from '@/lib/power'
import { useChange } from '@/lib/queries'

const BUTTON = 'h-7 pointer-coarse:h-10'

interface SplitProps {
  project: string
  rails: Rail[]
  load: Load
  name: string
  /** Without an input, such as for a battery, there is no rail to choose. */
  hasInput: boolean
  /** With the line of the new pieces. */
  onDone: (line: number) => void
}

export function SplitButton(props: SplitProps) {
  const [isOpen, setIsOpen] = useState(false)
  return (
    <>
      <Button variant="ghost" size="sm" className={BUTTON} aria-label={`Split ${props.name}`} title="Put some of its pieces on another rail" onClick={() => setIsOpen(true)}>
        <SplitIcon /> Split
      </Button>
      {isOpen && <SplitDialog {...props} onClose={() => setIsOpen(false)} />}
    </>
  )
}

function SplitDialog({ project, rails, load, name, hasInput, onDone, onClose }: SplitProps & { onClose: () => void }) {
  const [input] = load.inputs
  // Not a rail that the part makes itself. The server refuses those further behind it.
  const choices = railTree(rails).filter(({ rail }) => rail.line_id !== load.line_id)
  const [pieces, setPieces] = useState('1')
  const [rail, setRail] = useState(() => String(choices.find(({ rail: { id } }) => id !== input?.rail_id)?.rail.id ?? input?.rail_id ?? ''))
  const split = useChange(
    () => splitPart(project, load.line_id, { pieces, ...(hasInput && { rail_id: rail, input: input.key }) }),
    { quiet: true },
  )
  const done = useRef<number | null>(null)
  const most = load.pieces - 1
  const left = load.pieces - Number(pieces)
  return (
    <Dialog open onOpenChange={(isOpen) => !isOpen && onClose()}>
      <DialogContent
        className="sm:max-w-md"
        onCloseAutoFocus={(event) => {
          if (done.current === null) return
          // On to the new panel, rather than back to the button. Before this, the dialog holds the focus.
          event.preventDefault()
          onDone(done.current)
        }}
      >
        <form
          className="grid gap-4"
          onSubmit={(event) => {
            event.preventDefault()
            split.mutate(undefined, {
              onSuccess: ({ id }) => {
                done.current = id
                onClose()
              },
            })
          }}
        >
          <DialogHeader>
            <DialogTitle>Split {name}</DialogTitle>
            <DialogDescription>
              Some of the {load.pieces.toLocaleString('en-US')} pieces get a panel of their own, with their own rail and currents. They are a line of their own in the parts
              list too. The project still needs as many in total.
            </DialogDescription>
          </DialogHeader>
          <div className="grid gap-3 sm:grid-cols-2">
            <LabeledField label={`Pieces to split off, up to ${most.toLocaleString('en-US')}`}>
              {(id) => (
                <Input id={id} type="number" required min={1} max={most} step={1} className="pointer-coarse:h-11" value={pieces} onChange={(event) => setPieces(event.target.value)} />
              )}
            </LabeledField>
            {hasInput && rails.length > 0 && (
              <LabeledField label={input.key && load.inputs.length > 1 ? `Their rail for ${input.label}` : 'Their rail'}>
                {(id) => (
                  <NativeSelect id={id} className="pointer-coarse:h-11" value={rail} onChange={(event) => setRail(event.target.value)}>
                    <NativeSelectOption value="">Choose later</NativeSelectOption>
                    {choices.map(({ rail: { id: value, name: label } }) => (
                      <NativeSelectOption key={value} value={value}>
                        {label}
                      </NativeSelectOption>
                    ))}
                  </NativeSelect>
                )}
              </LabeledField>
            )}
          </div>
          <Problem error={split.error} />
          <DialogFooter>
            <Button type="button" variant="outline" className="pointer-coarse:h-11" onClick={onClose}>
              Cancel
            </Button>
            <BusyButton type="submit" className="pointer-coarse:h-11" busy={split.isPending}>
              {left > 0 && Number(pieces) > 0 ? `Split into ${left.toLocaleString('en-US')} and ${Number(pieces).toLocaleString('en-US')}` : 'Split'}
            </BusyButton>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

/** Puts the pieces of a panel back on the first one with the same part. */
export function JoinButton({ project, load, name, first, onDone }: { project: string; load: Load; name: string; first: Load; onDone: (line: number) => void }) {
  const [isOpen, setIsOpen] = useState(false)
  const join = useChange(() => joinParts(project, first.line_id, load.line_id), {
    // Here, because this button goes away with its panel.
    onSuccess: ({ message }) => {
      toast.success(message)
      onDone(first.line_id)
    },
  })
  return (
    <>
      <Button variant="ghost" size="sm" className={BUTTON} aria-label={`Join ${name} with group 1`} title="Put these pieces back with the others" onClick={() => setIsOpen(true)}>
        <MergeIcon /> Join
      </Button>
      <ConfirmDialog
        open={isOpen}
        title={`Join ${name} with group 1?`}
        text="These pieces get the rails and currents of group 1. What is set here is lost."
        action="Join them"
        busy={join.isPending}
        onConfirm={() => join.mutate(undefined, { onSettled: () => setIsOpen(false) })}
        onClose={() => setIsOpen(false)}
      />
    </>
  )
}
