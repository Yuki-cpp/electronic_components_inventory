/** The calculator that lists what a part needs around it, and chooses it from the stock. */
import { CpuIcon } from 'lucide-react'
import { useState } from 'react'
import { Link, useLocation } from 'react-router'

import { AddToProject } from '@/components/add-to-project'
import { Empty, LoadingRows, Problem, StockNumber } from '@/components/common'
import { FindButton } from '@/components/find-button'
import { OriginNote } from '@/components/origin'
import { LabeledField } from '@/components/part-fields'
import { ValueAndSpecs } from '@/components/part-marks'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select'
import { UsablePartPicker } from '@/components/usable-parts'
import { useApp, usePartData } from '@/lib/queries'
import { detailsUrl, partUrl } from '@/lib/text'
import type { Companion, Part, UsablePart } from '@/lib/types'

const NOUNS: Record<string, string> = { Capacitors: 'Capacitor', Resistors: 'Resistor', Inductors: 'Inductor' }

export function CompanionFinder({ parts, id, onChoose }: { parts: UsablePart[]; id: string; onChoose: (id: string) => void }) {
  const { suggestions } = useApp()
  const [units, setUnits] = useState('1')
  const [size, setSize] = useState('')
  const [picked, setPicked] = useState<Record<number, string>>({})
  const count = Math.min(Math.max(Math.trunc(Number(units)) || 1, 1), 1000)
  const { data, error } = usePartData(id, count, size)
  const chosen = parts.find(({ part }) => part.id === id)
  const usable = parts.filter(({ calculator, companions }) => companions || !['led', 'crystal'].includes(calculator))
  const choiceOf = (companion: Companion) =>
    companion.choices.find((choice) => choice.id === picked[companion.id]) ?? companion.choices[0]
  const companions = data?.companions ?? []
  const missing = companions.filter((companion) => shortOf(companion, choiceOf(companion)) > 0).length
  return (
    <div className="grid items-start gap-6 lg:grid-cols-[20rem_minmax(0,1fr)]">
      <section aria-label="What you need" className="space-y-5 rounded-xl border p-5">
        <p className="text-sm text-muted-foreground">
          What the datasheet of a part asks for around it, such as the capacitors of a regulator, chosen from your stock.
        </p>
        <UsablePartPicker
          label="Your part"
          parts={usable}
          chosen={chosen}
          isReady={({ companions: listed }) => listed > 0}
          onChoose={(part) => onChoose(part?.part.id ?? '')}
        />
        <LabeledField label="How many of it">
          {(field) => (
            <Input id={field} type="number" min={1} max={1000} className="pointer-coarse:h-11" value={units} onChange={(event) => setUnits(event.target.value)} />
          )}
        </LabeledField>
        <LabeledField label="Preferred size">
          {(field) => (
            <NativeSelect id={field} className="pointer-coarse:h-11" value={size} onChange={(event) => setSize(event.target.value)}>
              <NativeSelectOption value="">Any</NativeSelectOption>
              {suggestions.sizes.map((one) => (
                <NativeSelectOption key={one}>{one}</NativeSelectOption>
              ))}
            </NativeSelect>
          )}
        </LabeledField>
      </section>
      <div className="min-w-0 space-y-6">
        <Problem error={error} />
        {!id ? (
          <Empty icon={CpuIcon} title="Choose a part">
            Start from a regulator, a microcontroller or another part that needs others around it.
          </Empty>
        ) : !data ? (
          !error && <LoadingRows rows={4} label="Loading the companion parts" />
        ) : !chosen || !companions.length ? (
          <Empty icon={CpuIcon} title="No companion parts yet">
            <p>Add them in the details of {id}, or ask an AI agent to read its datasheet.</p>
            <Button asChild variant="outline" size="sm" className="mt-4 pointer-coarse:h-10">
              <Link to={detailsUrl(id, 'tab=projects')}>Open {id}</Link>
            </Button>
          </Empty>
        ) : (
          <section aria-label="Companion parts" className="rounded-xl border bg-card">
            <div className="flex flex-wrap items-center gap-3 border-b px-5 py-4">
              <div className="min-w-40 flex-1">
                <h2 className="font-semibold wrap-anywhere">
                  <Link to={partUrl(id)} className="hover:underline">
                    {id}
                  </Link>
                </h2>
                <p className={missing ? 'text-sm text-warning' : 'text-sm text-success'} role="status">
                  {missing ? `${companions.length - missing} of ${companions.length} are in stock` : 'Everything is in stock'}
                </p>
              </div>
              <AddToProject
                main={{ component_id: id, quantity: count }}
                parts={companions.map((companion) => {
                  const choice = choiceOf(companion)
                  const own = choice
                    ? { component_id: choice.id }
                    : { part_number: [NOUNS[companion.type], companion.text].filter(Boolean).join(' '), description: companion.purpose }
                  return { ...own, quantity: companion.needed, note: companion.purpose }
                })}
              />
            </div>
            <ul className="divide-y">
              {companions.map((companion) => (
                <Row
                  key={companion.id}
                  main={chosen.part}
                  companion={companion}
                  choice={choiceOf(companion)}
                  onPick={(choice) => setPicked({ ...picked, [companion.id]: choice })}
                />
              ))}
            </ul>
          </section>
        )}
      </div>
    </div>
  )
}

/** The app counts what other companions take away, but only for its own first choice. */
function shortOf(companion: Companion, choice?: Part) {
  if (!choice) return companion.needed
  return choice.id === companion.choices[0].id ? companion.missing : Math.max(0, companion.needed - choice.quantity)
}

function Row({ main, companion, choice, onPick }: {
  main: Part
  companion: Companion
  choice?: Companion['choices'][number]
  onPick: (id: string) => void
}) {
  const { ready, enabled } = useApp()
  const { pathname, search } = useLocation()
  const supplier = (ready.length ? ready : enabled).find(({ is_shop }) => is_shop)
  const short = shortOf(companion, choice)
  return (
    <li className="grid gap-x-6 gap-y-2 px-5 py-4 text-sm md:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
      <div className="min-w-0 wrap-anywhere">
        <p>
          <span className="text-muted-foreground tabular-nums">{companion.needed} ×</span> <b className="font-semibold">{companion.text}</b>
        </p>
        <p className="text-xs text-muted-foreground">{companion.purpose}</p>
        <OriginNote part={main} origin={companion} />
      </div>
      <div className="min-w-0 space-y-1">
        {choice && (
          <div className="flex items-center gap-3">
            <span className="min-w-0 flex-1">
              <Link to={partUrl(choice.id)} className="block wrap-anywhere hover:underline">
                <ValueAndSpecs part={choice} />
              </Link>
              <span className="block text-xs wrap-anywhere text-muted-foreground">
                {choice.id}
                {choice.location && ` · ${choice.location}`}
              </span>
            </span>
            <StockNumber quantity={choice.quantity} isLow={choice.is_low} minimum={choice.minimum_quantity} />
            {choice.location && <FindButton id={choice.id} location={choice.location} />}
          </div>
        )}
        {choice && choice.unchecked.length > 0 && (
          <p className="text-xs text-warning">Not filled in, so check: {choice.unchecked.join(', ')}</p>
        )}
        {short > 0 && (
          <p className="text-warning">
            {choice ? `${short} too few.` : 'Not in your stock.'}{' '}
            {companion.search && supplier && (
              <Link
                to={`/supplier-search?${new URLSearchParams({ ...companion.search, supplier: supplier.key })}`}
                state={{ back: pathname + search }}
                className="font-medium text-foreground underline underline-offset-4"
              >
                Find it on {supplier.name}
              </Link>
            )}
          </p>
        )}
        {companion.choices.length > 1 && (
          <NativeSelect size="sm" aria-label={`Part for ${companion.text}`} value={choice?.id} onChange={(event) => onPick(event.target.value)}>
            {companion.choices.map((one) => (
              <NativeSelectOption key={one.id} value={one.id}>
                {one.id} ({one.quantity.toLocaleString('en-US')} in stock)
              </NativeSelectOption>
            ))}
          </NativeSelect>
        )}
      </div>
    </li>
  )
}
