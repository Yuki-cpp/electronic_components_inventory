import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { cn } from 'cn'
import { CalculatorIcon } from 'lucide-react'
import { useId, useState, type ReactNode } from 'react'
import { Link, useLocation, useSearchParams } from 'react-router'

import { Circuit, LED_COLORS } from '@/components/circuit'
import { Empty, LoadingRows, Page, PageHeader, Problem, Segmented, StockNumber } from '@/components/common'
import { FindButton } from '@/components/find-button'
import { ValueAndSpecs } from '@/components/part-marks'
import { Checkbox } from '@/components/ui/checkbox'
import { Field, FieldDescription, FieldLabel } from '@/components/ui/field'
import { Input } from '@/components/ui/input'
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select'
import { request } from '@/lib/api'
import { useDebounced, useStored } from '@/lib/hooks'
import { useApp } from '@/lib/queries'
import { formatError, partUrl } from '@/lib/text'
import type { Branch, Calculation, CalculatorKind, CalculatorResult } from '@/lib/types'

type Fields = Record<string, string>

const KINDS: { value: CalculatorKind; label: string; text: string; places: string[] }[] = [
  { value: 'divider', label: 'Voltage divider', text: 'Two resistors that turn a voltage into a lower one.', places: ['R1', 'R2'] },
  { value: 'led', label: 'LED resistor', text: 'The resistor that limits the current through an LED.', places: ['R'] },
  { value: 'filter', label: 'RC filter', text: 'A resistor and a capacitor that let only low or only high frequencies pass.', places: ['R', 'C'] },
  { value: 'feedback', label: 'Regulator feedback', text: 'The two resistors that set the output of an adjustable regulator.', places: ['R1', 'R2'] },
]
const COMMON: Fields = { size: '', pairs: '0' }
// Regulators need very different resistors, depending on where they keep their reference voltage.
const REFERENCES: Record<string, Fields> = {
  ground: { reference: 'ground', vref: '0.8', min: '1k', max: '100k' },
  output: { reference: 'output', vref: '1.25', min: '100', max: '270' },
}
const DEFAULTS: Record<CalculatorKind, Fields> = {
  divider: { ...COMMON, vin: '5', vout: '3.3', min: '1k', max: '100k' },
  led: { ...COMMON, supply: '5', color: 'Red', forward: '2', current: '10m', count: '1' },
  filter: { ...COMMON, pass: 'low', frequency: '1k', min: '1k', max: '100k' },
  feedback: { ...COMMON, ...REFERENCES.ground, vout: '3.3' },
}

export function CalculatorsPage() {
  const [parameters, setParameters] = useSearchParams()
  const { value: kind, text, places } = KINDS.find(({ value }) => value === parameters.get('type')) ?? KINDS[0]
  const [saved, setSaved] = useStored<Partial<Record<CalculatorKind, Fields>>>('calculators', {})
  const fields = { ...DEFAULTS[kind], ...saved[kind] }
  const change = (changes: Fields) => setSaved({ ...saved, [kind]: { ...fields, ...changes } })
  const query = useDebounced(JSON.stringify({ kind, fields }))
  const { data, error } = useQuery({
    queryKey: ['calculators', query],
    queryFn: () => {
      const wanted = JSON.parse(query) as { kind: CalculatorKind; fields: Fields }
      return request<Calculation>(`calculators/${wanted.kind}`, { query: wanted.fields })
    },
    // While typing, the last results stay. Those of another calculator would not fit its drawing.
    placeholderData: (previous, last) =>
      last && JSON.parse(String(last.queryKey[1])).kind === kind ? keepPreviousData(previous) : undefined,
  })
  // For a moment after choosing another calculator, the results are still those of the one before.
  const calculation = JSON.parse(query).kind === kind ? data : undefined
  const [chosen, setChosen] = useState('')
  const results = calculation?.results ?? []
  const result = results.find((one) => keyOf(one) === chosen) ?? results[0]
  return (
    <Page>
      <PageHeader title="Calculators" text="They choose from the values you have in stock, and show how close each one gets." />
      <Segmented
        label="Calculator"
        value={kind}
        options={KINDS}
        onChange={(value) => setParameters({ type: value }, { replace: true })}
      />
      <div className="grid items-start gap-6 lg:grid-cols-[20rem_minmax(0,1fr)]">
        <section aria-label="What you need" className="space-y-5 rounded-xl border p-5">
          <p className="text-sm text-muted-foreground">{text}</p>
          <Inputs kind={kind} fields={fields} sizes={calculation?.sizes ?? []} onChange={change} />
        </section>
        <div className="min-w-0 space-y-6">
          <Problem error={error ?? calculation?.errors} />
          <section aria-label="Circuit" className="overflow-hidden rounded-xl border bg-card">
            <div className="grid items-center gap-4 p-5 xl:grid-cols-[minmax(0,1fr)_15rem]">
              <Circuit
                kind={kind}
                fields={fields}
                branches={result?.branches ?? places.map((name) => ({ name, text: '', join: '', pieces: [] }))}
                output={result?.output ?? ''}
              />
              {result && <Outcome result={result} isLoose={kind === 'led'} />}
            </div>
            {result && <Parts branches={result.branches} />}
          </section>
          {!calculation && !error && <LoadingRows rows={4} label="Loading the values" />}
          {calculation?.problem && (
            <Empty icon={CalculatorIcon} title="Nothing to choose from">
              {calculation.problem}
            </Empty>
          )}
          {calculation?.better && <Better better={calculation.better} />}
          {results.length > 1 && (
            <section aria-label="Choices" className="rounded-xl border">
              <h2 className="border-b px-4 py-3 text-sm font-semibold">Best choices from your stock</h2>
              <ul className="divide-y">
                {results.map((one) => (
                  <li key={keyOf(one)}>
                    <button
                      type="button"
                      aria-pressed={one === result}
                      onClick={() => setChosen(keyOf(one))}
                      className="flex min-h-11 w-full items-center gap-3 px-4 py-2 text-left text-sm outline-none hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:ring-inset aria-pressed:bg-primary/8"
                    >
                      <span className="flex min-w-0 flex-1 flex-wrap gap-x-4">
                        {one.branches.map(({ name, text: value }) => (
                          <span key={name}>
                            <span className="text-muted-foreground">{name}</span> <b className="font-semibold">{value}</b>
                          </span>
                        ))}
                      </span>
                      <span className="shrink-0 tabular-nums">{one.output}</span>
                      <ErrorMark error={one.error} isLoose={kind === 'led'} className="w-16 text-right" />
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </div>
      </div>
    </Page>
  )
}

const keyOf = (result: CalculatorResult) => result.branches.map(({ text }) => text).join(', ')

function Inputs({ kind, fields, sizes, onChange }: {
  kind: CalculatorKind
  fields: Fields
  sizes: string[]
  onChange: (changes: Fields) => void
}) {
  const id = useId()
  const input = (name: string, label: string, unit: string, hint?: ReactNode) => (
    <Field className="gap-2">
      <FieldLabel htmlFor={`${id}-${name}`}>{label}</FieldLabel>
      <div className="relative">
        <Input
          id={`${id}-${name}`}
          autoComplete="off"
          className="pr-10 pointer-coarse:h-11"
          value={fields[name]}
          onChange={(event) => onChange({ [name]: event.target.value })}
        />
        <span aria-hidden className="pointer-events-none absolute inset-y-0 right-3 flex items-center text-sm text-muted-foreground">
          {unit}
        </span>
      </div>
      {hint && <FieldDescription className="text-xs">{hint}</FieldDescription>}
    </Field>
  )
  const range = (label: string) => (
    <fieldset className="space-y-2">
      <legend className="text-sm font-medium">{label}</legend>
      <div className="grid grid-cols-2 gap-3">
        {input('min', 'From', 'Ω')}
        {input('max', 'To', 'Ω')}
      </div>
    </fieldset>
  )
  return (
    <div className="space-y-4">
      {kind === 'divider' && (
        <>
          {input('vin', 'Input voltage', 'V')}
          {input('vout', 'Output voltage', 'V')}
          {range('Total of both resistors')}
          <p className="text-xs text-muted-foreground">
            What you connect to the output lowers its voltage, unless it draws far less current than the resistors.
          </p>
        </>
      )}
      {kind === 'led' && (
        <>
          {input('supply', 'Supply voltage', 'V')}
          <Field className="gap-2">
            <FieldLabel htmlFor={`${id}-color`}>LED color</FieldLabel>
            <NativeSelect
              id={`${id}-color`}
              className="pointer-coarse:h-11"
              value={fields.color}
              onChange={({ target }) => onChange({ color: target.value, forward: LED_COLORS[target.value].voltage })}
            >
              {Object.keys(LED_COLORS).map((color) => (
                <NativeSelectOption key={color}>{color}</NativeSelectOption>
              ))}
            </NativeSelect>
          </Field>
          {input('forward', 'Forward voltage', 'V', 'Typical for the color. Better take it from the datasheet: many green LEDs need about 3 V.')}
          {input('current', 'Current', 'A', 'Such as 10m for 10 mA. The app never suggests a resistor that gives clearly more.')}
          {input('count', 'LEDs in a row', '')}
        </>
      )}
      {kind === 'filter' && (
        <>
          <Segmented
            label="What passes"
            value={fields.pass}
            options={[{ value: 'low', label: 'Low-pass' }, { value: 'high', label: 'High-pass' }]}
            onChange={(pass) => onChange({ pass })}
          />
          {input('frequency', 'Cutoff frequency (−3 dB)', 'Hz')}
          {range('Resistor')}
        </>
      )}
      {kind === 'feedback' && (
        <>
          <Field className="gap-2">
            <FieldLabel htmlFor={`${id}-reference`}>Reference voltage is across</FieldLabel>
            <NativeSelect
              id={`${id}-reference`}
              className="pointer-coarse:h-11"
              value={fields.reference}
              onChange={({ target }) => onChange(REFERENCES[target.value])}
            >
              <NativeSelectOption value="ground">R2, as in most regulators</NativeSelectOption>
              <NativeSelectOption value="output">R1, as in the LM317</NativeSelectOption>
            </NativeSelect>
          </Field>
          {input('vref', 'Reference voltage', 'V', 'From the datasheet, also called feedback voltage.')}
          {input('vout', 'Output voltage', 'V')}
          {range(fields.reference === 'output' ? 'R1, from the output to ADJ' : 'R2, from FB to ground')}
        </>
      )}
      <Field className="gap-2">
        <FieldLabel htmlFor={`${id}-size`}>Size of the resistors</FieldLabel>
        <NativeSelect
          id={`${id}-size`}
          className="pointer-coarse:h-11"
          value={fields.size}
          onChange={({ target }) => onChange({ size: target.value })}
        >
          <NativeSelectOption value="">Any</NativeSelectOption>
          {[...new Set([...sizes, fields.size])].filter(Boolean).map((size) => (
            <NativeSelectOption key={size}>{size}</NativeSelectOption>
          ))}
        </NativeSelect>
      </Field>
      <Field orientation="horizontal">
        <Checkbox
          id={`${id}-pairs`}
          checked={fields.pairs === '1'}
          onCheckedChange={(checked) => onChange({ pairs: checked === true ? '1' : '0' })}
        />
        <FieldLabel htmlFor={`${id}-pairs`} className="font-normal">
          Allow two resistors in place of one
        </FieldLabel>
      </Field>
    </div>
  )
}

/** An LED looks the same with a fifth less current, so `isLoose` judges less strictly. */
function ErrorMark({ error, isLoose, className }: { error: number; isLoose: boolean; className?: string }) {
  const size = Math.abs(error) / (isLoose ? 4 : 1)
  return (
    <span
      className={cn('shrink-0 font-medium tabular-nums', size < 1.05 ? 'text-success' : size < 5.05 ? 'text-muted-foreground' : 'text-warning', className)}
    >
      {formatError(error)}
    </span>
  )
}

function Outcome({ result, isLoose }: { result: CalculatorResult; isLoose: boolean }) {
  const rows: [string, ReactNode][] = [
    ['Error', <ErrorMark key="error" error={result.error} isLoose={isLoose} />],
    ...(result.range ? [['With the tolerances', `${result.range[0]} to ${result.range[1]}`] as [string, ReactNode]] : []),
    ...result.details,
  ]
  return (
    <div>
      <p className="text-3xl font-semibold tracking-tight tabular-nums" aria-live="polite">
        {result.output}
      </p>
      <dl className="mt-3 space-y-2 text-sm">
        {rows.map(([label, value]) => (
          <div key={label}>
            <dt className="text-xs text-muted-foreground">{label}</dt>
            <dd className="tabular-nums">{value}</dd>
          </div>
        ))}
      </dl>
    </div>
  )
}

/** Which parts to take for each place, and where they are. */
function Parts({ branches }: { branches: Branch[] }) {
  return (
    <ul aria-label="Parts to use" className="divide-y border-t">
      {branches.flatMap(({ name, pieces }) =>
        pieces.map(({ text, power, is_unchecked, parts: [part, ...others] }, index) => (
          <li key={`${name}-${index}`} className="flex items-center gap-3 px-5 py-3 text-sm">
            <span className="w-7 shrink-0 font-semibold text-primary">{name}</span>
            <span className="min-w-0 flex-1">
              <Link to={partUrl(part.id)} className="block wrap-anywhere hover:underline">
                <ValueAndSpecs part={part} />
              </Link>
              <span className="block text-xs wrap-anywhere text-muted-foreground">
                {part.id}
                {part.location && ` · ${part.location}`}
              </span>
              {is_unchecked && (
                <span className="block text-xs text-warning">Its power rating is not filled in. It must take {power}.</span>
              )}
              {others.length > 0 && (
                <span className="block text-xs wrap-anywhere text-muted-foreground">
                  Other {text}:{' '}
                  {others.map((other, place) => (
                    <span key={other.id}>
                      {place > 0 && ', '}
                      <Link to={partUrl(other.id)} className="underline underline-offset-4 hover:text-foreground">
                        {other.id}
                      </Link>
                    </span>
                  ))}
                </span>
              )}
            </span>
            <StockNumber quantity={part.quantity} isLow={part.is_low} minimum={part.minimum_quantity} />
            {part.location && <FindButton id={part.id} location={part.location} />}
          </li>
        )),
      )}
    </ul>
  )
}

/** What the user could buy to get closer. */
function Better({ better }: { better: NonNullable<Calculation['better']> }) {
  const { ready, enabled } = useApp()
  const { pathname, search } = useLocation()
  const supplier = (ready.length ? ready : enabled)[0]
  return (
    <p className="rounded-xl border border-dashed px-4 py-3 text-sm text-muted-foreground">
      {better.values.some(({ search: wanted }) => wanted)
        ? 'Closer, but not in your stock:'
        : 'Closer, but yours are too few or cannot take the power:'}{' '}
      {better.values.map(({ name, text, power, search: wanted }, index) => (
        <span key={name}>
          {index > 0 && ' and '}
          {name}{' '}
          {wanted && supplier ? (
            <Link
              to={`/supplier-search?${new URLSearchParams({ ...wanted, supplier: supplier.key })}`}
              state={{ back: pathname + search }}
              aria-label={`Find ${text} on ${supplier.name}`}
              className="font-medium text-foreground underline underline-offset-4"
            >
              {text}
            </Link>
          ) : (
            <b className="font-medium text-foreground">{text}</b>
          )}
          {power && `, which must take ${power},`}
        </span>
      ))}{' '}
      for {better.output} ({formatError(better.error)}).
    </p>
  )
}
