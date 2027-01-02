/** In a part's details: what its datasheet says, and the parts that it needs around it. */
import { useQuery } from '@tanstack/react-query'
import { ArrowRightIcon, CalculatorIcon, CheckIcon, CircleCheckIcon, CircleDashedIcon, CpuIcon, PencilIcon, PlugIcon, PlugZapIcon, PlusIcon, Trash2Icon } from 'lucide-react'
import { useState } from 'react'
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
import { Textarea } from '@/components/ui/textarea'
import { request } from '@/lib/api'
import { useProfile } from '@/lib/profiles'
import { useChange, usePartData } from '@/lib/queries'
import { placeUrl } from '@/lib/feature-guide'
import { pinTableUrl, type PinTable } from '@/lib/pins'
import { calculatorUrl, count, joinNames } from '@/lib/text'
import type { Companion, Origin, Part, PartData, Readiness } from '@/lib/types'

const CALCULATORS: Record<string, { type: string; label: string }> = {
  led: { type: 'led', label: 'Calculate its resistor' },
  regulator: { type: 'feedback', label: 'Calculate its feedback resistors' },
  crystal: { type: 'crystal', label: 'Calculate its capacitors' },
}

export function DatasheetValues({ part }: { part: Part }) {
  const { data, error } = usePartData(part.id)
  return <Section title="Datasheet values">{data ? <Values part={part} data={data} /> : <Waiting error={error} />}</Section>
}

/** What projects take from a part: its power, and what it needs around it. */
export function ProjectSections({ part }: { part: Part }) {
  const { data, error } = usePartData(part.id)
  const isLed = part.component_type === 'LEDs'
  return (
    <>
      {(!isLed || !!data?.values.length) && (
        <Section title="Power in projects">
          <PowerProfile part={part} />
        </Section>
      )}
      {(!isLed || !!data?.companions.length) && (
        <Section title="Companion parts" className="lg:col-span-2">
          {data ? <Companions part={part} companions={data.companions} /> : <Waiting error={error} />}
        </Section>
      )}
    </>
  )
}

/** How many pins the pin table of a chip lists, and the way to it. */
export function PinTableSection({ part }: { part: Part }) {
  return (
    <Section title="Pin table">
      <PinTableSummary part={part} />
    </Section>
  )
}

function PinTableSummary({ part }: { part: Part }) {
  const { data, error } = useQuery({
    queryKey: ['part', part.id, 'pin-table'],
    queryFn: () => request<PinTable>('part/pin-table', { query: { id: part.id } }),
  })
  if (!data) return <Waiting error={error} />
  return (
    <>
      <p className="text-sm text-muted-foreground">
        {data.pins.length
          ? `${count(data.pins.length, 'pin')} from its datasheet, with what each can be.${data.unchecked_by.length ? ` ${joinNames(data.unchecked_by)} filled them in, and you have not checked them yet.` : ''}`
          : 'None yet. List the pins of its package as the datasheet has them, and the pin planner of projects can use them, also without a KiCad symbol.'}
      </p>
      <Button asChild variant="outline" size="sm" className="pointer-coarse:h-10">
        <Link to={pinTableUrl(part.id)}>
          <CpuIcon /> {data.pins.length ? 'Open the pin table' : 'Fill in the pin table'}
        </Link>
      </Button>
    </>
  )
}

const Waiting = ({ error }: { error: unknown }) => (error ? <Problem error={error} /> : <LoadingRows rows={2} />)

function Values({ part, data: { kind, kinds, values, suggested, readiness } }: { part: Part; data: PartData }) {
  const [isEditing, setIsEditing] = useState(false)
  const has = (name: string) => values.some((value) => value.name === name)
  // The output of a regulator for one voltage cannot be set.
  const calculator = has('output_v') && !has('reference_v') ? undefined : CALCULATORS[kind]
  return (
    <>
      <Unchecked part={part} what="values" entries={values} />
      {values.length ? (
        <dl className="grid gap-x-10 gap-y-2 text-sm lg:grid-cols-2">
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
          None yet. The calculators and the pages of a project work with them. Fill them in yourself, or ask an AI agent to read the datasheet.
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
      <ReadyFor part={part} readiness={readiness} onFill={() => setIsEditing(true)} />
      {isEditing && (
        <PartValuesForm part={part} data={{ kind, kinds, values, suggested }} onClose={() => setIsEditing(false)} />
      )}
    </>
  )
}

/** Which features can work with this part, and what the others still need from it. */
function ReadyFor({ part, readiness, onFill }: { part: Part; readiness: Readiness[]; onFill: () => void }) {
  if (!readiness.length) return null
  return (
    <section aria-label="Ready for" className="space-y-2 border-t pt-4 text-sm">
      <h3 className="font-medium">What this part is ready for</h3>
      <ul className="space-y-2">
        {readiness.map(({ feature, title, is_ready, text, go }) => (
          <li key={feature} className="flex items-start gap-2">
            {is_ready ? (
              <CircleCheckIcon role="img" aria-label="Ready" className="mt-0.5 size-4 shrink-0 text-success" />
            ) : (
              <CircleDashedIcon role="img" aria-label="Not yet" className="mt-0.5 size-4 shrink-0 text-warning" />
            )}
            <div className="min-w-0 flex-1">
              <span className="font-medium">{title}</span> <span className="text-muted-foreground">{text}</span>
            </div>
            {!is_ready &&
              (go === 'values' ? (
                <Button variant="ghost" size="sm" className="-my-1 pointer-coarse:h-10" onClick={onFill} aria-label={`Fill in for ${title}`}>
                  Fill in
                </Button>
              ) : (
                <Button asChild variant="ghost" size="sm" className="-my-1 pointer-coarse:h-10">
                  <Link to={placeUrl({ component_id: part.id, go })!} aria-label={`${go === 'files' ? 'Add files' : 'Power profile'} for ${title}`}>
                    {go === 'files' ? 'Add files' : 'Profile'} <ArrowRightIcon />
                  </Link>
                </Button>
              ))}
          </li>
        ))}
      </ul>
    </section>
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
                {companion.note && <CompanionNote note={companion.note} />}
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

const BLANK = { type: 'Capacitors', value: '', highest: '', rating: '', name: '', quantity: '1', purpose: '', note: '', part_id: '', source: '', page: '' }

/** How to choose or size a companion, as its datasheet or the user explains it. */
export function CompanionNote({ note }: { note: string }) {
  return (
    <span className="mt-1 block border-l-2 pl-2 text-xs whitespace-pre-line text-muted-foreground">
      <span className="font-medium text-foreground">How to choose it:</span> {note}
    </span>
  )
}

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
            <LabeledField label="How to choose it" optional className="sm:col-span-2">
              {(id) => (
                <Textarea
                  id={id}
                  maxLength={2000}
                  placeholder="e.g. Its size depends on the regulator that makes the 5 V: take what that regulator's datasheet asks for at its output."
                  value={values.note}
                  onChange={(event) => setValues({ ...values, note: event.target.value })}
                />
              )}
            </LabeledField>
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
