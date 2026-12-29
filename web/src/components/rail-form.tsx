/** The details of a supply rail, in a dialog. */
import { useState } from 'react'

import { BusyButton, Problem } from '@/components/common'
import { LabeledField } from '@/components/part-fields'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select'
import { request } from '@/lib/api'
import { currentInput, railsBelow, type Rail } from '@/lib/power'
import { useChange } from '@/lib/queries'

interface Props {
  project: string
  rails: Rail[]
  /** Without one, this adds a rail. The first one is always the source. */
  rail?: Rail
  onClose: () => void
}

export function RailForm({ project, rails, rail, onClose }: Props) {
  const isSource = rail ? rail.kind === 'source' : !rails.length
  const below = rail ? railsBelow(rails, rail.id) : new Set<number>()
  const feeders = rails.filter(({ id }) => !below.has(id))
  const [values, setValues] = useState({
    name: rail?.name ?? '',
    kind: rail?.kind ?? (isSource ? 'source' : 'linear'),
    fed_by: String(rail?.fed_by ?? feeders[0]?.id ?? ''),
    voltage_v: rail?.voltage_v ?? '',
    max_current_a: currentInput(rail?.max_current_a ?? null),
    efficiency_percent: rail?.efficiency_percent ?? '85',
    own_current_a: currentInput(rail?.own_current_a ?? null),
    battery_mah: rail?.battery_mah ?? '',
    usable_percent: rail?.usable_percent ?? '',
  })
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
  const choice = (name: 'kind' | 'fed_by', label: string, options: [string, string][]) => (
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
          <DialogTitle>{rail ? `Change ${rail.name}` : isSource ? 'Power source' : 'New supply rail'}</DialogTitle>
          <DialogDescription>
            {isSource
              ? 'What powers the whole project, such as a battery or a USB socket.'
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
            {text('voltage_v', 'Voltage (V)', isSource ? 'e.g. 3.7' : 'e.g. 3.3', true)}
            {!isSource && (
              <>
                {choice('kind', 'Regulator', [
                  ['linear', 'Linear (LDO)'],
                  ['switching', 'Switching (buck or boost)'],
                ])}
                {choice('fed_by', 'Fed by', feeders.map(({ id, name }) => [String(id), name]))}
              </>
            )}
            {text('max_current_a', 'Most current it can give', 'e.g. 500 mA')}
            {!isSource && text('own_current_a', 'Current it uses itself', 'e.g. 50 µA')}
            {values.kind === 'switching' && text('efficiency_percent', 'Efficiency (%)', 'e.g. 85', true)}
            {isSource && text('battery_mah', 'Battery capacity (mAh)', 'e.g. 1200')}
            {isSource && text('usable_percent', 'Usable capacity (%)', 'e.g. 80')}
          </div>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose}>
              Cancel
            </Button>
            <BusyButton type="submit" busy={save.isPending}>
              {rail ? 'Save' : isSource ? 'Add the source' : 'Add the rail'}
            </BusyButton>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
