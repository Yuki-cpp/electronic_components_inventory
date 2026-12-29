import { useQuery } from '@tanstack/react-query'
import { useRef, useState, type FormEvent } from 'react'
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router'
import { toast } from 'sonner'

import { Combobox } from '@/components/combobox'
import { BusyButton, LoadingRows, Page, PageHeader, Problem } from '@/components/common'
import { LeaveGuard } from '@/components/leave-guard'
import { CategoryInput, CustomFields, LabeledField, SpecFields, TypeSelect } from '@/components/part-fields'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { request } from '@/lib/api'
import { copyForm, describeValues, readForm, writeForm, type PartValues } from '@/lib/part-form'
import { useApp, useChange, usePart } from '@/lib/queries'
import { backToPart, count, joinNames, partUrl } from '@/lib/text'
import type { Lookup, Part } from '@/lib/types'

/** Where to go when the form is done or cancelled: the page that opened it, if it said so. */
function useBack(fallback: string) {
  const { state } = useLocation()
  const back: unknown = state?.back
  return typeof back === 'string' && back.startsWith('/') && !back.startsWith('//') ? back : fallback
}

export function NewPartPage() {
  // Coming here again, such as for the next part, starts over.
  return <NewPart key={useLocation().key} />
}

function NewPart() {
  const { lookups, enabled, can_manage } = useApp()
  const [parameters] = useSearchParams()
  // Another page can fill in fields, or name a part to look up.
  const { part_number: wanted = '', supplier = '', copy = '', ...prefill } = Object.fromEntries(parameters)
  const [asked, setAsked] = useState({ part_number: wanted, supplier })
  const lookup = useQuery({
    queryKey: ['lookup', asked],
    queryFn: () => request<Lookup>('lookup', { query: asked }),
    enabled: !!asked.part_number,
    staleTime: Infinity,
    retry: false,
  })
  const original = usePart(copy)
  const found = asked.part_number ? lookup.data?.form : null
  const form = found
    ? readForm(found, { quantity: '1' })
    : original.data
      ? copyForm(original.data.form)
      : readForm({}, { component_type: 'Resistors', quantity: '1', ...prefill })
  const isLoading = (!!asked.part_number && lookup.isLoading) || (!!copy && original.isLoading)
  return (
    <Page className="max-w-4xl">
      <PageHeader
        title="Add a part"
        text={
          original.data
            ? `This starts as a copy of ${copy}. Change what is different, and enter the new part number.`
            : 'Fill it in from its part number, or by hand.'
        }
      />
      {lookups.length > 0 ? (
        <LookupForm initial={asked} isBusy={lookup.isLoading} onLookUp={setAsked} />
      ) : (
        enabled.length > 0 && (
          <p className="text-sm text-muted-foreground">
            {!can_manage ? (
              <>Connect to {joinNames(enabled.map(({ name }) => name), 'or')} on the computer that runs the app</>
            ) : (
              <Link to="/settings">Connect to {joinNames(enabled.map(({ name }) => name), 'or')}</Link>
            )}{' '}
            to fill in a part from its part number.
          </p>
        )
      )}
      <Problem error={original.error} />
      {asked.part_number && <Problem error={lookup.error} />}
      {asked.part_number && lookup.data?.existing && <AlreadyThere part={lookup.data.existing} />}
      {isLoading ? (
        <LoadingRows label="Looking up the part" />
      ) : (
        <PartForm
          key={found ? asked.part_number : ''}
          initial={form}
          isNew
          supplier={found ? asked.supplier : undefined}
        />
      )}
    </Page>
  )
}

function LookupForm({
  initial,
  isBusy,
  onLookUp,
}: {
  initial: { part_number: string; supplier: string }
  isBusy: boolean
  onLookUp: (wanted: { part_number: string; supplier: string }) => void
}) {
  const { lookups } = useApp()
  const [number, setNumber] = useState(initial.part_number)
  const names = lookups.map(({ name }) => name)
  const submit = (event: FormEvent) => {
    event.preventDefault()
    const button = (event.nativeEvent as SubmitEvent).submitter as HTMLButtonElement | null
    onLookUp({ part_number: number.trim(), supplier: button?.value || lookups[0].key })
  }
  return (
    <Card>
      <CardContent>
        <form onSubmit={submit} className="flex flex-wrap items-end gap-3" aria-label="Look up a part">
          <LabeledField label={`Fill in from ${joinNames(names, 'or')}`} className="min-w-60 flex-1">
            {(id) => (
              <Input
                id={id}
                required
                maxLength={120}
                autoComplete="off"
                placeholder={`${names.join(', ')} or manufacturer part number`}
                value={number}
                onChange={(event) => setNumber(event.target.value)}
              />
            )}
          </LabeledField>
          {lookups.map(({ key, name }) => (
            <BusyButton
              key={key}
              type="submit"
              value={key}
              variant={key === lookups[0].key ? 'default' : 'outline'}
              busy={isBusy && initial.supplier === key}
              disabled={isBusy}
            >
              {lookups.length === 1 ? 'Look up' : `Look up on ${name}`}
            </BusyButton>
          ))}
        </form>
      </CardContent>
    </Card>
  )
}

function AlreadyThere({ part }: { part: Part }) {
  return (
    <Alert>
      <AlertTitle>You already have this part</AlertTitle>
      <AlertDescription>
        <p>
          <Link to={partUrl(part.id)}>{part.id}</Link>, {count(part.quantity, 'piece')} in stock
          {part.location && ` at ${part.location}`}. Open it to change its stock.
        </p>
      </AlertDescription>
    </Alert>
  )
}

export function EditPartPage() {
  const [parameters] = useSearchParams()
  const id = parameters.get('id') ?? ''
  const { data, error } = usePart(id)
  return (
    <Page className="max-w-4xl">
      <PageHeader title={`Edit ${id}`} />
      {/* Stays as it was opened, even when the part is loaded again while it is being edited. */}
      {data ? <PartForm key={id} initial={readForm(data.form)} id={id} /> : <Problem error={error} />}
      {!data && !error && <LoadingRows label="Loading the part" />}
    </Page>
  )
}

function PartForm({ initial, id: oldId, isNew, supplier }: { initial: PartValues; id?: string; isNew?: boolean; supplier?: string }) {
  const { suggestions, suppliers } = useApp()
  const hasDatasheets = suppliers.some(({ key, is_shop }) => key === supplier && is_shop)
  const navigate = useNavigate()
  const back = useBack('/parts')
  const isNext: unknown = useLocation().state?.isNext
  const [first] = useState(() => JSON.stringify(writeForm(initial)))
  const isDone = useRef(false)
  const [form, setForm] = useState(initial)
  const [wantsDatasheet, setWantsDatasheet] = useState(true)
  const [wantsCadFiles, setWantsCadFiles] = useState(true)
  const { values } = form
  const described = describeValues(values)
  const change = (changes: Record<string, string>) =>
    setForm((old) => ({ ...old, values: { ...old.values, ...changes } }))

  const save = useChange(
    (_wantsNext: boolean) => {
      const afterwards = { supplier, download_datasheet: hasDatasheets && wantsDatasheet, fetch_cad_files: wantsCadFiles }
      const body = { ...writeForm(form), ...(supplier !== undefined && afterwards) }
      return isNew
        ? request<{ message: string; id: string }>('parts', { method: 'POST', body })
        : request<{ message: string; id: string }>('part', { method: 'PUT', query: { id: oldId }, body })
    },
    {
      quiet: true,
      onSuccess: ({ message, id }, wantsNext) => {
        toast.success(message)
        isDone.current = true
        if (wantsNext) {
          const kept = ['component_type', 'category', 'location', 'size_code'].filter((name) => values[name])
          const next = new URLSearchParams(kept.map((name) => [name, values[name]]))
          window.scrollTo(0, 0)
          void navigate(`/parts/new?${next}`, { replace: true, state: { back, isNext: true } })
        } else {
          // Back to the same list with its filters. After a change of the ID, the old address of the details leads nowhere.
          void navigate(backToPart(back, id))
        }
      },
      gone: ({ id }) => (id === oldId || !oldId ? undefined : ['part', oldId]),
    },
  )
  const text = (name: string, props: Omit<React.ComponentProps<typeof Input>, 'name'>) => (id: string) => (
    <Input id={id} autoComplete="off" value={values[name] ?? ''} onChange={(event) => change({ [name]: event.target.value })} {...props} />
  )

  return (
    <form
      aria-label={isNew ? 'New part' : 'Edit the part'}
      className="space-y-6"
      onSubmit={(event) => {
        event.preventDefault()
        save.mutate(((event.nativeEvent as SubmitEvent).submitter as HTMLButtonElement | null)?.value === 'next')
      }}
    >
      <LeaveGuard isChanged={JSON.stringify(writeForm(form)) !== first} isDone={isDone} />
      <Card>
        <CardHeader>
          <CardTitle>Part</CardTitle>
        </CardHeader>
        <CardContent className="grid gap-5 sm:grid-cols-2">
          <LabeledField label="Component type">
            {(id) => <TypeSelect id={id} value={values.component_type} onChange={(component_type) => change({ component_type })} />}
          </LabeledField>
          <LabeledField label="Part ID / MPN">
            {text('id', { required: true, autoFocus: isNext === true, maxLength: 120, placeholder: 'e.g. CRCW060360R4FKEA' })}
          </LabeledField>
          <LabeledField label="Description" className="sm:col-span-2">
            {(id) => (
              <>
                {text('description', {
                  required: !described,
                  maxLength: 200,
                  placeholder: described || 'e.g. RES SMD 60.4 OHM 1% 1/8W 0603',
                  'aria-describedby': `${id}-hint`,
                })(id)}
                {values.component_type !== 'Others' && (
                  <p id={`${id}-hint`} className="text-xs text-muted-foreground">
                    Leave it empty to fill it in from the specifications.
                  </p>
                )}
              </>
            )}
          </LabeledField>
          <LabeledField label={isNew ? 'Quantity to add' : 'Quantity in stock'}>
            {text('quantity', { type: 'number', min: 0, step: 1, required: true })}
          </LabeledField>
          <LabeledField label="Minimum stock" optional>
            {text('minimum_quantity', { type: 'number', min: 0, step: 1, placeholder: 'Runs low below this' })}
          </LabeledField>
          <LabeledField label="Category" optional className="sm:col-span-2">
            {(id) => <CategoryInput id={id} value={values.category ?? ''} onChange={(category) => change({ category })} />}
          </LabeledField>
          <LabeledField label="Storage location" optional>
            {(id) => (
              <Combobox
                id={id}
                placeholder="e.g. Drawer A3"
                options={suggestions.locations}
                value={values.location ?? ''}
                onChange={(location) => change({ location })}
              />
            )}
          </LabeledField>
          <LabeledField label="Datasheet link" optional>
            {text('datasheet_url', { type: 'url', placeholder: 'https://…' })}
          </LabeledField>
        </CardContent>
      </Card>
      {values.component_type !== 'Others' && (
        <Card>
          <CardHeader>
            <CardTitle>Specifications</CardTitle>
          </CardHeader>
          <CardContent className="grid gap-5 sm:grid-cols-2">
            <SpecFields values={values} onChange={change} />
          </CardContent>
        </Card>
      )}
      <Card>
        <CardHeader>
          <CardTitle>Custom fields</CardTitle>
          <CardDescription>Anything else you want to remember about the part.</CardDescription>
        </CardHeader>
        <CardContent>
          <CustomFields form={form} onChange={(customFields) => setForm((old) => ({ ...old, customFields }))} />
        </CardContent>
      </Card>
      {supplier !== undefined && (
        <div className="flex flex-wrap gap-x-5 gap-y-3 text-sm">
          {hasDatasheets && (
            <label className="flex items-center gap-2">
              <Checkbox checked={wantsDatasheet} onCheckedChange={(checked) => setWantsDatasheet(checked === true)} />
              Download the datasheet afterwards
            </label>
          )}
          <label className="flex items-center gap-2">
            <Checkbox checked={wantsCadFiles} onCheckedChange={(checked) => setWantsCadFiles(checked === true)} />
            Fetch KiCad files afterwards
          </label>
        </div>
      )}
      <Problem error={save.error} />
      <div className="flex flex-wrap gap-2">
        <BusyButton type="submit" busy={save.isPending}>
          {isNew ? 'Add to inventory' : 'Save changes'}
        </BusyButton>
        {isNew && (
          <BusyButton type="submit" value="next" variant="outline" busy={save.isPending}>
            Save and add another
          </BusyButton>
        )}
        <Button asChild variant="ghost">
          <Link to={back}>Cancel</Link>
        </Button>
      </div>
    </form>
  )
}
