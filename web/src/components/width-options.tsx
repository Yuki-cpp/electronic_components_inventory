/** What counts for the size of every trace and cable: the copper, how warm it may get and how much voltage may be lost. */
import type { ReactNode } from 'react'

import { LabeledField } from '@/components/part-fields'
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select'
import { CHOICES, type WidthOptions } from '@/lib/conductors'

export function WidthOptionFields({ options, onChoose, input, hasLoss = true }: {
  options: WidthOptions
  onChoose: (changes: Partial<WidthOptions>) => void
  /** Whether the most voltage loss counts, which it does not when a current is worked out from a width. */
  hasLoss?: boolean
  /** The field for a number, which a calculator and a project save differently. */
  input: (name: 'rise_c' | 'max_loss_percent', id: string) => ReactNode
}) {
  const choice = (name: keyof typeof CHOICES, label: string) => (
    <LabeledField label={label}>
      {(id) => (
        <NativeSelect id={id} className="pointer-coarse:h-11" value={options[name]} onChange={(event) => onChoose({ [name]: event.target.value })}>
          {CHOICES[name].map(({ value, label: text }) => (
            <NativeSelectOption key={value} value={value}>
              {text}
            </NativeSelectOption>
          ))}
        </NativeSelect>
      )}
    </LabeledField>
  )
  return (
    <>
      {choice('copper_oz', 'Copper')}
      <LabeledField label="Warmer by at most (°C)">{(id) => input('rise_c', id)}</LabeledField>
      {hasLoss && <LabeledField label="Voltage loss at most (%)">{(id) => input('max_loss_percent', id)}</LabeledField>}
      {choice('standard', 'Curves for the heat')}
      {choice('cable_use', 'The cable is')}
    </>
  )
}
