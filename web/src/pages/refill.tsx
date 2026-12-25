import { useQuery, useQueryClient } from '@tanstack/react-query'
import { cn } from 'cn'
import { ShoppingCartIcon, XIcon } from 'lucide-react'
import { useEffect, useId, useRef, useState } from 'react'
import { Link } from 'react-router'

import { BusyButton, Empty, Loading, LoadingRows, OutLink, Page, PageHeader, Problem, Spinner } from '@/components/common'
import { LabeledField } from '@/components/part-fields'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { ApiError, request } from '@/lib/api'
import { useApp, useChange } from '@/lib/queries'
import { count, joinNames, partUrl } from '@/lib/text'
import type { CreatedReply, Offer, RefillItem, RefillList, RefillPrices, Supplier, SupplierKey } from '@/lib/types'
import { toast } from 'sonner'

export function RefillPage() {
  const app = useApp()
  const { ready, enabled, can_manage } = app
  const client = useQueryClient()
  const list = useQuery({ queryKey: ['refill'], queryFn: () => request<RefillList>('refill') })
  const items = list.data?.items ?? []
  // The prices depend on the parts, the quantities and the choices, so any change of those asks again.
  const shown = JSON.stringify(items.map(({ id, quantity, supplier }) => [id, quantity, supplier]))
  const prices = useQuery({
    queryKey: ['prices', shown, ready.map(({ key }) => key)],
    queryFn: ({ signal }) => request<RefillPrices>('refill/prices', { signal }),
    enabled: items.length > 0 && ready.length > 0,
    placeholderData: (old) => old,
    staleTime: 60_000,
    retry: false,
  })
  const [created, setCreated] = useState<CreatedReply | null>(null)

  const change = useChange((body: Record<string, unknown>) => request('refill/items', { method: 'PATCH', body }))
  const remove = useChange((item: number | 'all') =>
    request('refill/items', { method: 'DELETE', query: item === 'all' ? { all: 1 } : { item } }),
  )
  const restore = useChange(() => request<{ message: string }>('refill/restore', { method: 'POST', body: {} }), {
    onSuccess: ({ message }) => void toast.success(message),
  })
  const clear = () =>
    remove.mutate('all', {
      onSuccess: () =>
        void toast.success('The refill list was cleared.', {
          duration: 15_000,
          action: { label: 'Undo', onClick: () => restore.mutate() },
        }),
    })
  // A list or a cart is made from what is saved, so it has to wait while something changes.
  const isSettled =
    prices.isSuccess && !prices.isFetching && !prices.isPlaceholderData && !change.isPending && !remove.isPending && !list.isFetching
  const names = joinNames(ready.map(({ name }) => name))
  const isCompared = ready.length > 1

  return (
    <Page>
      <PageHeader
        title="Refill list"
        text={
          <>
            Tick parts under “Refill” in <Link to="/parts">the parts list</Link>, or add everything that runs low.{' '}
            {isCompared
              ? 'Then choose where to buy each part, and create a DigiKey list and a Mouser cart.'
              : ready[0]?.key === 'mouser'
                ? 'Then create one Mouser cart with all of them.'
                : 'Then create one DigiKey list with all of them.'}
          </>
        }
      />
      <LowStock />
      {created && (
        <Alert>
          <AlertDescription>
            <p>{created.message}</p>
            <OutLink href={created.link.url} className="font-medium text-foreground">
              {created.link.label}
            </OutLink>
          </AlertDescription>
        </Alert>
      )}
      <Problem error={list.error} />
      {!list.data ? (
        !list.error && <LoadingRows label="Loading the refill list" />
      ) : items.length === 0 ? (
        <Empty icon={ShoppingCartIcon} title="Nothing to refill yet">
          Tick “Refill” next to a part in <Link to="/parts">the parts list</Link>, or open a part and tick “On the refill list”.
        </Empty>
      ) : (
        <>
          {isCompared && (
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <span className="text-muted-foreground">Buy</span>
              <Button variant="outline" size="sm" className="pointer-coarse:h-10" onClick={() => change.mutate({ supplier: '' })}>
                Each part where it is cheapest
              </Button>
              {ready.map(({ key, name }) => (
                <Button key={key} variant="outline" size="sm" className="pointer-coarse:h-10" onClick={() => change.mutate({ supplier: key })}>
                  Everything at {name}
                </Button>
              ))}
            </div>
          )}
          {prices.isFetching && <Loading>Getting prices from {names}…</Loading>}
          <Problem error={prices.error}>
            <Button size="sm" variant="outline" onClick={() => prices.refetch()}>
              Try again
            </Button>
          </Problem>
          <Problem error={prices.data?.problem ? [prices.data.problem] : null} />
          {prices.data && !prices.data.can_compare && isCompared && (
            <Alert>
              <AlertDescription>
                The suppliers' prices are in different currencies, so the cheapest cannot be chosen for you.
              </AlertDescription>
            </Alert>
          )}
          <ul className="divide-y rounded-lg border" aria-label="Parts to refill">
            {items.map((item) => (
              <Item
                key={item.id}
                item={item}
                maxQuantity={list.data.max_quantity}
                suppliers={ready}
                prices={prices.error ? undefined : prices.data?.rows.find((row) => row.id === item.id)}
                isLoading={prices.isFetching}
                onQuantity={(quantity) => change.mutate({ item: String(item.id), quantity })}
                onSupplier={(supplier) => change.mutate({ item: String(item.id), supplier })}
                onRemove={() => remove.mutate(item.id)}
              />
            ))}
          </ul>
          {prices.data && !prices.error && <Totals prices={prices.data} suppliers={ready} />}
          <p className="text-xs text-muted-foreground">
            Prices are before shipping and tax.{' '}
            {(ready.some(({ key }) => key === 'digikey') || !ready.length) && (
              <>
                DigiKey's are for {list.data.site_name} in {list.data.currency}.{' '}
                {can_manage && <Link to="/settings#digikey">Change country</Link>}{' '}
              </>
            )}
            {ready.some(({ key }) => key === 'mouser') && "Mouser's are for the country of your Mouser account."}
          </p>
          <div className="grid gap-4 lg:grid-cols-2">
            {(ready.length ? ready : enabled).map((supplier) => (
              <Buy
                key={supplier.key}
                supplier={supplier}
                listName={list.data.list_name}
                prices={prices.error ? undefined : prices.data}
                isSettled={isSettled}
                onCreated={(reply) => {
                  setCreated(reply)
                  void client.removeQueries({ queryKey: ['prices'] })
                  window.scrollTo({ top: 0, behavior: 'smooth' })
                }}
              />
            ))}
          </div>
          <Button variant="outline" className="w-fit" disabled={remove.isPending} onClick={clear}>
            Clear the refill list
          </Button>
        </>
      )}
    </Page>
  )
}

function LowStock() {
  const { counts } = useApp()
  const id = useId()
  const [limit, setLimit] = useState('10')
  const add = useChange(
    (body: { below: string } | { limit: string }) =>
      request<{ message: string }>('refill/low', { method: 'POST', body }),
    { onSuccess: ({ message }) => void toast.success(message) },
  )
  return (
    <div className="flex flex-wrap items-center gap-x-8 gap-y-3 rounded-lg border bg-muted/30 p-4 text-sm">
      {counts.low > 0 && (
        <div className="flex items-center gap-3">
          <span>{count(counts.low, 'part')} below their minimum stock</span>
          <BusyButton size="sm" busy={add.isPending} onClick={() => add.mutate({ below: 'minimum' })}>
            Add
          </BusyButton>
        </div>
      )}
      <form
        className="flex flex-wrap items-center gap-2"
        onSubmit={(event) => {
          event.preventDefault()
          add.mutate({ limit })
        }}
      >
        <label htmlFor={id}>Parts without a minimum, with</label>
        <Input
          id={id}
          type="number"
          min={0}
          step={1}
          required
          className="h-8 w-20 bg-background"
          value={limit}
          onChange={(event) => setLimit(event.target.value)}
        />
        <span>or fewer in stock</span>
        <BusyButton type="submit" size="sm" variant="outline" busy={add.isPending}>
          Add
        </BusyButton>
      </form>
    </div>
  )
}

function Item({
  item,
  maxQuantity,
  suppliers,
  prices,
  isLoading,
  onQuantity,
  onSupplier,
  onRemove,
}: {
  item: RefillItem
  maxQuantity: number
  suppliers: Supplier[]
  prices: RefillPrices['rows'][number] | undefined
  isLoading: boolean
  onQuantity: (quantity: number) => void
  onSupplier: (supplier: SupplierKey) => void
  onRemove: () => void
}) {
  return (
    <li className="grid gap-x-6 gap-y-4 p-4 text-sm lg:grid-cols-[minmax(14rem,1fr)_auto_auto] lg:items-start">
      <div className="flex min-w-0 items-start justify-between gap-2">
        <div className="min-w-0">
          {item.component ? (
            <Link to={partUrl(item.part_number)} className="font-medium underline-offset-4 hover:underline">
              {item.description || item.part_number}
            </Link>
          ) : (
            <span className="font-medium">{item.description || item.part_number}</span>
          )}
          <p className="text-muted-foreground wrap-anywhere">{item.part_number}</p>
          <p className={cn('text-xs', item.component?.quantity === 0 ? 'text-destructive' : 'text-muted-foreground')}>
            {item.component ? `${item.component.quantity.toLocaleString('en-US')} in stock` : 'New part'}
            {item.component?.on_order && `, ${item.component.on_order.quantity.toLocaleString('en-US')} already on order`}
          </p>
        </div>
        <Button
          variant="ghost"
          size="icon"
          className="-mt-1 lg:hidden"
          aria-label={`Remove ${item.part_number} from the refill list`}
          onClick={onRemove}
        >
          <XIcon />
        </Button>
      </div>
      <QuantityInput item={item} max={maxQuantity} onChange={onQuantity} />
      <div className="flex items-start gap-2">
        <div role={suppliers.length > 1 ? 'radiogroup' : undefined} aria-label={`Where to buy ${item.part_number}`} className="grid flex-1 grid-cols-[repeat(auto-fit,minmax(9rem,1fr))] gap-2 lg:flex">
          {suppliers.map(({ key, name }) => (
            <OfferBox
              key={key}
              name={name}
              part={item.part_number}
              offer={prices?.offers[key]}
              isLoading={isLoading && !prices}
              isStale={isLoading}
              isChosen={prices?.supplier === key}
              onChoose={suppliers.length > 1 ? () => onSupplier(key) : undefined}
            />
          ))}
        </div>
        <Button
          variant="ghost"
          size="icon"
          className="hidden lg:inline-flex"
          title="Remove"
          aria-label={`Remove ${item.part_number} from the list`}
          onClick={onRemove}
        >
          <XIcon />
        </Button>
      </div>
    </li>
  )
}

function QuantityInput({ item, max, onChange }: { item: RefillItem; max: number; onChange: (quantity: number) => void }) {
  const [text, setText] = useState(String(item.quantity))
  const id = useId()
  const sent = useRef(item.quantity)
  useEffect(() => {
    sent.current = item.quantity
    setText(String(item.quantity))
  }, [item.quantity])
  const number = Number(text)
  const isValid = Number.isInteger(number) && number >= 1 && number <= max
  const save = () => {
    if (!isValid) setText(String(sent.current))
    else if (number !== sent.current) {
      sent.current = number
      onChange(number)
    }
  }
  return (
    <div className="flex items-center gap-3 lg:block lg:space-y-1">
      <label htmlFor={id} className="text-xs text-muted-foreground lg:block">
        Quantity
      </label>
      <Input
        id={id}
        type="number"
        min={1}
        max={max}
        step={1}
        className="w-28"
        aria-label={`Quantity of ${item.part_number}`}
        aria-invalid={!isValid}
        value={text}
        onChange={(event) => setText(event.target.value)}
        onBlur={save}
        onKeyDown={(event) => event.key === 'Enter' && save()}
      />
    </div>
  )
}

function OfferBox({
  name,
  part,
  offer,
  isLoading,
  isStale,
  isChosen,
  onChoose,
}: {
  name: string
  part: string
  offer?: Offer
  isLoading: boolean
  isStale: boolean
  isChosen: boolean
  onChoose?: () => void
}) {
  return (
    <div
      className={cn(
        'min-w-0 space-y-1 rounded-lg border p-3 lg:w-48',
        onChoose && isChosen && 'border-primary ring-1 ring-primary',
        isStale && !isLoading && 'opacity-60',
      )}
    >
      <label className="flex items-center gap-2 text-xs text-muted-foreground">
        {onChoose && (
          <input
            type="radio"
            className="size-4 accent-primary"
            aria-label={`Buy ${part} at ${name}`}
            checked={isChosen}
            disabled={!offer?.total}
            onChange={onChoose}
          />
        )}
        {name}
      </label>
      {isLoading ? (
        <Spinner label={`Loading the price at ${name}`} />
      ) : (
        <>
          <p className="font-medium tabular-nums">{offer?.total || '—'}</p>
          {offer?.unit && (
            <p className="text-xs text-muted-foreground">
              {offer.unit} each{offer.packaging && `, ${offer.packaging}`}
            </p>
          )}
          {offer?.note && <p className="text-xs text-warning">{offer.note}</p>}
          {offer?.url && (
            <OutLink href={offer.url} className="text-xs">
              Open
            </OutLink>
          )}
        </>
      )}
    </div>
  )
}

function Totals({ prices, suppliers }: { prices: RefillPrices; suppliers: Supplier[] }) {
  const isCompared = suppliers.length > 1
  return (
    <div className={cn('grid gap-4', isCompared && 'sm:grid-cols-2')}>
      {suppliers.map(({ key, name }) => {
        const supplier = prices.suppliers[key]
        const missing = supplier ? prices.rows.length - supplier.priced : 0
        return (
          <dl key={key} className="space-y-2 rounded-lg border p-4 text-sm" aria-label={`Totals at ${name}`}>
            {isCompared && (
              <div className="flex justify-between gap-4">
                <dt>What you chose at {name}</dt>
                <dd className="font-medium tabular-nums">
                  {supplier?.chosen ? `${count(supplier.chosen, 'part')}, ${supplier.chosen_total}` : 'No parts'}
                </dd>
              </div>
            )}
            <div className={cn('flex justify-between gap-4', isCompared && 'text-muted-foreground')}>
              <dt>{isCompared ? `Everything at ${name}` : `Total at ${name}`}</dt>
              <dd className={cn('text-right tabular-nums', !isCompared && 'font-medium')}>
                {supplier?.priced ? supplier.total : '—'}
                {!!supplier?.priced && missing > 0 && (
                  <span className="block text-xs font-normal">without {count(missing, 'part')} it cannot supply</span>
                )}
              </dd>
            </div>
          </dl>
        )
      })}
    </div>
  )
}

/** Creates a DigiKey list or a Mouser cart. Neither orders anything. */
function Buy({
  supplier,
  listName,
  prices,
  isSettled,
  onCreated,
}: {
  supplier: Supplier
  listName: string
  prices?: RefillPrices
  isSettled: boolean
  onCreated: (reply: CreatedReply) => void
}) {
  const { can_manage } = useApp()
  const isList = supplier.key === 'digikey'
  const [name, setName] = useState(listName)
  const own = prices?.rows.filter((row) => row.supplier === supplier.key) ?? []
  const create = useChange(
    () =>
      request<CreatedReply>(isList ? 'refill/list' : 'refill/cart', {
        method: 'POST',
        // Exactly what is shown here is bought, whatever the prices do in the meantime.
        body: { items: own.map((row) => String(row.id)), ...(isList && { name }) },
      }),
    { quiet: true, onSuccess: onCreated },
  )
  const what = isList ? 'list' : 'cart'
  const link = create.error instanceof ApiError ? (create.error.details.link as CreatedReply['link'] | undefined) : undefined
  return (
    <Card>
      <CardHeader>
        <CardTitle>
          {isList ? 'DigiKey list' : 'Mouser cart'}
        </CardTitle>
        <CardDescription>
          {!supplier.can_create
            ? isList
              ? 'To create a list, sign in to your DigiKey account once.'
              : 'To create a cart, add the Mouser key for carts and orders.'
            : isList
              ? 'This saves a list under myLists in your DigiKey account, where you can change, order or delete it. It does not order anything. The parts are marked as on order here until you import the order.'
              : "This makes a new cart with your Mouser account's key. It does not order anything. The parts are marked as on order here until you import the order."}
        </CardDescription>
      </CardHeader>
      <CardContent className="mt-auto space-y-4">
        <Problem error={create.error}>{link && <OutLink href={link.url}>{link.label}</OutLink>}</Problem>
        {supplier.can_create ? (
          <form
            className="flex flex-wrap items-end gap-3"
            onSubmit={(event) => {
              event.preventDefault()
              create.mutate()
            }}
          >
            {isList && (
              <LabeledField label="List name" className="min-w-52 flex-1">
                {(id) => <Input id={id} required maxLength={40} value={name} onChange={(event) => setName(event.target.value)} />}
              </LabeledField>
            )}
            <BusyButton type="submit" busy={create.isPending} disabled={!isSettled || !own.length}>
              Create {what} with {count(own.length, 'part')}
            </BusyButton>
          </form>
        ) : !can_manage ? (
          <p className="text-sm text-muted-foreground">You can do that on the computer that runs the app.</p>
        ) : (
          <Button asChild variant="outline">
            <Link to={`/settings#${isList ? 'digikey-lists' : 'mouser'}`}>Set up {isList ? 'DigiKey lists' : 'Mouser carts'}</Link>
          </Button>
        )}
      </CardContent>
    </Card>
  )
}
