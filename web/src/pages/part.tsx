/** Everything about one part. The panel beside the list only has what is needed most. */
import { ArrowLeftIcon, PencilIcon } from 'lucide-react'
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router'

import { LoadingRows, Page, Problem } from '@/components/common'
import { PartDataSections } from '@/components/part-data'
import { DatasheetButton, Definitions, MoreActions, Section, StepButtons, Stock } from '@/components/part-details'
import { DatasheetSection, KicadSection, useFiles } from '@/components/part-files'
import { StatusBadge } from '@/components/project-marks'
import { StockHistory } from '@/components/stock-history'
import { Substitutes } from '@/components/substitutes'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { useTitle } from '@/lib/hooks'
import { useListedParts, useStepKeys } from '@/lib/listed-parts'
import { usePart } from '@/lib/queries'
import { detailsUrl } from '@/lib/text'
import type { PartDetails, PartProject } from '@/lib/types'

export function PartPage() {
  const navigate = useNavigate()
  const [parameters] = useSearchParams()
  const { selected: id, previous, next } = useListedParts(parameters)
  const { data, error } = usePart(id)
  useTitle(id || 'Part')
  const list = (isOpen: boolean) => {
    const filters = new URLSearchParams(parameters)
    if (!isOpen) filters.delete('selected')
    return `/parts?${filters}`
  }
  // Replaces the address, so that Back leaves the page instead of going through every part.
  const step = (to: string) => void navigate(detailsUrl(to, parameters.toString()), { replace: true })
  useStepKeys({ isOn: !!id, previous, next, onStep: step, onEscape: () => void navigate(list(true)) })
  return (
    <Page wide className="max-w-[120rem] gap-4">
      <div className="flex items-center justify-between gap-2">
        <Button asChild variant="ghost" size="sm" className="-ml-2 pointer-coarse:h-10">
          <Link to={list(true)}>
            <ArrowLeftIcon /> Back to the list
          </Link>
        </Button>
        <div className="flex">
          <StepButtons previous={previous} next={next} onStep={step} />
        </div>
      </div>
      {data ? (
        <Everything key={id} {...data} onDeleted={() => void navigate(list(false), { replace: true })} />
      ) : error || !id ? (
        <Problem error={error ?? ['No part was chosen.']} />
      ) : (
        <LoadingRows label="Loading the part" />
      )}
    </Page>
  )
}

function Everything({ part, changes, substitutes, projects, onDeleted }: PartDetails & { onDeleted: () => void }) {
  const { pathname, search } = useLocation()
  const files = useFiles(part)
  return (
    <>
      <header className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
        <div className="min-w-0 flex-1 basis-72 space-y-1">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <h1 className="text-2xl font-semibold tracking-tight wrap-anywhere">{part.id}</h1>
            <Badge variant="secondary">{part.component_type}</Badge>
          </div>
          <p className="text-sm text-muted-foreground wrap-anywhere">{part.description}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button asChild variant="outline" size="sm" className="pointer-coarse:h-10">
            <Link to={`/parts/edit?${new URLSearchParams({ id: part.id })}`} state={{ back: pathname + search }}>
              <PencilIcon /> Edit part
            </Link>
          </Button>
          {(part.has_datasheet || part.datasheet_url) && <DatasheetButton part={part} />}
          <MoreActions part={part} onDeleted={onDeleted} />
        </div>
      </header>
      {/* One column on a phone, where what the part is comes before its history, then two, and three on a large screen. */}
      <div className="@container">
        <div className="flex flex-col gap-4 @3xl:grid @3xl:grid-cols-[22rem_minmax(0,1fr)] @3xl:items-start">
          <div className="contents @3xl:flex @3xl:flex-col @3xl:gap-4">
            <Stock part={part} last={changes[0]} />
            <Substitutes id={part.id} parts={substitutes} />
            <Section title="Custom fields" className="order-last">
              {part.custom_fields.length ? (
                <Definitions rows={part.custom_fields.map((field) => [field.name, field.value])} />
              ) : (
                <p className="text-sm text-muted-foreground">None.</p>
              )}
            </Section>
            {projects.length > 0 && (
              <Section title="Projects" className="order-last">
                <Projects projects={projects} />
              </Section>
            )}
            <Section title="Stock history" className="order-last">
              <StockHistory id={part.id} changes={changes} />
            </Section>
          </div>
          <div className="contents @3xl:flex @3xl:flex-col @3xl:gap-4 @7xl:grid @7xl:grid-cols-2 @7xl:items-start">
            <div className="flex min-w-0 flex-col gap-4">
              <Section title="Specifications">
                <Definitions rows={[['Category', part.category_text || '—'], ...part.specs]} />
              </Section>
              {(part.component_type === 'LEDs' || part.component_type === 'Others') && <PartDataSections part={part} />}
            </div>
            <div className="flex min-w-0 flex-col gap-4">
              <DatasheetSection part={part} />
              <KicadSection part={part} files={files} />
            </div>
          </div>
        </div>
      </div>
    </>
  )
}

function Projects({ projects }: { projects: PartProject[] }) {
  return (
    <ul className="space-y-2 text-sm">
      {projects.map(({ id, name, status, quantity }) => (
        <li key={id} className="flex items-center justify-between gap-3">
          <Link to={`/projects/${id}`} className="min-w-0 font-medium underline-offset-4 wrap-anywhere hover:underline">
            {name}
          </Link>
          <span className="flex shrink-0 items-center gap-2 text-muted-foreground">
            {quantity.toLocaleString('en-US')} per unit <StatusBadge status={status} />
          </span>
        </li>
      ))}
    </ul>
  )
}
