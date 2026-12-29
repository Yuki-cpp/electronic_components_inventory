import { useQuery } from '@tanstack/react-query'
import { ArrowLeftIcon, CheckIcon, PackageSearchIcon } from 'lucide-react'
import { useState } from 'react'
import { Link, useLocation, useSearchParams } from 'react-router'

import { BusyButton, Empty, Loading, LoadingRows, OutLink, Page, PageHeader, Problem, Segmented } from '@/components/common'
import { Button } from '@/components/ui/button'
import { request } from '@/lib/api'
import { useApp, useChange } from '@/lib/queries'
import { joinNames, partUrl } from '@/lib/text'
import type { Catalog, CatalogResult, Supplier } from '@/lib/types'

export function CatalogPage() {
  const { suppliers, ready, can_manage } = useApp()
  const [parameters, setParameters] = useSearchParams()
  const { state } = useLocation()
  const query = Object.fromEntries(parameters)
  const { supplier: key = 'digikey', category = '', sort = '', ...part } = query
  const supplier = suppliers.find((one) => one.key === key) ?? suppliers[0]
  const back = typeof state?.back === 'string' && /^\/(matrix|calculators)\b/.test(state.back) ? state.back : '/matrix'
  const { data, error, isFetching } = useQuery({
    queryKey: ['catalog', query],
    queryFn: ({ signal }) => request<Catalog>('catalog', { query: { ...part, supplier: supplier.key, category, sort }, signal }),
    staleTime: 60_000,
    retry: false,
  })
  const go = (changes: Record<string, string>) => setParameters({ ...query, ...changes }, { state })
  const found = data && data.count > 0 && (
    <>
      {data.count.toLocaleString('en-US')}{' '}
      {supplier.can_sort ? `in stock at ${supplier.name}` : `in stock found at ${supplier.name}`}
      {data.count > data.results.length && `, showing the first ${data.results.length}`}.
    </>
  )
  return (
    <Page>
      <Link to={back} className="-mb-3 inline-flex w-fit items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground">
        <ArrowLeftIcon className="size-4" /> Back to the {back.startsWith('/matrix') ? 'stock matrix' : 'calculators'}
      </Link>
      <PageHeader title={data ? `${data.kind}${data.title && `: ${data.title}`}` : `Search ${supplier.name}`} text={found}>
        <Button asChild variant="outline">
          <Link to={`/parts/new?${new URLSearchParams(part)}`} state={{ back }}>
            Add by hand
          </Link>
        </Button>
      </PageHeader>
      <div className="flex flex-wrap gap-3">
        {ready.length > 1 && (
          <Segmented
            label="Supplier"
            value={supplier.key}
            options={ready.map((one) => ({ value: one.key, label: one.name }))}
            onChange={(value) => go({ supplier: value, category: '' })}
          />
        )}
        {data && data.categories.length > 1 && (
          <Segmented
            label="Kind"
            value={data.category}
            options={data.categories.map((one) => ({ value: one.key, label: one.label }))}
            onChange={(value) => go({ category: value })}
          />
        )}
        {data && data.sorts.length > 1 && (
          <Segmented
            label="Order"
            value={data.sort}
            options={data.sorts.map((one) => ({ value: one.key, label: one.label }))}
            onChange={(value) => go({ sort: value })}
          />
        )}
      </div>
      {isFetching ? (
        <>
          <Loading>Searching {supplier.name}…</Loading>
          <LoadingRows label="Loading results" />
        </>
      ) : error ? (
        <Problem error={error}>
          {!supplier.is_ready && can_manage && <Link to={`/settings#${supplier.key}`}>Open Settings</Link>}
        </Problem>
      ) : data?.results.length ? (
        <ul className="divide-y rounded-lg border">
          {data.results.map((result) => (
            <Result key={result.supplier_number || result.part_number} result={result} supplier={supplier} back={back} />
          ))}
        </ul>
      ) : (
        <Empty icon={PackageSearchIcon} title="No matching parts in stock">
          {data?.missing.length
            ? `${supplier.name} has none in stock with this ${joinNames(data.missing, 'or')}.`
            : supplier.can_sort
              ? `${supplier.name} has none in stock with this combination.`
              : `${supplier.name} found none for these words. It can only search by words, so it may still have some.`}
          {data && data.categories.length > 1 && ' Try another kind above.'}
        </Empty>
      )}
    </Page>
  )
}

function Result({ result, supplier, back }: { result: CatalogResult; supplier: Supplier; back: string }) {
  const [isAdded, setIsAdded] = useState(result.on_list)
  const add = useChange(
    () =>
      request('refill/items', {
        method: 'POST',
        body: {
          part_number: result.part_number,
          [`${supplier.key}_number`]: result.supplier_number,
          description: result.description,
          component_type: result.component_type,
        },
      }),
    { onSuccess: () => setIsAdded(true) },
  )
  return (
    <li className="grid gap-x-6 gap-y-3 p-4 text-sm md:grid-cols-[1fr_auto_auto] md:items-center">
      <div className="min-w-0 space-y-1">
        <OutLink href={result.url} className="font-medium wrap-anywhere">
          {result.description || result.part_number}
        </OutLink>
        <p className="text-muted-foreground wrap-anywhere">
          {result.part_number} · {result.manufacturer}
          {result.datasheet_url && (
            <>
              {' · '}
              <OutLink href={result.datasheet_url}>Datasheet</OutLink>
            </>
          )}
        </p>
        {result.unconfirmed.length > 0 && (
          <p className="text-warning">
            {supplier.name}'s description does not tell the {joinNames(result.unconfirmed, 'or')}.
          </p>
        )}
      </div>
      <dl className="flex gap-6 md:text-right">
        <div>
          <dt className="text-xs text-muted-foreground">In stock</dt>
          <dd className="tabular-nums">{result.available.toLocaleString('en-US')}</dd>
        </div>
        <div>
          <dt className="text-xs text-muted-foreground">Price for one</dt>
          <dd className="tabular-nums">
            {result.price || '—'}
            {result.minimum > 1 && (
              <span className="block text-xs text-muted-foreground">from {result.minimum.toLocaleString('en-US')}</span>
            )}
          </dd>
        </div>
      </dl>
      <div className="flex flex-wrap gap-2 md:w-44 md:flex-col">
        <BusyButton size="sm" className="pointer-coarse:h-10" busy={add.isPending} disabled={isAdded} onClick={() => add.mutate()}>
          {isAdded ? (
            <>
              <CheckIcon /> On refill list
            </>
          ) : (
            'Add to refill list'
          )}
        </BusyButton>
        <Button asChild size="sm" variant="outline" className="pointer-coarse:h-10">
          {result.known ? (
            <Link to={partUrl(result.known)}>In inventory</Link>
          ) : (
            <Link
              to={`/parts/new?${new URLSearchParams({
                part_number: result.supplier_number || result.part_number,
                supplier: supplier.key,
              })}`}
              state={{ back }}
            >
              Add to inventory
            </Link>
          )}
        </Button>
      </div>
    </li>
  )
}
