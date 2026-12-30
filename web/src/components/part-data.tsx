/** In a part's details: what its datasheet says, and the parts that it needs around it. */
import { CalculatorIcon, CheckIcon, PencilIcon, PlugIcon, PlugZapIcon, PlusIcon, Trash2Icon } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { Link } from 'react-router'
import { toast } from 'sonner'

import { BusyButton, LoadingRows, Problem, Segmented } from '@/components/common'
import { OriginNote } from '@/components/origin'
import { Section } from '@/components/part-details'
import { LabeledField } from '@/components/part-fields'
import { PartValuesForm } from '@/components/values-form'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select'
import { request } from '@/lib/api'
import { useProfile } from '@/lib/profiles'
import { useChange, usePartData } from '@/lib/queries'
import { calculatorUrl, joinNames } from '@/lib/text'
import type { Companion, Origin, Part, PartData } from '@/lib/types'

const CALCULATORS: Record<string, { type: string; label: string }> = {
  led: { type: 'led', label: 'Calculate its resistor' },
  regulator: { type: 'feedback', label: 'Calculate its feedback resistors' },
  crystal: { type: 'crystal', label: 'Calculate its capacitors' },
}

/** Tells whether nothing is known yet about the power and the surroundings of a part. Undefined while that loads. */
export function useIsBare(part: Part, enabled: boolean) {
  const { data } = usePartData(enabled ? part.id : '')
  const { data: power } = useProfile({ kind: 'part', id: part.id, name: part.id }, enabled)
  if (!data || !power) return undefined
  const { inputs, outputs, params, script } = power.profile
  return !data.values.length && !data.companions.length && !power.is_own && !inputs.length && !outputs.length && !params.length && !script.trim()
}

/** One card instead of three empty ones, with a button for each thing that can be filled in. */
export function PartDataStart({ part }: { part: Part }) {
  const { data } = usePartData(part.id)
  const [open, setOpen] = useState<'values' | 'companion' | null>(null)
  const isLed = part.component_type === 'LEDs'
  const row = (title: string, text: string, action: ReactNode) => (
    <li className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 py-3 first:pt-0 last:pb-0">
      <div className="min-w-0 flex-1 basis-48 text-sm">
        <p className="font-medium">{title}</p>
        <p className="text-xs text-muted-foreground">{text}</p>
      </div>
      {action}
    </li>
  )
  return (
    <Section title="For projects and calculators">
      <ul className="divide-y">
        {row(
          'Datasheet values',
          'What the calculators and power budgets use.',
          <Button variant="outline" size="sm" className="pointer-coarse:h-10" disabled={!data} onClick={() => setOpen('values')}>
            <PencilIcon /> Fill in values
          </Button>,
        )}
        {!isLed &&
          row(
            'Power profile',
            'What it draws, and the rails it makes.',
            <Button asChild variant="outline" size="sm" className="pointer-coarse:h-10">
              <Link to={`/parts/profile?${new URLSearchParams({ id: part.id })}`}>
                <PlugIcon /> Make a profile
              </Link>
            </Button>,
          )}
        {!isLed &&
          row(
            'Companion parts',
            'What it needs around it. Projects then offer that too.',
            <Button variant="outline" size="sm" className="pointer-coarse:h-10" onClick={() => setOpen('companion')}>
              <PlusIcon /> Add a companion
            </Button>,
          )}
      </ul>
      <p className="text-xs text-muted-foreground">All of this is optional. An AI agent can also fill it in from the datasheet.</p>
      {open === 'values' && data && <PartValuesForm part={part} data={data} onClose={() => setOpen(null)} />}
      {open === 'companion' && <CompanionForm path="part/companions" query={{ id: part.id }} owner={part.id} onClose={() => setOpen(null)} />}
    </Section>
  )
}

export function PartDataSections({ part }: { part: Part }) {
  const { data, error } = usePartData(part.id)
  const isLed = part.component_type === 'LEDs'
  const waiting = error ? <Problem error={error} /> : <LoadingRows rows={2} />
  return (
    <>
      <Section title="Datasheet values">{data ? <Values part={part} data={data} /> : waiting}</Section>
      {(!isLed || !!data?.values.length) && (
        <Section title="Power in projects">
          <PowerProfile part={part} />
        </Section>
      )}
      {(!isLed || !!data?.companions.length) && (
        <Section title="Companion parts">{data ? <Companions part={part} companions={data.companions} /> : waiting}</Section>
      )}
    </>
  )
}

function Values({ part, data: { kind, kinds, values, suggested } }: { part: Part; data: PartData }) {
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
        <PartValuesForm part={part} data={{ kind, kinds, values, suggested }} onClose={() => setIsEditing(false)} />
      )}
    </>
  )
}

/** What the part needs and gives in a project, and where that comes from. */
function PowerProfile({ part }: { part: Part }) {
  const { data, error } = useProfile({ kind: 'part', id: part.id, name: part.id })
  if (error) return <Problem error={error} />
  if (!data) return <LoadingRows rows={1} />
  const { profile } = data
  const isEmpty = !profile.inputs.length && !profile.outputs.length && !profile.params.length && !profile.script.trim()
  return (
    <>
      {data.is_own && !data.is_checked && data.agent && (
        <p className="rounded-lg border border-warning/40 bg-warning/10 px-3 py-2 text-sm">
          {data.agent} filled in its power profile. Check it against the datasheet.
        </p>
      )}
      {isEmpty ? (
        <p className="text-sm text-muted-foreground">
          Nothing yet. Say what its inputs draw, the rails its outputs make, and what each project chooses, and projects plan their power by themselves.
        </p>
      ) : (
        <ul className="space-y-1 text-sm">
          {profile.inputs.map((input) => (
            <li key={`in ${input.key}`} className="flex items-start gap-2">
              <PlugIcon className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-label="Input" />
              <span className="min-w-0 wrap-anywhere">
                <b className="font-medium">{input.label || input.key}</b>
                {[input.min_v && input.max_v && `${input.min_v} to ${input.max_v}`, input.current && `draws ${input.current}`].filter(Boolean).map((text) => ` · ${text}`)}
              </span>
            </li>
          ))}
          {profile.outputs.map((output) => (
            <li key={`out ${output.key}`} className="flex items-start gap-2">
              <PlugZapIcon className="mt-0.5 size-4 shrink-0 text-primary" aria-label="Output" />
              <span className="min-w-0 wrap-anywhere">
                <b className="font-medium">{output.label || output.key}</b>
                {[output.voltage && `gives ${output.voltage}`, output.max_current && `up to ${output.max_current}`].filter(Boolean).map((text) => ` · ${text}`)}
              </span>
            </li>
          ))}
          {(profile.params.length > 0 || profile.script.trim()) && (
            <li className="text-xs text-muted-foreground">
              {[profile.params.length && `${profile.params.length} ${profile.params.length === 1 ? 'parameter' : 'parameters'} for each project`, profile.script.trim() && 'a script']
                .filter(Boolean)
                .join(', ')}
            </li>
          )}
        </ul>
      )}
      <p className="text-xs text-muted-foreground">{data.is_own ? 'Its own profile.' : 'From its datasheet values.'}</p>
      <Button asChild variant="outline" size="sm" className="w-fit pointer-coarse:h-10">
        <Link to={`/parts/profile?${new URLSearchParams({ id: part.id })}`}>
          <PencilIcon /> {data.is_own ? 'Edit the profile' : 'Make a profile'}
        </Link>
      </Button>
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
      {editing && (
        <CompanionForm
          path="part/companions"
          query={{ id: part.id }}
          owner={part.id}
          companion={editing === 'new' ? undefined : editing}
          onClose={() => setEditing(undefined)}
        />
      )}
    </>
  )
}

const TYPES = { Capacitors: 'Capacitor', Resistors: 'Resistor', Inductors: 'Inductor', Others: 'Something else' }
const EXAMPLES: Record<string, [string, string]> = {
  Capacitors: ['100 nF', '1 uF'],
  Resistors: ['10k', '47k'],
  Inductors: ['10 uH', '15 uH'],
}

const BLANK = { type: 'Capacitors', value: '', highest: '', rating: '', name: '', quantity: '1', purpose: '', part_id: '', source: '', page: '' }

/** Adds or changes a companion of a part, or of a project that others use. */
export function CompanionForm({
  path,
  query,
  owner,
  companion,
  onClose,
}: {
  /** Where its companions are, such as part/companions. */
  path: string
  query?: Record<string, string>
  /** What it goes with, for the text of the dialog. */
  owner: string
  companion?: { id: number; form: Record<string, string> }
  onClose: () => void
}) {
  const [values, setValues] = useState<Record<string, string>>({
    ...BLANK,
    condition: '',
    formula: '',
    tolerance_percent: '',
    ...companion?.form,
  })
  const [isWorkedOut, setIsWorkedOut] = useState(!!companion?.form.formula)
  const [isConditional, setIsConditional] = useState(!!companion?.form.condition)
  const save = useChange(
    () =>
      request(companion ? `${path}/${companion.id}` : path, {
        method: companion ? 'PUT' : 'POST',
        query,
        body: {
          ...values,
          ...(isWorkedOut ? { value: '', highest: '' } : { formula: '', tolerance_percent: '' }),
          ...(!isConditional && { condition: '' }),
        },
      }),
    { quiet: true, onSuccess: onClose },
  )
  const examples = EXAMPLES[values.type]
  const text = (name: string, label: string, placeholder: string, options: { required?: boolean; type?: string; className?: string; code?: boolean } = {}) => (
    <LabeledField label={label} optional={!options.required} className={options.className}>
      {(id) => (
        <Input
          id={id}
          type={options.type}
          min={options.type && 1}
          required={options.required}
          autoComplete="off"
          spellCheck={options.code ? false : undefined}
          placeholder={placeholder}
          className={options.code ? 'font-mono text-[0.8rem]' : undefined}
          value={values[name]}
          onChange={(event) => setValues({ ...values, [name]: event.target.value })}
        />
      )}
    </LabeledField>
  )
  return (
    <Dialog open onOpenChange={(isOpen) => !isOpen && onClose()}>
      <DialogContent className="max-h-[90svh] overflow-y-auto sm:max-w-xl" onInteractOutside={(event) => event.preventDefault()}>
        <DialogHeader>
          <DialogTitle>{companion ? 'Change a companion part' : 'New companion part'}</DialogTitle>
          <DialogDescription>What one {owner} needs around it.</DialogDescription>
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
                  onChange={(event) => {
                    setValues({ ...values, type: event.target.value, value: '', highest: '', rating: '' })
                    if (!EXAMPLES[event.target.value]) setIsWorkedOut(false)
                  }}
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
                <div className="space-y-2 sm:col-span-2">
                  <Segmented
                    label="Fixed or worked out"
                    value={isWorkedOut ? 'formula' : 'fixed'}
                    options={[
                      { value: 'fixed', label: 'A fixed value' },
                      { value: 'formula', label: 'Worked out in each project' },
                    ]}
                    onChange={(value) => setIsWorkedOut(value === 'formula')}
                  />
                </div>
                {isWorkedOut ? (
                  <>
                    {text('formula', 'Formula, in ohms, farads or henries', "e.g. nearest((inputs.A.voltage - 2) / 0.01, 'E24', 'up')", {
                      required: true,
                      className: 'sm:col-span-2',
                      code: true,
                    })}
                    {text('tolerance_percent', 'How far a part may be from it (%)', '5')}
                  </>
                ) : (
                  <>
                    {text('value', 'Value', `e.g. ${examples[0]}`, { required: !values.part_id })}
                    {text('highest', 'Or up to', `e.g. ${examples[1]}`)}
                  </>
                )}
                {values.type === 'Capacitors' && text('rating', 'Lowest voltage rating', 'e.g. 16 V')}
                {values.type === 'Inductors' && text('rating', 'Lowest current rating', 'e.g. 2 A')}
                {text('name', 'What else matters', 'e.g. X7R')}
              </>
            ) : (
              text('name', 'What it is', 'e.g. 8 MHz crystal', { required: !values.part_id, className: 'sm:col-span-2' })
            )}
            {text('purpose', 'What it is for', 'e.g. Decoupling, one at each VDD pin', { required: true, className: 'sm:col-span-2' })}
            <label className="flex items-center gap-2 text-sm sm:col-span-2">
              <Checkbox checked={isConditional} onCheckedChange={(value) => setIsConditional(value === true)} />
              Only needed in some projects
            </label>
            {isConditional &&
              text('condition', 'Only when this is true', 'e.g. inputs.VIN.voltage > 12', { required: true, className: 'sm:col-span-2', code: true })}
            {text('part_id', 'Always this part of your inventory', 'Its part ID', { className: 'sm:col-span-2' })}
            {text('source', 'Place in the datasheet', 'e.g. Figure 12')}
            {text('page', 'Page', 'e.g. 27', { type: 'number' })}
          </div>
          {(isWorkedOut || isConditional) && (
            <p className="text-xs text-muted-foreground">
              Formulas read the same names as its power profile, such as inputs.VIN.voltage, params.vout and values.forward_v, and the names its script
              assigns.
            </p>
          )}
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
