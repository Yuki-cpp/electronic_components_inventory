/** The dialogs of a connection: its name, kind and chips, and how one chip is on it. */
import { useState } from 'react'
import { toast } from 'sonner'

import { BusyButton, Problem } from '@/components/common'
import { LabeledField } from '@/components/part-fields'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { FieldDescription } from '@/components/ui/field'
import { Input } from '@/components/ui/input'
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select'
import { PartValuesForm } from '@/components/values-form'
import { request } from '@/lib/api'
import { suggestChips, toChips, type ConnectedChip, type Connection, type ConnectionKind, type Connections } from '@/lib/connections'
import { useChange, usePartData } from '@/lib/queries'

/** Without a connection, it adds one. */
export function ConnectionForm({ project, data, connection, onClose }: { project: string; data: Connections; connection?: Connection; onClose: () => void }) {
  const [name, setName] = useState(connection?.name ?? '')
  const [kind, setKind] = useState<ConnectionKind>(connection?.kind ?? 'i2c')
  // The chips that the user ticked. Until then, those that suit the kind.
  const [ticked, setTicked] = useState<number[] | null>(null)
  const chosen = ticked ?? suggestChips(kind, data.parts)
  const parts = data.parts.filter(({ is_passive }) => !is_passive)
  const label = (value: string) => data.kinds.find((one) => one.value === value)?.label ?? ''
  const save = useChange(
    () =>
      request<{ message: string }>(`projects/${project}/connections${connection ? `/${connection.id}` : ''}`, {
        method: connection ? 'PATCH' : 'POST',
        // A name that is only that of its old kind follows the new one.
        body: { name: connection && name === label(connection.kind) ? '' : name, kind, ...(connection ? {} : { parts: toChips(kind, data.parts, chosen) }) },
      }),
    {
      quiet: true,
      onSuccess: ({ message }) => {
        toast.success(message)
        onClose()
      },
    },
  )
  return (
    <Dialog open onOpenChange={(isOpen) => !isOpen && onClose()}>
      <DialogContent className="max-h-[90svh] overflow-y-auto" onInteractOutside={(event) => event.preventDefault()}>
        <DialogHeader>
          <DialogTitle>{connection ? `Change ${connection.name}` : 'New connection'}</DialogTitle>
          <DialogDescription>{connection ? 'Its chips stay on it.' : 'Choose what connects the chips, and which ones.'}</DialogDescription>
        </DialogHeader>
        <form
          className="space-y-5"
          onSubmit={(event) => {
            event.preventDefault()
            save.mutate()
          }}
        >
          <Problem error={save.error} />
          <div className="grid gap-5 sm:grid-cols-2">
            <LabeledField label="Kind">
              {(id) => (
                <NativeSelect id={id} value={kind} onChange={(event) => setKind(event.target.value as ConnectionKind)}>
                  {data.kinds.map(({ value, label }) => (
                    <NativeSelectOption key={value} value={value}>
                      {label}
                    </NativeSelectOption>
                  ))}
                </NativeSelect>
              )}
            </LabeledField>
            <LabeledField label="Name" optional>
              {(id) => <Input id={id} autoComplete="off" maxLength={60} placeholder={label(kind)} value={name} onChange={(event) => setName(event.target.value)} />}
            </LabeledField>
          </div>
          {!connection && (
            <fieldset className="space-y-2">
              <legend className="mb-2 text-sm font-medium">Chips on it</legend>
              {!parts.length && <p className="text-sm text-muted-foreground">The project has no chips yet. Add them to its parts, and then here.</p>}
              <div className="max-h-64 space-y-1 overflow-y-auto">
                {parts.map((part) => (
                  <label key={part.line_id} className="flex items-start gap-3 rounded-md px-2 py-1.5 text-sm hover:bg-muted pointer-coarse:py-3">
                    <Checkbox
                      className="mt-0.5"
                      checked={chosen.includes(part.line_id)}
                      onCheckedChange={(isOn) => setTicked(isOn === true ? [...chosen, part.line_id] : chosen.filter((line) => line !== part.line_id))}
                    />
                    <span className="min-w-0">
                      <span className="wrap-anywhere">
                        {part.pieces > 1 && <span className="text-muted-foreground">{part.pieces.toLocaleString('en-US')} × </span>}
                        {part.part_number}
                      </span>
                      <span className="block text-xs text-muted-foreground wrap-anywhere">{part.description}</span>
                    </span>
                  </label>
                ))}
              </div>
            </fieldset>
          )}
          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose}>
              Cancel
            </Button>
            <BusyButton type="submit" busy={save.isPending}>
              {connection ? 'Save' : 'Add the connection'}
            </BusyButton>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

interface ChipProps {
  project: string
  data: Connections
  connection: Connection
  chip: ConnectedChip
  onClose: () => void
}

export function ChipForm({ project, data, connection, chip, onClose }: ChipProps) {
  const path = `projects/${project}/connections/${connection.id}/parts/${chip.line_id}/${chip.piece}`
  const part = data.parts.find(({ line_id }) => line_id === chip.line_id)
  const [showsValues, setShowsValues] = useState(false)
  const [values, setValues] = useState({
    role: chip.role,
    address: chip.address,
    voltage_v: chip.voltage_v ?? '',
    input_key: chip.input_key,
    through_id: chip.through_id === null ? '' : String(chip.through_id),
    channel: String(chip.channel),
  })
  const set = (more: Partial<typeof values>) => setValues((old) => ({ ...old, ...more }))
  const roles = data.kinds.find(({ value }) => value === connection.kind)?.roles ?? []
  const hasAddress = connection.kind === 'i2c' && values.role === 'device'
  const between = data.parts.filter(({ line_id, is_passive }) => line_id !== chip.line_id && !is_passive)
  const channels = between.find(({ line_id }) => String(line_id) === values.through_id)?.channels ?? 0
  const save = useChange(() => request<{ message: string }>(path, { method: 'PUT', body: values }), { quiet: true, onSuccess: onClose })
  const remove = useChange(() => request<{ message: string }>(path, { method: 'DELETE' }), { onSuccess: onClose })
  if (showsValues && part?.component_id) return <DatasheetValues id={part.component_id} onClose={() => setShowsValues(false)} />
  return (
    <Dialog open onOpenChange={(isOpen) => !isOpen && onClose()}>
      <DialogContent className="max-h-[90svh] overflow-y-auto" onInteractOutside={(event) => event.preventDefault()}>
        <DialogHeader>
          <DialogTitle className="wrap-anywhere">
            {chip.label} on {connection.name}
          </DialogTitle>
          <DialogDescription>What you leave empty follows the part and its rail.</DialogDescription>
        </DialogHeader>
        <form
          className="space-y-5"
          onSubmit={(event) => {
            event.preventDefault()
            save.mutate()
          }}
        >
          <Problem error={save.error} />
          <div className="grid items-start gap-5 sm:grid-cols-2">
            <LabeledField label="Role">
              {(id) => (
                <NativeSelect id={id} value={values.role} onChange={(event) => set({ role: event.target.value })}>
                  {roles.map(({ value, label }) => (
                    <NativeSelectOption key={value} value={value}>
                      {label}
                    </NativeSelectOption>
                  ))}
                </NativeSelect>
              )}
            </LabeledField>
            {hasAddress && (
              <LabeledField label="I²C address">
                {(id) => (
                  <>
                    <Input
                      id={id}
                      autoComplete="off"
                      placeholder={chip.addresses[0] ? `${chip.addresses[0]}, the usual one` : 'e.g. 0x68'}
                      value={values.address}
                      onChange={(event) => set({ address: event.target.value })}
                    />
                    {chip.addresses.length > 1 && (
                      <span role="group" aria-label="Addresses it can have" className="flex flex-wrap gap-1">
                        {chip.addresses.slice(0, 8).map((address) => (
                          <button
                            key={address}
                            type="button"
                            aria-pressed={address === (values.address || chip.addresses[0])}
                            onClick={() => set({ address })}
                            className="rounded-md border px-1.5 py-0.5 font-mono text-xs outline-none hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50 aria-pressed:border-primary aria-pressed:bg-primary/10 pointer-coarse:px-2.5 pointer-coarse:py-2"
                          >
                            {address}
                          </button>
                        ))}
                      </span>
                    )}
                    {chip.is_usual && <FieldDescription className="text-xs">The app knows this chip. Check its addresses in the datasheet.</FieldDescription>}
                  </>
                )}
              </LabeledField>
            )}
            {(part?.inputs.length ?? 0) > 1 && (
              <LabeledField label="Supply of its signals">
                {(id) => (
                  <NativeSelect id={id} value={values.input_key} onChange={(event) => set({ input_key: event.target.value })}>
                    <NativeSelectOption value="">The usual one</NativeSelectOption>
                    {part!.inputs.map(({ key, label, rail }) => (
                      <NativeSelectOption key={key} value={key}>
                        {label}
                        {rail && ` (${rail.name})`}
                      </NativeSelectOption>
                    ))}
                  </NativeSelect>
                )}
              </LabeledField>
            )}
            <LabeledField label="Voltage of its signals" optional>
              {(id) => (
                <Input
                  id={id}
                  autoComplete="off"
                  placeholder={chip.signal_v !== null && chip.signal_from !== 'typed' ? `${Number(chip.signal_v.toFixed(3))} V from ${chip.signal_from}` : 'e.g. 3.3 V'}
                  value={values.voltage_v}
                  onChange={(event) => set({ voltage_v: event.target.value })}
                />
              )}
            </LabeledField>
            <LabeledField label="Behind">
              {(id) => (
                <NativeSelect id={id} value={values.through_id} onChange={(event) => set({ through_id: event.target.value, channel: '0' })}>
                  <NativeSelectOption value="">Nothing, wired directly</NativeSelectOption>
                  {between
                    .toSorted((one, other) => Number(other.is_shifter || other.channels > 0) - Number(one.is_shifter || one.channels > 0))
                    .map(({ line_id, part_number }) => (
                      <NativeSelectOption key={line_id} value={line_id}>
                        {part_number}
                      </NativeSelectOption>
                    ))}
                </NativeSelect>
              )}
            </LabeledField>
            {channels > 0 && (
              <LabeledField label="Channel">
                {(id) => (
                  <NativeSelect id={id} value={values.channel} onChange={(event) => set({ channel: event.target.value })}>
                    {Array.from({ length: channels }, (_, index) => (
                      <NativeSelectOption key={index} value={index}>
                        {index}
                      </NativeSelectOption>
                    ))}
                  </NativeSelect>
                )}
              </LabeledField>
            )}
          </div>
          {part?.component_id && (
            <Button type="button" variant="link" className="h-auto p-0" onClick={() => setShowsValues(true)}>
              Datasheet values of {part.part_number}
            </Button>
          )}
          <DialogFooter>
            <BusyButton variant="ghost" className="sm:mr-auto" busy={remove.isPending} onClick={() => remove.mutate()}>
              Take it off
            </BusyButton>
            <Button type="button" variant="outline" onClick={onClose}>
              Cancel
            </Button>
            <BusyButton type="submit" busy={save.isPending}>
              Save
            </BusyButton>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

function DatasheetValues({ id, onClose }: { id: string; onClose: () => void }) {
  const { data } = usePartData(id)
  // Only parts of the type Others have values about their signals.
  return data ? <PartValuesForm part={{ id, component_type: 'Others' }} data={data} onClose={onClose} /> : null
}
