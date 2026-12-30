/** The details of a supply rail, in a dialog. */
import { useState } from 'react'

import { BusyButton, Problem } from '@/components/common'
import { LabeledField } from '@/components/part-fields'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select'
import { request } from '@/lib/api'
import { currentInput, railsBelow, type Load, type Rail } from '@/lib/power'
import { useChange } from '@/lib/queries'

interface Props {
  project: string
  rails: Rail[]
  loads: Load[]
  /** Without one, this adds a rail. The first one is always a source. */
  rail?: Rail
  /** The part that makes the new rail. */
  line?: Load
  onClose: () => void
}

export function RailForm({ project, rails, loads, rail, line, onClose }: Props) {
  const below = rail ? railsBelow(rails, rail.id) : new Set<number>()
  const feeders = rails.filter(({ id }) => !below.has(id))
  const [values, setValues] = useState(() => {
    const first = rail ?? line?.supply?.rail
    return {
      name: first?.name ?? '',
      kind: first?.kind || (!rails.length || line?.supply?.kind === 'source' ? 'source' : 'linear'),
      fed_by: String(rail?.fed_by ?? line?.rail_id ?? feeders[0]?.id ?? ''),
      voltage_v: first?.voltage_v ?? '',
      max_current_a: currentInput(first?.max_current_a ?? null),
      efficiency_percent: first?.efficiency_percent ?? '85',
      own_current_a: currentInput(first?.own_current_a ?? null),
      battery_mah: first?.battery_mah ?? '',
      usable_percent: rail?.usable_percent ?? '',
      line_id: String(rail?.line_id ?? line?.line_id ?? ''),
    }
  })
  const isSource = values.kind === 'source'
  // Each part makes one rail at most.
  const makers = loads.filter(({ line_id, supply }) => !supply?.rail_id || line_id === rail?.line_id)
  const maker = loads.find(({ line_id }) => String(line_id) === values.line_id)
  const save = useChange(
    () =>
      request(`projects/${project}/power/rails${rail ? `/${rail.id}` : ''}`, { method: rail ? 'PUT' : 'POST', body: values }),
    { quiet: true, onSuccess: onClose },
  )
  const text = (name: keyof typeof values, label: string, placeholder: string, required = false) => (
    <LabeledField label={label} optional={!required}>
      {(id) => (
        <Input
          id={id}
          required={required}
          autoComplete="off"
          placeholder={placeholder}
          value={values[name]}
          onChange={(event) => setValues({ ...values, [name]: event.target.value })}
        />
      )}
    </LabeledField>
  )
  const choice = (name: 'kind' | 'fed_by' | 'line_id', label: string, options: [string, string][]) => (
    <LabeledField label={label}>
      {(id) => (
        <NativeSelect id={id} value={values[name]} onChange={(event) => setValues({ ...values, [name]: event.target.value })}>
          {options.map(([value, text]) => (
            <NativeSelectOption key={value} value={value}>
              {text}
            </NativeSelectOption>
          ))}
        </NativeSelect>
      )}
    </LabeledField>
  )
  return (
    <Dialog open onOpenChange={(isOpen) => !isOpen && onClose()}>
      <DialogContent className="max-h-[90svh] overflow-y-auto" onInteractOutside={(event) => event.preventDefault()}>
        <DialogHeader>
          <DialogTitle>{rail ? `Change ${rail.name}` : rails.length ? 'New supply rail' : 'Power source'}</DialogTitle>
          <DialogDescription>
            {maker?.supply?.has_values
              ? `What you leave as it is follows the values of ${maker.part_number}.`
              : isSource
                ? 'What power comes from, such as a battery or a USB socket.'
                : 'A regulator that makes another voltage for some of the parts.'}
          </DialogDescription>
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
            {text('name', 'Name', isSource ? 'e.g. LiPo battery' : 'e.g. 3.3 V', true)}
            {text('voltage_v', 'Voltage (V)', isSource ? 'e.g. 3.7' : values.kind === 'passthrough' ? 'The same as what feeds it' : 'e.g. 3.3', values.kind !== 'passthrough')}
            {feeders.length > 0 &&
              choice('kind', 'Kind', [
                ['source', 'Power source'],
                ['linear', 'Linear regulator (LDO)'],
                ['switching', 'Switching regulator'],
                ['passthrough', 'Passes its input on (pin, load switch)'],
              ])}
            {!isSource && choice('fed_by', 'Fed by', feeders.map(({ id, name }) => [String(id), name]))}
            {text('max_current_a', 'Most current it can give', 'e.g. 500 mA')}
            {!isSource && text('own_current_a', 'Current it uses itself', 'e.g. 50 µA')}
            {values.kind === 'switching' && text('efficiency_percent', 'Efficiency (%)', 'e.g. 85', true)}
            {isSource && text('battery_mah', 'Battery capacity (mAh)', 'e.g. 1200')}
            {isSource && text('usable_percent', 'Usable capacity (%)', 'e.g. 80')}
            {makers.length > 0 &&
              choice('line_id', 'Made by', [
                ['', 'No part of this project'],
                ...makers.map(({ line_id, part_number }): [string, string] => [String(line_id), part_number]),
              ])}
          </div>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose}>
              Cancel
            </Button>
            <BusyButton type="submit" busy={save.isPending}>
              {rail ? 'Save' : rails.length ? 'Add the rail' : 'Add the source'}
            </BusyButton>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
