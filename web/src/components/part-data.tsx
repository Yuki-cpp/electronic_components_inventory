/** In a part's details: what its datasheet says, and the parts that it needs around it. */
import { CalculatorIcon, CheckIcon, PencilIcon, PlusIcon, Trash2Icon } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { toast } from 'sonner'

import { BusyButton, LoadingRows, Problem } from '@/components/common'
import { OriginNote } from '@/components/origin'
import { Section } from '@/components/part-details'
import { LabeledField } from '@/components/part-fields'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { FieldDescription } from '@/components/ui/field'
import { Input } from '@/components/ui/input'
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select'
import { request } from '@/lib/api'
import { useChange, usePartData } from '@/lib/queries'
import { calculatorUrl, joinNames } from '@/lib/text'
import type { Companion, Origin, Part, PartData } from '@/lib/types'

const CALCULATORS: Record<string, { type: string; label: string }> = {
  led: { type: 'led', label: 'Calculate its resistor' },
  regulator: { type: 'feedback', label: 'Calculate its feedback resistors' },
  crystal: { type: 'crystal', label: 'Calculate its capacitors' },
}

export function PartDataSections({ part }: { part: Part }) {
  const { data, error } = usePartData(part.id)
  const isLed = part.component_type === 'LEDs'
  const waiting = error ? <Problem error={error} /> : <LoadingRows rows={2} />
  return (
    <>
      <Section title="Datasheet values">{data ? <Values part={part} data={data} /> : waiting}</Section>
      {(!isLed || !!data?.companions.length) && (
        <Section title="Companion parts">{data ? <Companions part={part} companions={data.companions} /> : waiting}</Section>
      )}
    </>
  )
}

function Values({ part, data: { kind, kinds, values } }: { part: Part; data: PartData }) {
  const [isEditing, setIsEditing] = useState(false)
  const has = (name: string) => values.some((value) => value.name === name)
  // The output of a regulator for one voltage cannot be set.
  const calculator = has('output_v') && !has('reference_v') ? undefined : CALCULATORS[kind]
  return (
    <>
      <Unchecked part={part} what="values" entries={values} />
      {values.length ? (
        <dl className="grid gap-y-2 text-sm">
          {values.map((value) => (
            <div key={value.name} className="grid grid-cols-[minmax(7rem,2fr)_3fr] gap-3">
              <dt className="text-muted-foreground">{value.label}</dt>
              <dd className="wrap-anywhere">
                {value.text}
                <OriginNote part={part} origin={value} />
              </dd>
            </div>
          ))}
        </dl>
      ) : (
        <p className="text-sm text-muted-foreground">
          None yet. The calculators use them. Fill them in yourself, or ask an AI agent to read the datasheet.
        </p>
      )}
      <div className="flex flex-wrap gap-2">
        <Button variant="outline" size="sm" className="pointer-coarse:h-10" onClick={() => setIsEditing(true)}>
          <PencilIcon /> {values.length ? 'Edit values' : 'Fill in values'}
        </Button>
        {calculator && (
          <Button asChild variant="outline" size="sm" className="pointer-coarse:h-10">
            <Link to={calculatorUrl(calculator.type, part.id)}>
              <CalculatorIcon /> {calculator.label}
            </Link>
          </Button>
        )}
      </div>
      {isEditing && (
        <ValuesForm
          part={part}
          kind={kind}
          kinds={kinds}
          saved={Object.fromEntries(values.map((value) => [value.name, value]))}
          onClose={() => setIsEditing(false)}
        />
      )}
    </>
  )
}

/** Asks to check what agents filled in. */
function Unchecked({ part, what, entries }: { part: Part; what: 'values' | 'companions'; entries: Origin[] }) {
  const confirm = useChange(
    () => request<{ message: string }>('part/checked', { method: 'POST', query: { id: part.id }, body: { what } }),
    { onSuccess: ({ message }) => void toast.success(message) },
  )
  const agents = entries.filter(({ is_checked }) => !is_checked).map(({ agent }) => agent)
  if (!agents.length) return null
  return (
    <div className="flex flex-wrap items-center gap-3 rounded-lg border border-warning/40 bg-warning/10 px-3 py-2 text-sm">
      <p className="min-w-40 flex-1">
        {joinNames([...new Set(agents)])} filled in {agents.length === 1 ? 'one entry' : `${agents.length} entries`} from the
        datasheet. Compare them with it before you rely on them.
      </p>
      <BusyButton variant="outline" size="sm" className="bg-background pointer-coarse:h-10" busy={confirm.isPending} onClick={() => confirm.mutate()}>
        <CheckIcon /> They are right
      </BusyButton>
    </div>
  )
}

function ValuesForm({ part, kind: first, kinds, saved, onClose }: {
  part: Part
  kind: string
  kinds: PartData['kinds']
  saved: Record<string, PartData['values'][number]>
  onClose: () => void
}) {
  const [kind, setKind] = useState(first || 'chip')
  const [values, setValues] = useState<Record<string, string>>(() => {
    const choices = new Set(kinds.flatMap(({ fields }) => fields.filter((field) => field.choices.length).map(({ name }) => name)))
    return Object.fromEntries(Object.values(saved).map(({ name, text, input }) => [name, choices.has(name) ? input : text]))
  })
  const save = useChange(
    () => request<{ message: string }>('part/values', { method: 'PUT', query: { id: part.id }, body: { kind, values } }),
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
      <DialogContent className="max-h-[90svh] overflow-y-auto sm:max-w-xl" onInteractOutside={(event) => event.preventDefault()}>
        <DialogHeader>
          <DialogTitle>Datasheet values of {part.id}</DialogTitle>
          <DialogDescription>Leave empty what the datasheet does not say. Give the unit, such as 20 mA.</DialogDescription>
        </DialogHeader>
        <form
          className="space-y-5"
          onSubmit={(event) => {
            event.preventDefault()
            save.mutate()
          }}
        >
          <Problem error={save.error} />
          {part.component_type !== 'LEDs' && (
            <LabeledField label="Kind of part">
              {(id) => (
                <NativeSelect id={id} value={kind} onChange={(event) => setKind(event.target.value)}>
                  {kinds.filter(({ key }) => key !== 'led').map(({ key, label }) => (
                    <NativeSelectOption key={key} value={key}>
                      {label}
                    </NativeSelectOption>
                  ))}
                </NativeSelect>
              )}
            </LabeledField>
          )}
          <div className="grid items-start gap-5 sm:grid-cols-2">
            {kinds.find(({ key }) => key === kind)?.fields.map(({ name, label, example, hint, choices }) => (
              <LabeledField key={name} label={label}>
                {(id) => (
                  <>
                    {choices.length ? (
                      <NativeSelect id={id} value={values[name] ?? ''} onChange={(event) => setValues({ ...values, [name]: event.target.value })}>
                        <NativeSelectOption value="">Not filled in</NativeSelectOption>
                        {choices.map((choice) => (
                          <NativeSelectOption key={choice.value} value={choice.value}>
                            {choice.label}
                          </NativeSelectOption>
                        ))}
                      </NativeSelect>
                    ) : (
                      <Input
                        id={id}
                        autoComplete="off"
                        placeholder={`e.g. ${example}`}
                        value={values[name] ?? ''}
                        onChange={(event) => setValues({ ...values, [name]: event.target.value })}
                      />
                    )}
                    {hint && <FieldDescription className="text-xs">{hint}</FieldDescription>}
                  </>
                )}
              </LabeledField>
            ))}
          </div>
          <DialogFooter>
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

function Companions({ part, companions }: { part: Part; companions: Companion[] }) {
  const [editing, setEditing] = useState<Companion | 'new'>()
  const remove = useChange((companion: number) =>
    request(`part/companions/${companion}`, { method: 'DELETE', query: { id: part.id } }),
  )
  return (
    <>
      <Unchecked part={part} what="companions" entries={companions} />
      {companions.length ? (
        <ul className="divide-y rounded-lg border text-sm">
          {companions.map((companion) => (
            <li key={companion.id} className="flex items-start gap-1 py-2 pr-1 pl-3">
              <span className="min-w-0 flex-1 wrap-anywhere">
                <span className="block">
                  <span className="text-muted-foreground">{companion.quantity} ×</span> <b className="font-semibold">{companion.text}</b>
                </span>
                <span className="block text-xs text-muted-foreground">{companion.purpose}</span>
                <OriginNote part={part} origin={companion} />
              </span>
              <Button variant="ghost" size="icon-sm" className="pointer-coarse:size-10" aria-label={`Edit ${companion.text}`} onClick={() => setEditing(companion)}>
                <PencilIcon />
              </Button>
              <Button
                variant="ghost"
                size="icon-sm"
                className="pointer-coarse:size-10"
                aria-label={`Remove ${companion.text}`}
                disabled={remove.isPending}
                onClick={() => remove.mutate(companion.id)}
              >
                <Trash2Icon />
              </Button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-muted-foreground">
          None yet. List what this part needs around it, such as decoupling capacitors, and the app finds them in your stock.
        </p>
      )}
      <div className="flex flex-wrap gap-2">
        <Button variant="outline" size="sm" className="pointer-coarse:h-10" onClick={() => setEditing('new')}>
          <PlusIcon /> Add a companion
        </Button>
        {companions.length > 0 && (
          <Button asChild variant="outline" size="sm" className="pointer-coarse:h-10">
            <Link to={calculatorUrl('companions', part.id)}>
              <CalculatorIcon /> Find them in my stock
            </Link>
          </Button>
        )}
      </div>
      {editing && <CompanionForm part={part} companion={editing === 'new' ? undefined : editing} onClose={() => setEditing(undefined)} />}
    </>
  )
}

const TYPES = { Capacitors: 'Capacitor', Resistors: 'Resistor', Inductors: 'Inductor', Others: 'Something else' }
const EXAMPLES: Record<string, [string, string]> = {
  Capacitors: ['100 nF', '1 uF'],
  Resistors: ['10k', '47k'],
  Inductors: ['10 uH', '15 uH'],
}

function CompanionForm({ part, companion, onClose }: { part: Part; companion?: Companion; onClose: () => void }) {
  const [values, setValues] = useState<Record<string, string>>(
    companion?.form ?? { type: 'Capacitors', value: '', highest: '', rating: '', name: '', quantity: '1', purpose: '', part_id: '', source: '', page: '' },
  )
  const save = useChange(
    () =>
      request(companion ? `part/companions/${companion.id}` : 'part/companions', {
        method: companion ? 'PUT' : 'POST',
        query: { id: part.id },
        body: values,
      }),
    { quiet: true, onSuccess: onClose },
  )
  const examples = EXAMPLES[values.type]
  const text = (name: string, label: string, placeholder: string, options: { required?: boolean; type?: string; className?: string } = {}) => (
    <LabeledField label={label} optional={!options.required} className={options.className}>
      {(id) => (
        <Input
          id={id}
          type={options.type}
          min={options.type && 1}
          required={options.required}
          autoComplete="off"
          placeholder={placeholder}
          value={values[name]}
          onChange={(event) => setValues({ ...values, [name]: event.target.value })}
        />
      )}
    </LabeledField>
  )
  return (
    <Dialog open onOpenChange={(isOpen) => !isOpen && onClose()}>
      <DialogContent className="max-h-[90svh] overflow-y-auto" onInteractOutside={(event) => event.preventDefault()}>
        <DialogHeader>
          <DialogTitle>{companion ? 'Change a companion part' : 'New companion part'}</DialogTitle>
          <DialogDescription>What one {part.id} needs around it.</DialogDescription>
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
            <LabeledField label="Type">
              {(id) => (
                <NativeSelect
                  id={id}
                  value={values.type}
                  // A value or rating of another type would make no sense.
                  onChange={(event) => setValues({ ...values, type: event.target.value, value: '', highest: '', rating: '' })}
                >
                  {Object.entries(TYPES).map(([type, label]) => (
                    <NativeSelectOption key={type} value={type}>
                      {label}
                    </NativeSelectOption>
                  ))}
                </NativeSelect>
              )}
            </LabeledField>
            {text('quantity', 'How many', '1', { required: true, type: 'number' })}
            {examples ? (
              <>
                {text('value', 'Value', `e.g. ${examples[0]}`, { required: !values.part_id })}
                {text('highest', 'Or up to', `e.g. ${examples[1]}`)}
                {values.type === 'Capacitors' && text('rating', 'Lowest voltage rating', 'e.g. 16 V')}
                {values.type === 'Inductors' && text('rating', 'Lowest current rating', 'e.g. 2 A')}
                {text('name', 'What else matters', 'e.g. X7R')}
              </>
            ) : (
              text('name', 'What it is', 'e.g. 8 MHz crystal', { required: !values.part_id, className: 'sm:col-span-2' })
            )}
            {text('purpose', 'What it is for', 'e.g. Decoupling, one at each VDD pin', { required: true, className: 'sm:col-span-2' })}
            {text('part_id', 'Always this part of your inventory', 'Its part ID', { className: 'sm:col-span-2' })}
            {text('source', 'Place in the datasheet', 'e.g. Figure 12')}
            {text('page', 'Page', 'e.g. 27', { type: 'number' })}
          </div>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose}>
              Cancel
            </Button>
            <BusyButton type="submit" busy={save.isPending}>
              {companion ? 'Save' : 'Add'}
            </BusyButton>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
