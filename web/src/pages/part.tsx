/** Everything about one part. The panel beside the list only has what is needed most. */
import { cn } from 'cn'
import { ArrowLeftIcon, PencilIcon } from 'lucide-react'
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router'

import { AddToProject } from '@/components/add-to-project'
import { LoadingRows, OutLink, Page, Problem } from '@/components/common'
import { PartDataSections, PartDataStart, useIsBare } from '@/components/part-data'
import { DatasheetButton, MoreActions, Section, StepButtons, Stock } from '@/components/part-details'
import { DatasheetSection, KicadSection, useFiles } from '@/components/part-files'
import { StatusBadge } from '@/components/project-marks'
import { StockHistory } from '@/components/stock-history'
import { Substitutes } from '@/components/substitutes'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { useTitle } from '@/lib/hooks'
import { useListedParts, useStepKeys } from '@/lib/listed-parts'
import { usePart } from '@/lib/queries'
import { detailsUrl, safeUrl } from '@/lib/text'
import type { Part, PartDetails, PartProject } from '@/lib/types'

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
  const hasData = part.component_type === 'LEDs' || part.component_type === 'Others'
  const isBare = useIsBare(part, hasData)
  // With little to say about its power, the middle has room for what is beside it otherwise.
  const isShort = !hasData || isBare === true
  const history = (
    <Section title="Stock history" className="order-last">
      <StockHistory id={part.id} changes={changes} />
    </Section>
  )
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
        <div className="flex flex-col gap-4 @3xl:grid @3xl:grid-cols-[21rem_minmax(0,1fr)] @3xl:items-start">
          <div className="contents @3xl:flex @3xl:flex-col @3xl:gap-4">
            <Stock part={part} last={changes[0]} />
            <Substitutes id={part.id} parts={substitutes} />
            <Section title="Projects" className="order-last">
              {projects.length > 0 ? <Projects projects={projects} /> : <p className="text-sm text-muted-foreground">No project uses it yet.</p>}
              <AddToProject withOffer parts={[{ component_id: part.id, quantity: 1 }]} />
            </Section>
            {!isShort && history}
          </div>
          <div className="contents @3xl:flex @3xl:min-w-0 @3xl:flex-col @3xl:gap-4">
            <Section title="Specifications">
              <Specifications part={part} />
            </Section>
            <div className="contents @3xl:flex @3xl:flex-col @3xl:gap-4 @6xl:grid @6xl:grid-cols-2 @6xl:items-start">
              <div className="contents @3xl:flex @3xl:min-w-0 @3xl:flex-col @3xl:gap-4">
                {hasData && (isBare ? <PartDataStart part={part} /> : <PartDataSections part={part} />)}
                {isShort && <DatasheetSection part={part} />}
                {isShort && history}
              </div>
              <div className="contents @3xl:flex @3xl:min-w-0 @3xl:flex-col @3xl:gap-4">
                {!isShort && <DatasheetSection part={part} />}
                <KicadSection part={part} files={files} />
              </div>
            </div>
          </div>
        </div>
      </div>
    </>
  )
}

/** Its specifications and custom fields, each with its name above it, so that they can be read at a glance. */
function Specifications({ part }: { part: Part }) {
  const rows: [string, string][] = [
    ...part.specs,
    ['Category', part.category_text || '—'],
    ...part.custom_fields.map(({ name, value }): [string, string] => [name, value]),
  ]
  return (
    <dl className="grid grid-cols-[repeat(auto-fill,minmax(9rem,1fr))] gap-x-6 gap-y-4">
      {rows.map(([label, value], index) => (
        <div key={index} className={cn('min-w-0', value.length > 60 ? 'col-span-full' : value.length > 24 && 'col-span-full @sm:col-span-2')}>
          <dt className="text-xs text-muted-foreground wrap-anywhere">{label}</dt>
          <dd className={cn('wrap-anywhere', index < part.specs.length ? 'text-lg font-semibold' : 'text-sm font-medium')}>
            {safeUrl(value) ? <OutLink href={value}>{value}</OutLink> : value}
          </dd>
        </div>
      ))}
    </dl>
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
