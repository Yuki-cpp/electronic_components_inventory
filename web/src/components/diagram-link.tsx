/** What a new line between two blocks is, and which chips it joins. */
import { useId, useState } from 'react'

import { BusyButton, Problem } from '@/components/common'
import { LabeledField } from '@/components/part-fields'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select'
import { request } from '@/lib/api'
import { chipsOf, LINK_KINDS, planConnection, type Block, type BlockLink, type Connection, type LinkKind } from '@/lib/diagram'
import { useChange } from '@/lib/queries'
import type { ProjectLine } from '@/lib/types'

interface Props {
  project: string
  ends: [Block, Block]
  blocks: Block[]
  lines: Map<number, ProjectLine>
  connections: Connection[]
  /** The planned line that this gives its chips. */
  planned?: BlockLink
  onClose: () => void
}

const LATER = ''

export function LinkDialog({ project, ends, blocks, lines, connections, planned, onClose }: Props) {
  const form = useId()
  const [kind, setKind] = useState<LinkKind>(planned?.kind ?? guessKind(ends))
  const [label, setLabel] = useState(planned?.label ?? '')
  const choices = ends.map((block) => chipsOf(block, blocks, lines))
  const [chosen, setChosen] = useState<string[]>(() => choices.map(([first]) => (first?.isChip ? first.key : LATER)))
  const chips = chosen.map((key, index) => choices[index].find((chip) => chip.key === key))
  const isBus = kind !== 'power'
  const plan = isBus && chips[0] && chips[1] ? planConnection(connections, kind, label.trim(), [chips[0], chips[1]]) : null
  const save = useChange(
    async () => {
      if (plan) {
        const path = `projects/${project}/connections`
        if (plan.isDone) {
          // They are on one bus already, so there is nothing left to add.
        } else if (plan.join) {
          for (const { line_id, piece, role } of plan.parts) {
            await request(`${path}/${plan.join.id}/parts/${line_id}/${piece}`, { method: 'PUT', body: { role } })
          }
        } else {
          await request(path, { method: 'POST', body: { name: plan.name, kind, parts: plan.parts } })
        }
        if (planned) await request(`projects/${project}/blocks/links/${planned.id}`, { method: 'DELETE' })
      } else if (planned) {
        await request(`projects/${project}/blocks/links/${planned.id}`, { method: 'PATCH', body: { kind, label } })
      } else {
        await request(`projects/${project}/blocks/links`, { method: 'POST', body: { from_block: ends[0].id, to_block: ends[1].id, kind, label } })
      }
    },
    { quiet: true, onSuccess: onClose },
  )
  return (
    <Dialog open onOpenChange={(isOpen) => !isOpen && onClose()}>
      <DialogContent className="max-h-[90svh] overflow-y-auto" onInteractOutside={(event) => event.preventDefault()}>
        <DialogHeader>
          <DialogTitle className="wrap-anywhere">
            Link {ends[0].name} and {ends[1].name}
          </DialogTitle>
          <DialogDescription>You can draw a line before you know its chips, and choose them later.</DialogDescription>
        </DialogHeader>
        <form
          id={form}
          className="space-y-4"
          onSubmit={(event) => {
            event.preventDefault()
            save.mutate()
          }}
        >
          <Problem error={save.error} />
          <div className="grid gap-4 sm:grid-cols-2">
            <LabeledField label="Kind">
              {(id) => (
                <NativeSelect id={id} className="pointer-coarse:h-11" value={kind} onChange={(event) => setKind(event.target.value as LinkKind)}>
                  {Object.entries(LINK_KINDS).map(([key, text]) => (
                    <NativeSelectOption key={key} value={key}>
                      {text}
                    </NativeSelectOption>
                  ))}
                </NativeSelect>
              )}
            </LabeledField>
            <LabeledField label="Name" optional>
              {(id) => <Input id={id} maxLength={60} autoComplete="off" className="pointer-coarse:h-11" value={label} onChange={(event) => setLabel(event.target.value)} />}
            </LabeledField>
          </div>
          {isBus && choices.every((list) => list.length > 0) && (
            <div className="grid gap-4 sm:grid-cols-2">
              {ends.map((block, index) => (
                <LabeledField key={block.id} label={`Chip in ${block.name}`}>
                  {(id) => (
                    <NativeSelect id={id} className="pointer-coarse:h-11" value={chosen[index]} onChange={(event) => setChosen(chosen.map((old, at) => (at === index ? event.target.value : old)))}>
                      <NativeSelectOption value={LATER}>Choose later</NativeSelectOption>
                      {choices[index].map(({ key, name }) => (
                        <NativeSelectOption key={key} value={key}>
                          {name}
                        </NativeSelectOption>
                      ))}
                    </NativeSelect>
                  )}
                </LabeledField>
              ))}
            </div>
          )}
          <p className="text-sm text-muted-foreground">
            {kind === 'power'
              ? 'A plan only. Which block supplies which is drawn by itself from the rails under Power.'
              : plan?.isDone
                ? `Both are on ${plan.join!.name || LINK_KINDS[kind]} already.`
                : plan?.join
                  ? `Joins ${plan.join.name || LINK_KINDS[kind]}, which one of them is on already.`
                  : plan
                    ? 'This goes to the connections of the project, where the app checks it.'
                    : 'A plan only, until you choose a chip in both blocks.'}
          </p>
        </form>
        <DialogFooter>
          <Button type="button" variant="outline" className="pointer-coarse:h-11" onClick={onClose}>
            Cancel
          </Button>
          <BusyButton type="submit" form={form} className="pointer-coarse:h-11" busy={save.isPending}>
            {planned ? 'Save' : 'Link them'}
          </BusyButton>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

const guessKind = (ends: [Block, Block]): LinkKind =>
  ends.some(({ kind }) => kind === 'power') ? 'power' : ends.some(({ kind }) => kind === 'sensor') ? 'i2c' : ends.some(({ kind }) => kind === 'display' || kind === 'storage' || kind === 'radio') ? 'spi' : 'other'
