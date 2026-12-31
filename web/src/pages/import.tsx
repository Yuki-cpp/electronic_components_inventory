import { useQuery } from '@tanstack/react-query'
import { FileUpIcon } from 'lucide-react'
import { memo, useCallback, useState, type FormEvent } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'
import { toast } from 'sonner'

import { Combobox } from '@/components/combobox'
import { BusyButton, Loading, LoadingRows, OutLink, Page, PageHeader, Problem } from '@/components/common'
import { ImportedNote, ImportedOrders, showDay } from '@/components/imported-orders'
import { LabelScan } from '@/components/label-scan'
import { CategoryInput, CustomFields, LabeledField, SpecFields, TypeSelect } from '@/components/part-fields'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select'
import { request } from '@/lib/api'
import { readForm, writeForm, type PartValues } from '@/lib/part-form'
import { useApp, useChange } from '@/lib/queries'
import { count, joinNames, partUrl } from '@/lib/text'
import type { Review, ReviewRow } from '@/lib/types'

export function ImportPage() {
  const [parameters] = useSearchParams()
  const token = parameters.get('review')
  return token ? <ReviewPage key={token} token={token} /> : <ChooseOrder />
}

function ChooseOrder() {
  const { enabled, shops, can_manage, is_server } = useApp()
  const navigate = useNavigate()
  const readers = enabled.filter((supplier) => supplier.can_read_orders)
  const lcsc = enabled.find(({ key }) => key === 'lcsc')
  const digikey = enabled.find(({ key }) => key === 'digikey')
  const [number, setNumber] = useState('')
  const [files, setFiles] = useState<File[]>([])
  const start = { quiet: true, onSuccess: ({ token }: { token: string }) => void navigate(`/import?review=${token}`) }
  const byNumber = useChange(
    (supplier: string) =>
      request<{ token: string }>('orders/number', { method: 'POST', body: { supplier, order_number: number } }),
    start,
  )
  const byPdf = useChange(() => {
    const body = new FormData()
    for (const file of files) body.append('pdf', file)
    return request<{ token: string }>('orders/pdf', { method: 'POST', body })
  }, start)
  const settings = (hash: string, text: string) =>
    !can_manage ? <>{text} on the computer that runs the app</> : <Link to={`/settings#${hash}`}>{text}</Link>

  return (
    <Page className="max-w-3xl">
      <PageHeader
        title="Import an order"
        text={`Enter the order number, scan a label${digikey || lcsc ? ' or choose order files' : ''}. Then check the details and choose which lines to add or restock.`}
      />
      <Card>
        <CardHeader>
          <CardTitle>From the order number</CardTitle>
          {readers.length > 0 && (
            <CardDescription>
              It's in your order history on the supplier's website: the order number, or one of its sales order numbers. The order must belong to the account you connected.
              {readers.some(({ key }) => key === 'mouser') && ' For Mouser, the web order number works too.'}
            </CardDescription>
          )}
        </CardHeader>
        <CardContent className="space-y-4">
          <Problem error={byNumber.error} />
          {readers.length > 0 && (
            <form
              className="flex flex-wrap items-end gap-3"
              onSubmit={(event: FormEvent) => {
                event.preventDefault()
                const button = (event.nativeEvent as SubmitEvent).submitter as HTMLButtonElement | null
                byNumber.mutate(button?.value || readers[0].key)
              }}
            >
              <LabeledField label={`${joinNames(readers.map(({ name }) => name), 'or')} sales order number`} className="min-w-60 flex-1">
                {(id) => (
                  <Input
                    id={id}
                    inputMode="numeric"
                    autoComplete="off"
                    required
                    maxLength={20}
                    value={number}
                    onChange={(event) => setNumber(event.target.value)}
                  />
                )}
              </LabeledField>
              {readers.map(({ key, name }, index) => (
                <BusyButton
                  key={key}
                  type="submit"
                  value={key}
                  variant={index ? 'outline' : 'default'}
                  busy={byNumber.isPending && byNumber.variables === key}
                  disabled={byNumber.isPending}
                >
                  {readers.length === 1 ? 'Get order' : `Get from ${name}`}
                </BusyButton>
              ))}
            </form>
          )}
          {enabled
            .filter((supplier) => !supplier.can_read_orders && supplier.is_shop)
            .map(({ key, name }) => (
              <p key={key} className="text-sm text-muted-foreground">
                {key === 'mouser' ? (
                  <>
                    To import Mouser orders from their number, {settings('mouser', 'add the Mouser key for carts and orders')}.
                    Mouser has to approve that key first. The Search API key cannot open orders.
                  </>
                ) : (
                  <>
                    To import {name} orders from their number, {settings(key, `connect to ${name}`)}.
                  </>
                )}
              </p>
            ))}
          {!shops.length && (
            <p className="text-sm text-muted-foreground">
              To import an order from its number, {settings('digikey', 'turn on DigiKey or Mouser')}.
            </p>
          )}
        </CardContent>
      </Card>
      {enabled.length > 0 && <LabelScan />}
      {digikey && (
        <Card>
          <CardHeader>
            <CardTitle>From DigiKey order PDFs</CardTitle>
            <CardDescription>
              You can choose several. {!can_manage || is_server ? 'They are read on the computer that runs the app' : 'They are read on this computer'} and
              not saved. Each can have up to 5 MB and 100 order lines.
              {digikey.is_ready && ' The part numbers are looked up on DigiKey.'}
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form
              className="space-y-4"
              onSubmit={(event) => {
                event.preventDefault()
                byPdf.mutate()
              }}
            >
              <Problem error={byPdf.error} />
              <LabeledField label="DigiKey sales-order PDFs">
                {(id) => (
                  <Input
                    id={id}
                    type="file"
                    multiple
                    required
                    accept="application/pdf,.pdf"
                    onChange={(event) => setFiles([...(event.target.files ?? [])])}
                  />
                )}
              </LabeledField>
              <BusyButton type="submit" busy={byPdf.isPending} disabled={!files.length}>
                <FileUpIcon /> Read {files.length > 1 ? `${files.length} orders` : 'the order'}
              </BusyButton>
            </form>
          </CardContent>
        </Card>
      )}
      {lcsc && <LcscFile onStart={start} />}
      <ImportedOrders />
    </Page>
  )
}

function LcscFile({ onStart }: { onStart: { quiet: boolean; onSuccess: (reply: { token: string }) => void } }) {
  const [file, setFile] = useState<File | null>(null)
  const [number, setNumber] = useState('')
  const read = useChange((chosen: File) => {
    const body = new FormData()
    body.append('file', chosen)
    body.append('order_number', number)
    return request<{ token: string }>('orders/file', { method: 'POST', body })
  }, onStart)
  return (
    <Card role="region" aria-label="From an LCSC order file">
      <CardHeader>
        <CardTitle>From an LCSC order file</CardTitle>
        <CardDescription>
          Open the order on LCSC's website and export it as a CSV file. The app needs its columns “LCSC Part Number” and “Order
          Qty.”. The file is not saved.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form
          className="space-y-4"
          onSubmit={(event) => {
            event.preventDefault()
            if (file) read.mutate(file)
          }}
        >
          <Problem error={read.error} />
          <LabeledField label="LCSC order file">
            {(id) => (
              <Input
                id={id}
                type="file"
                required
                accept=".csv,text/csv"
                onChange={(event) => setFile(event.target.files?.[0] ?? null)}
              />
            )}
          </LabeledField>
          <LabeledField label="Number of the LCSC order" optional>
            {(id) => (
              <Input id={id} autoComplete="off" maxLength={40} value={number} onChange={(event) => setNumber(event.target.value)} />
            )}
          </LabeledField>
          <BusyButton type="submit" busy={read.isPending} disabled={!file}>
            <FileUpIcon /> Read the file
          </BusyButton>
        </form>
      </CardContent>
    </Card>
  )
}

function ReviewPage({ token }: { token: string }) {
  const { data, error } = useQuery({
    queryKey: ['review', token],
    queryFn: () => request<Review>('orders/review', { query: { token } }),
    staleTime: Infinity,
    retry: false,
  })
  return (
    <Page className="max-w-5xl">
      <PageHeader title="Review the order" text="Check each line. Nothing is saved until you import it.">
        <Button asChild variant="outline">
          <Link to="/import">Choose other orders</Link>
        </Button>
      </PageHeader>
      <Problem error={error} />
      {data ? (
        <ReviewForm token={token} review={data} />
      ) : (
        !error && (
          <>
            <Loading>Reading the order and looking up its parts…</Loading>
            <LoadingRows label="Loading the order" />
          </>
        )
      )}
    </Page>
  )
}

interface Line {
  action: ReviewRow['action']
  targetId: string
  form: PartValues
}

function readLine(row: ReviewRow): Line {
  const form = readForm(row.form)
  form.values.category = (form.values.category ?? '').replaceAll(' - ', ' › ')
  return { action: row.action, targetId: row.target_id, form }
}

function ReviewForm({ token, review }: { token: string; review: Review }) {
  const { suggestions, can_manage } = useApp()
  const navigate = useNavigate()
  const { supplier } = review
  const hasDatasheets = supplier.is_shop && supplier.is_ready
  const [lines, setLines] = useState(() => review.rows.map(readLine))
  const [location, setLocation] = useState('')
  const [wantsDatasheets, setWantsDatasheets] = useState(hasDatasheets)
  const [wantsCadFiles, setWantsCadFiles] = useState(true)
  const change = useCallback(
    (index: number, update: (line: Line) => Line) =>
      setLines((old) => old.map((line, at) => (at === index ? update(line) : line))),
    [],
  )
  const commit = useChange(
    () =>
      request<{ message: string }>('orders/commit', {
        method: 'POST',
        body: {
          token,
          lines: lines.map(({ action, targetId, form }) => ({ ...writeForm(form), action, target_id: targetId })),
          download_datasheets: hasDatasheets && wantsDatasheets,
          fetch_cad_files: wantsCadFiles,
        },
      }),
    {
      quiet: true,
      onSuccess: ({ message }) => {
        toast.success(message)
        void navigate('/parts')
      },
    },
  )
  const added = lines.filter((line) => line.action === 'new').length
  const restocked = lines.filter((line) => line.action === 'update').length
  const fillLocation = () => {
    const place = location.trim()
    setLines((old) =>
      old.map((line) =>
        line.action === 'new' ? { ...line, form: { ...line.form, values: { ...line.form.values, location: place } } } : line,
      ),
    )
    toast.success(`Filled in on ${count(added, 'line')}.`)
  }
  return (
    <form
      className="space-y-6"
      aria-label="Order lines"
      onSubmit={(event) => {
        event.preventDefault()
        commit.mutate()
      }}
    >
      {review.files.length > 0 && (
        <Alert variant={review.files.some((file) => file.error) ? 'destructive' : 'default'}>
          <AlertTitle>
            {review.files.filter((file) => !file.error).length} of {count(review.files.length, 'PDF')} will be imported
          </AlertTitle>
          <AlertDescription>
            <ul className="list-disc pl-4">
              {review.files.map((file, index) => (
                <li key={index} className="wrap-anywhere">
                  {file.name}: {file.error || count(file.lines ?? 0, 'line')}
                </li>
              ))}
            </ul>
          </AlertDescription>
        </Alert>
      )}
      <ImportedNote rows={review.rows} />
      {review.lookup_error ? (
        <Problem
          error={[
            `Some details could not be looked up on ${supplier.name}: ${review.lookup_error} Those lines only show what the order says.`,
          ]}
        />
      ) : (
        !supplier.is_ready && (
          <Alert>
            <AlertDescription>
              <p>
                {!can_manage ? `Connect to ${supplier.name} on the computer that runs the app` : <Link to={`/settings#${supplier.key}`}>Connect to {supplier.name}</Link>}{' '}
                to fill in full details and datasheets. These lines only show what the order says.
              </p>
            </AlertDescription>
          </Alert>
        )
      )}
      {added > 1 && (
        <div className="flex flex-wrap items-end gap-3 rounded-lg border bg-muted/30 p-4">
          <LabeledField label="Same storage location for all new parts" className="min-w-60 flex-1 sm:max-w-sm">
            {(id) => (
              <Combobox
                id={id}
                placeholder="e.g. Drawer A3"
                options={suggestions.locations}
                value={location}
                onChange={setLocation}
                onKeyDown={(event) => {
                  // Enter would import the whole order.
                  if (event.key !== 'Enter') return
                  event.preventDefault()
                  fillLocation()
                }}
              />
            )}
          </LabeledField>
          <Button type="button" variant="outline" onClick={fillLocation}>
            Fill in on every line
          </Button>
        </div>
      )}
      <ul className="space-y-4">
        {review.rows.map((row, index) => (
          <li key={index}>
            <LineCard row={row} line={lines[index]} index={index} review={review} onChange={change} />
          </li>
        ))}
      </ul>
      <div className="sticky bottom-0 z-10 -mx-4 space-y-3 border-t bg-background p-4 md:-mx-6 md:px-6">
        <Problem error={commit.error} />
        <div className="flex flex-wrap items-center gap-x-5 gap-y-3">
          {hasDatasheets && (
            <label className="flex items-center gap-2 text-sm">
              <Checkbox checked={wantsDatasheets} onCheckedChange={(checked) => setWantsDatasheets(checked === true)} />
              Download datasheets afterwards
            </label>
          )}
          <label className="flex items-center gap-2 text-sm">
            <Checkbox checked={wantsCadFiles} onCheckedChange={(checked) => setWantsCadFiles(checked === true)} />
            Fetch KiCad files afterwards
          </label>
          <p className="text-sm text-muted-foreground" role="status">
            {added} new, {restocked} restocked, {lines.length - added - restocked} skipped
          </p>
          <div className="ml-auto flex gap-2">
            <Button asChild variant="ghost">
              <Link to="/parts">Cancel</Link>
            </Button>
            <BusyButton type="submit" busy={commit.isPending} disabled={!added && !restocked}>
              Import {count(added + restocked, 'line')}
            </BusyButton>
          </div>
        </div>
      </div>
    </form>
  )
}

const LineCard = memo(function LineCard({
  row,
  line,
  index,
  review,
  onChange,
}: {
  row: ReviewRow
  line: Line
  index: number
  review: Review
  onChange: (index: number, update: (line: Line) => Line) => void
}) {
  const { suggestions } = useApp()
  const { values } = line.form
  const change = (changes: Record<string, string>) =>
    onChange(index, (old) => ({ ...old, form: { ...old.form, values: { ...old.form.values, ...changes } } }))
  const text = (name: string, props: Omit<React.ComponentProps<typeof Input>, 'name'> = {}) => (id: string) => (
    <Input id={id} autoComplete="off" value={values[name] ?? ''} onChange={(event) => change({ [name]: event.target.value })} {...props} />
  )
  const details = [row.line.attribute_source, row.line.manufacturer, row.line.supplier_part_number].filter(Boolean)
  // Exact matches come first, because one of them is most likely the part.
  const targets = [...review.targets].sort(
    (one, other) => Number(row.matches.includes(other.id)) - Number(row.matches.includes(one.id)),
  )
  return (
    <Card role="group" aria-label={`Order line ${row.line.line_number}`} className={line.action === 'skip' ? 'opacity-70' : undefined}>
      <CardHeader>
        <CardDescription>
          Order line {row.line.line_number}, {count(row.line.ordered_quantity, 'piece')}
        </CardDescription>
        <CardTitle className="wrap-anywhere">{row.line.manufacturer_part_number}</CardTitle>
        <CardDescription className="wrap-anywhere">
          {details.join(' · ')}
          {!!row.line.sources?.length && (
            <span className="block">
              From {row.line.sources.map((source) => `${source.order} line ${source.line} (${source.quantity})`).join(', ')}
            </span>
          )}
          {row.imported && (
            <span className="block font-medium text-warning">
              {row.imported.quantity.toLocaleString('en-US')} already imported on {showDay(row.imported.imported_at)}
              {row.imported.left > 0 && `, ${row.imported.left.toLocaleString('en-US')} left`}
            </span>
          )}
        </CardDescription>
        <CardAction>
          <OutLink href={row.line.product_url} className="text-sm">
            {review.supplier.name}
          </OutLink>
        </CardAction>
      </CardHeader>
      <CardContent className="space-y-5">
        <div className="grid gap-5 sm:grid-cols-2">
          <LabeledField label="For this line">
            {(id) => (
              <NativeSelect
                id={id}
                value={line.action}
                onChange={(event) => {
                  const action = event.target.value as Line['action']
                  onChange(index, (old) => ({ ...old, action }))
                }}
              >
                <NativeSelectOption value="new">Add as a new part</NativeSelectOption>
                <NativeSelectOption value="update">Restock a part you have</NativeSelectOption>
                <NativeSelectOption value="skip">Skip this line</NativeSelectOption>
              </NativeSelect>
            )}
          </LabeledField>
          {line.action !== 'skip' && (
            <LabeledField label="Quantity to add">{text('quantity', { type: 'number', min: 1, step: 1, required: true })}</LabeledField>
          )}
          {line.action === 'update' && (
            <LabeledField label="Part to restock" className="sm:col-span-2">
              {(id) => (
                <>
                  <NativeSelect
                    id={id}
                    required
                    value={line.targetId}
                    onChange={(event) => {
                      const targetId = event.target.value
                      onChange(index, (old) => ({ ...old, targetId }))
                    }}
                  >
                    <NativeSelectOption value="">Choose a part…</NativeSelectOption>
                    {targets.map((target) => (
                      <NativeSelectOption key={target.id} value={target.id}>
                        {target.id}, {target.description} ({target.quantity} in stock)
                      </NativeSelectOption>
                    ))}
                  </NativeSelect>
                  {line.targetId && (
                    <Link to={partUrl(line.targetId)} target="_blank" className="w-fit text-xs text-muted-foreground underline underline-offset-4">
                      Open {line.targetId} in a new tab
                    </Link>
                  )}
                </>
              )}
            </LabeledField>
          )}
        </div>
        {line.action === 'new' && (
          <>
            <div className="grid gap-5 sm:grid-cols-2">
              <LabeledField label="Component type">
                {(id) => <TypeSelect id={id} value={values.component_type} onChange={(component_type) => change({ component_type })} />}
              </LabeledField>
              <LabeledField label="Part ID / MPN">{text('id', { required: true, maxLength: 120 })}</LabeledField>
              <LabeledField label="Description" className="sm:col-span-2">
                {text('description', { required: true, maxLength: 200 })}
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
                    onChange={(place) => change({ location: place })}
                  />
                )}
              </LabeledField>
              <LabeledField label="Datasheet link" optional>
                {text('datasheet_url', { type: 'url', placeholder: 'https://…' })}
              </LabeledField>
              <SpecFields values={values} onChange={change} />
            </div>
            <details className="rounded-lg border">
              <summary className="px-4 py-3 text-sm font-medium">
                Product attributes and order details ({line.form.customFields.length})
              </summary>
              <div className="border-t p-4">
                <CustomFields
                  noun="attribute"
                  form={line.form}
                  onChange={(customFields) => onChange(index, (old) => ({ ...old, form: { ...old.form, customFields } }))}
                />
              </div>
            </details>
          </>
        )}
      </CardContent>
    </Card>
  )
})
