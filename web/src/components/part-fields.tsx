/** The fields of a part: in the form for one part, in the review of an order, and in the filters of the list. */
import { PlusIcon, XIcon } from 'lucide-react'
import { useId, type ReactNode } from 'react'

import { Combobox } from '@/components/combobox'
import { Button } from '@/components/ui/button'
import { Field, FieldLabel } from '@/components/ui/field'
import { Input } from '@/components/ui/input'
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select'
import { SPEC_FIELDS, unitOptions, type PartValues, type SpecField } from '@/lib/part-form'
import { useApp } from '@/lib/queries'

export function LabeledField({
  label,
  optional,
  className,
  children,
}: {
  label: string
  optional?: boolean
  className?: string
  children: (id: string) => ReactNode
}) {
  const id = useId()
  return (
    <Field className={className}>
      <FieldLabel htmlFor={id}>
        {label}
        {optional && <span className="font-normal text-muted-foreground">optional</span>}
      </FieldLabel>
      {children(id)}
    </Field>
  )
}

interface ValuesProps {
  values: Record<string, string>
  onChange: (changes: Record<string, string>) => void
}

function SpecInput({ field, id, searching, values, onChange }: ValuesProps & { field: SpecField; id: string; searching?: boolean }) {
  const app = useApp()
  const value = values[field.name] ?? ''
  const set = (text: string) => onChange({ [field.name]: text })
  const required = !searching && field.required
  if (field.source) {
    return (
      <Combobox
        id={id}
        value={value}
        onChange={set}
        options={app.suggestions[field.source]}
        placeholder={field.placeholder}
        required={required}
      />
    )
  }
  if (field.options) {
    return (
      <NativeSelect id={id} value={value} required={required} onChange={(event) => set(event.target.value)}>
        <NativeSelectOption value="">{searching ? 'Any' : 'Choose…'}</NativeSelectOption>
        {app[field.options].map((option) => (
          <NativeSelectOption key={option} value={option}>
            {option}
          </NativeSelectOption>
        ))}
      </NativeSelect>
    )
  }
  const input = (
    <Input
      id={id}
      // The number keyboard of a phone has no letters, such as the K of 10K.
      inputMode={/^e\.g\. [\d.]+$/.test(field.placeholder ?? '') ? 'decimal' : undefined}
      autoComplete="off"
      placeholder={field.placeholder}
      required={required}
      value={value}
      onChange={(event) => set(event.target.value)}
    />
  )
  if (!field.units) return input
  return (
    <div className="grid grid-cols-[1fr_5.5rem] gap-2">
      {input}
      <NativeSelect
        aria-label={`${field.label} unit`}
        value={values[`${field.name}_unit`] || field.defaultUnit}
        onChange={(event) => onChange({ [`${field.name}_unit`]: event.target.value })}
      >
        {unitOptions(app, field).map((unit) => (
          <NativeSelectOption key={unit} value={unit}>
            {unit}
          </NativeSelectOption>
        ))}
      </NativeSelect>
    </div>
  )
}

/** The specification fields of the chosen type. */
export function SpecFields({ searching, values, onChange }: ValuesProps & { searching?: boolean }) {
  return (SPEC_FIELDS[values.component_type] ?? []).map((field) => (
    <LabeledField
      key={`${values.component_type}-${field.name}`}
      label={field.label}
      optional={!searching && !field.required && field.name !== 'tolerance_percent'}
    >
      {(id) => <SpecInput field={field} id={id} searching={searching} values={values} onChange={onChange} />}
    </LabeledField>
  ))
}

export function CategoryInput({
  id,
  value,
  onChange,
  label,
}: {
  id?: string
  value: string
  onChange: (value: string) => void
  label?: string
}) {
  const { suggestions } = useApp()
  return (
    <Combobox
      id={id}
      aria-label={label}
      value={value}
      onChange={onChange}
      options={suggestions.categories}
      placeholder="Category › Subcategory"
      // "›" is on no keyboard. The app reads " > " the same way, so show it like the others.
      onBlurCapture={() => value.includes(' > ') && onChange(value.replaceAll(' > ', ' › '))}
    />
  )
}

export function TypeSelect({ id, value, onChange, any }: { id?: string; value: string; onChange: (value: string) => void; any?: boolean }) {
  const { component_types } = useApp()
  return (
    <NativeSelect id={id} value={value} onChange={(event) => onChange(event.target.value)}>
      {any && <NativeSelectOption value="">All types</NativeSelectOption>}
      {component_types.map((type) => (
        <NativeSelectOption key={type} value={type}>
          {type}
        </NativeSelectOption>
      ))}
    </NativeSelect>
  )
}

export function CustomFields({
  form,
  onChange,
  noun = 'field',
}: {
  form: PartValues
  onChange: (fields: PartValues['customFields']) => void
  noun?: string
}) {
  const { suggestions } = useApp()
  const { customFields } = form
  const change = (index: number, changes: Partial<PartValues['customFields'][number]>) =>
    onChange(customFields.map((field, at) => (at === index ? { ...field, ...changes } : field)))
  return (
    <div className="space-y-2">
      {customFields.map((field, index) => (
        <div key={index} className="grid grid-cols-[1fr_1fr_auto] gap-2">
          <Combobox
            aria-label={`Name of custom ${noun} ${index + 1}`}
            placeholder="Name"
            value={field.name}
            options={suggestions.custom_field_names}
            onChange={(name) => change(index, { name })}
          />
          <Input
            aria-label={`Value of custom ${noun} ${index + 1}`}
            placeholder="Value"
            value={field.value}
            onChange={(event) => change(index, { value: event.target.value })}
          />
          <Button
            type="button"
            variant="ghost"
            size="icon"
            aria-label={`Remove custom ${noun} ${index + 1}`}
            onClick={() => onChange(customFields.filter((_, at) => at !== index))}
          >
            <XIcon />
          </Button>
        </div>
      ))}
      <Button
        type="button"
        variant="outline"
        size="sm"
        onClick={() => onChange([...customFields, { name: '', value: '' }])}
      >
        <PlusIcon /> Add {noun === 'attribute' ? 'an attribute' : 'a field'}
      </Button>
    </div>
  )
}
