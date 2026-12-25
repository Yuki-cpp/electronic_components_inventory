import { useState, type FormEvent } from 'react'

import { Combobox } from '@/components/combobox'
import { CategoryInput, LabeledField, SpecFields, TypeSelect } from '@/components/part-fields'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { SPEC_FIELDS } from '@/lib/part-form'
import { useApp } from '@/lib/queries'

// These are chosen elsewhere on the page and stay when the form is used.
const KEPT = ['q', 'group', 'stock', 'kicad']
const COMMON = ['component_type', 'description', 'id', 'category', 'location']

export function SpecFilters({ query, onApply }: { query: Record<string, string>; onApply: (query: Record<string, string>) => void }) {
  const { suggestions } = useApp()
  const [values, setValues] = useState<Record<string, string>>({ component_type: '', ...query })
  const change = (changes: Record<string, string>) => setValues({ ...values, ...changes })

  const submit = (event: FormEvent) => {
    event.preventDefault()
    const next: Record<string, string> = {}
    for (const name of KEPT) if (query[name]) next[name] = query[name]
    for (const name of COMMON) if (values[name]?.trim()) next[name] = values[name].trim()
    for (const field of SPEC_FIELDS[values.component_type] ?? []) {
      const value = values[field.name]?.trim()
      if (!value) continue
      next[field.name] = value
      if (field.units) next[`${field.name}_unit`] = values[`${field.name}_unit`] || field.defaultUnit!
    }
    onApply(next)
  }

  return (
    <Card className="py-4">
      <CardContent className="px-4">
        <form onSubmit={submit} className="space-y-4" aria-label="Filter by specs">
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-5">
            <LabeledField label="Component type">
              {(id) => (
                <TypeSelect id={id} any value={values.component_type} onChange={(component_type) => change({ component_type })} />
              )}
            </LabeledField>
            <LabeledField label="Description">
              {(id) => (
                <Input
                  id={id}
                  placeholder="e.g. voltage regulator"
                  value={values.description ?? ''}
                  onChange={(event) => change({ description: event.target.value })}
                />
              )}
            </LabeledField>
            <LabeledField label="Part ID / MPN">
              {(id) => (
                <Input
                  id={id}
                  placeholder="e.g. CRCW0603…"
                  value={values.id ?? ''}
                  onChange={(event) => change({ id: event.target.value })}
                />
              )}
            </LabeledField>
            <LabeledField label="Category">
              {(id) => <CategoryInput id={id} value={values.category ?? ''} onChange={(category) => change({ category })} />}
            </LabeledField>
            <LabeledField label="Storage location">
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
            <SpecFields searching values={values} onChange={change} />
          </div>
          <div className="flex gap-2">
            <Button type="submit">Apply filters</Button>
            <Button
              type="button"
              variant="ghost"
              onClick={() => {
                setValues({ component_type: '' })
                onApply({})
              }}
            >
              Clear filters
            </Button>
          </div>
        </form>
      </CardContent>
    </Card>
  )
}
