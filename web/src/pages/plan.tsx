/** Planning several projects at once: what they need together from the stock, what is missing and what it costs. */
import { useQuery } from '@tanstack/react-query'
import { ArrowLeftIcon, ShoppingCartIcon, TriangleAlertIcon } from 'lucide-react'
import { useRef, useState } from 'react'
import { Link } from 'react-router'
import { toast } from 'sonner'

import { BusyButton, LoadingRows, Page, PageHeader, Problem } from '@/components/common'
import { ProviderLogo } from '@/components/provider-logo'
import { QuantityInput } from '@/components/quantity-input'
import { Badge } from '@/components/ui/badge'
import { Checkbox } from '@/components/ui/checkbox'
import { request } from '@/lib/api'
import { MAX_UNITS } from '@/lib/projects'
import { useApp, useChange, useProjects } from '@/lib/queries'
import { count, partUrl } from '@/lib/text'
import type { RefillPrices, SupplierKey } from '@/lib/types'

interface PlannedPart {
  component_id: string | null
  part_number: string
  description: string
  location: string | null
  needed: number
  stock: number
  missing: number
  on_order: number
  is_shared: boolean
  projects: { id: number; name: string; needed: number }[]
}

interface Plan {
  projects: { id: number; name: string; units: number; buildable_alone: number | null }[]
  parts: PlannedPart[]
  missing: number
  shared: number
  can_build: boolean
}

type PlanPrices = RefillPrices & { items: { id: number; part_number: string; quantity: number }[] }

export function PlanPage() {
  const projects = useProjects()
  const { enabled } = useApp()
  const [units, setUnits] = useState<Record<number, number>>({})
  const chosen = Object.entries(units).map(([id, amount]) => ({ id: Number(id), units: amount }))
  const plan = useQuery({
    queryKey: ['plan', chosen],
    queryFn: ({ signal }) => request<Plan>('plan', { method: 'POST', body: { projects: chosen }, signal }),
    enabled: chosen.length > 0,
    placeholderData: (old) => old,
  })
  const refill = useChange(() => request<{ message: string }>('plan/refill', { method: 'POST', body: { projects: chosen } }), {
    onSuccess: ({ message }) => void toast.success(message),
  })
  const [prices, setPrices] = useState<{ everything: boolean; data: PlanPrices } | null>(null)
  // Prices that arrive after the projects changed are for another plan, and are left out.
  const planKey = JSON.stringify(chosen)
  const currentKey = useRef(planKey)
  currentKey.current = planKey
  const price = useChange(
    ({ everything }: { everything: boolean; key: string }) => request<PlanPrices>('plan/prices', { method: 'POST', body: { projects: chosen, everything } }),
    { onSuccess: (data, { everything, key }) => key === currentKey.current && setPrices({ everything, data }) },
  )
  const canPrice = enabled.some(({ key }) => key === 'digikey' || key === 'mouser')
  const toggle = (id: number, isOn: boolean) => {
    setPrices(null)
    setUnits((old) => {
      const next = { ...old }
      if (isOn) next[id] = old[id] ?? 1
      else delete next[id]
      return next
    })
  }
  return (
    <Page>
      <Link to="/projects" className="-mb-3 inline-flex w-fit items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
        <ArrowLeftIcon className="size-4" aria-hidden /> Projects
      </Link>
      <PageHeader
        title="Plan several projects"
        text="Choose the projects you want to build and how many of each. They share the stock here, as they would when you build all of them, so you see what is missing for all of them together."
      />
      <Problem error={projects.error} />
      {!projects.data && !projects.error && <LoadingRows rows={3} label="Loading the projects" />}
      <section aria-label="Projects to plan" className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
        {projects.data?.projects.map((project) => {
          const isOn = project.id in units
          return (
            <div key={project.id} className="flex items-center gap-3 rounded-xl border bg-card p-3 text-sm">
              <Checkbox aria-label={`Plan ${project.name}`} checked={isOn} onCheckedChange={(checked) => toggle(project.id, checked === true)} />
              <span className="min-w-0 flex-1">
                <span className="block font-medium wrap-anywhere">{project.name}</span>
                <span className="block text-xs text-muted-foreground">
                  {project.buildable === null ? 'No parts yet' : `Enough for ${project.buildable} alone`}
                </span>
              </span>
              {isOn && (
                <QuantityInput
                  aria-label={`Units of ${project.name}`}
                  className="w-20"
                  value={units[project.id]}
                  max={MAX_UNITS}
                  onSave={(value) => {
                    setPrices(null)
                    setUnits((old) => ({ ...old, [project.id]: value }))
                  }}
                />
              )}
            </div>
          )
        })}
      </section>
      <Problem error={plan.error} />
      {chosen.length > 0 && plan.data && (
        <section aria-label="What the plan needs" className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-sm" role="status">
              {plan.data.can_build ? (
                <span className="text-success">The stock is enough for all of them.</span>
              ) : (
                <>
                  {count(plan.data.missing, 'part')} short for all of them together
                  {plan.data.shared > 0 && <>, {plan.data.shared} of them only because the projects share it</>}.
                </>
              )}
            </p>
            <div className="flex flex-wrap gap-2">
              {!plan.data.can_build && (
                <BusyButton variant="outline" busy={refill.isPending} onClick={() => refill.mutate()}>
                  <ShoppingCartIcon /> Add what is missing to the refill list
                </BusyButton>
              )}
              {canPrice && !plan.data.can_build && (
                <BusyButton variant="outline" busy={price.isPending && !price.variables?.everything} onClick={() => price.mutate({ everything: false, key: planKey })}>
                  Price what is missing
                </BusyButton>
              )}
              {canPrice && (
                <BusyButton variant="outline" busy={price.isPending && !!price.variables?.everything} onClick={() => price.mutate({ everything: true, key: planKey })}>
                  Price everything
                </BusyButton>
              )}
            </div>
          </div>
          <Problem error={price.error} />
          {prices && <Prices prices={prices.data} everything={prices.everything} />}
          <div className="overflow-x-auto rounded-xl border">
            <table className="w-full text-sm">
              <thead className="bg-muted/40 text-left text-muted-foreground">
                <tr>
                  <th className="px-3 py-2 font-medium">Part</th>
                  <th className="px-3 py-2 font-medium">For</th>
                  <th className="px-3 py-2 text-right font-medium">Needed</th>
                  <th className="px-3 py-2 text-right font-medium">In stock</th>
                  <th className="px-3 py-2 text-right font-medium">Missing</th>
                </tr>
              </thead>
              <tbody>
                {plan.data.parts.map((part) => (
                  <tr key={part.component_id ?? `#${part.part_number}`} className="border-t align-top">
                    <td className="max-w-72 px-3 py-2">
                      {part.component_id ? (
                        <Link to={partUrl(part.component_id)} className="font-medium wrap-anywhere hover:underline">
                          {part.part_number}
                        </Link>
                      ) : (
                        <span className="font-medium wrap-anywhere">{part.part_number}</span>
                      )}
                      {part.is_shared && (
                        <Badge variant="outline" className="ml-2 border-warning/50 text-warning" title="Each project alone has enough, but not all of them together">
                          <TriangleAlertIcon aria-hidden /> Shared
                        </Badge>
                      )}
                      <span className="block truncate text-xs text-muted-foreground">
                        {[part.description, part.location].filter(Boolean).join(' · ') || (part.component_id ? '' : 'Not in the inventory')}
                      </span>
                    </td>
                    <td className="px-3 py-2 text-xs text-muted-foreground">
                      {part.projects.map(({ id, name, needed }) => (
                        <span key={id} className="block">
                          {name}: {needed}
                        </span>
                      ))}
                    </td>
                    <td className="px-3 py-2 text-right tabular-nums">{part.needed.toLocaleString('en-US')}</td>
                    <td className="px-3 py-2 text-right tabular-nums">{part.stock.toLocaleString('en-US')}</td>
                    <td className={`px-3 py-2 text-right tabular-nums ${part.missing ? 'font-semibold text-destructive' : 'text-muted-foreground'}`}>
                      {part.missing ? part.missing.toLocaleString('en-US') : '–'}
                      {part.on_order > 0 && <span className="block text-xs font-normal text-muted-foreground">{part.on_order} on order</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </Page>
  )
}

function Prices({ prices, everything }: { prices: PlanPrices; everything: boolean }) {
  const suppliers = Object.entries(prices.suppliers) as [SupplierKey, NonNullable<PlanPrices['suppliers'][SupplierKey]>][]
  if (!prices.items.length) return <p className="text-sm text-muted-foreground">Nothing to buy.</p>
  return (
    <section aria-label="What it costs" className="space-y-2 rounded-xl border bg-card p-4 text-sm">
      <h2 className="font-semibold">{everything ? 'What all parts cost, as if none were in stock' : 'What the missing parts cost'}</h2>
      <Problem error={prices.problem || null} />
      <ul className="flex flex-wrap gap-3">
        {suppliers.map(([key, supplier]) => (
          <li key={key} className="flex items-center gap-2 rounded-lg border px-3 py-2">
            <ProviderLogo provider={key} />
            <span>
              <b className="font-semibold tabular-nums">{supplier.total}</b>
              <span className="block text-xs text-muted-foreground">
                {supplier.priced} of {count(prices.items.length, 'part')} priced
              </span>
            </span>
          </li>
        ))}
        {prices.can_compare && suppliers.length > 1 && (
          <li className="flex items-center rounded-lg border border-success/40 px-3 py-2">
            <span>
              Cheapest mix:{' '}
              {suppliers
                .filter(([, supplier]) => supplier.chosen)
                .map(([key, supplier]) => `${supplier.chosen_total} at ${key === 'digikey' ? 'DigiKey' : key === 'mouser' ? 'Mouser' : key}`)
                .join(' and ')}
            </span>
          </li>
        )}
      </ul>
      <p className="text-xs text-muted-foreground">
        Prices for the quantities needed, with the smallest packaging the suppliers sell. Shipping and taxes are not included.
      </p>
    </section>
  )
}
