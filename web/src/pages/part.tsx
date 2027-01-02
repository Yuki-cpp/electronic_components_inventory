/** Everything about one part. The panel beside the list only has what is needed most. */
import { cn } from 'cn'
import { ArrowLeftIcon, BoxIcon, EyeIcon, FolderDownIcon, FolderKanbanIcon, ListIcon, PencilIcon } from 'lucide-react'
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router'

import { AddToProject } from '@/components/add-to-project'
import { LoadingRows, OutLink, Page, Problem } from '@/components/common'
import { DatasheetValues, PinTableSection, ProjectSections } from '@/components/part-data'
import { DatasheetButton, GetFootprint, MainValues, MoreActions, Section, StepButtons, Stock } from '@/components/part-details'
import { DatasheetDrop, DatasheetSection, KicadSection, PreviewsWhenSeen, UploadDatasheet, useFiles } from '@/components/part-files'
import { FilesSection } from '@/components/project-files'
import { StatusBadge } from '@/components/project-marks'
import { StockHistory } from '@/components/stock-history'
import { Substitutes } from '@/components/substitutes'
import { TabNav } from '@/components/tab-nav'
import { FavoriteButton, MarksEditor } from '@/components/part-tags'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { apiUrl } from '@/lib/api'
import { useTitle } from '@/lib/hooks'
import { useListedParts, useStepKeys } from '@/lib/listed-parts'
import { useApp, usePart } from '@/lib/queries'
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
    filters.delete('tab')
    if (!isOpen) filters.delete('selected')
    return `/parts?${filters}`
  }
  // Replaces the address, so that Back leaves the page instead of going through every part.
  const step = (to: string) => void navigate(detailsUrl(to, parameters.toString()), { replace: true })
  useStepKeys({ isOn: !!id, previous, next, onStep: step, onEscape: () => void navigate(list(true)) })
  return (
    <Page wide className="max-w-6xl gap-4">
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

const TABS = [
  { key: '', label: 'Overview', icon: EyeIcon },
  { key: 'specs', label: 'Specifications', icon: ListIcon },
  { key: 'projects', label: 'Projects', icon: FolderKanbanIcon },
  { key: 'files', label: 'Files and history', icon: FolderDownIcon },
]

function Everything({ part, changes, substitutes, projects, files: attachments, onDeleted }: PartDetails & { onDeleted: () => void }) {
  const { pathname, search } = useLocation()
  // Here, so that a question about a file stays while another tab is open.
  const files = useFiles(part)
  const asked = new URLSearchParams(search).get('tab') ?? ''
  const tab = TABS.some(({ key }) => key === asked) ? asked : ''
  const tabUrl = (key: string) => {
    const parameters = new URLSearchParams(search)
    if (key) parameters.set('tab', key)
    else parameters.delete('tab')
    return `${pathname}?${parameters}`
  }
  // Only these have datasheet values, and all but LEDs a power profile and companions.
  const hasData = part.component_type === 'LEDs' || part.component_type === 'Others'
  return (
    <DatasheetDrop part={part} className="flex flex-col gap-4">
      <header className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
        <div className="min-w-0 flex-1 basis-72 space-y-1">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <h1 className="text-2xl font-semibold tracking-tight wrap-anywhere">{part.id}</h1>
            <Badge variant="secondary">{part.component_type}</Badge>
            <FavoriteButton part={part} />
          </div>
          <p className="text-sm text-muted-foreground wrap-anywhere">{part.description}</p>
          <MarksEditor part={part} />
        </div>
        <div className="flex flex-wrap gap-2">
          <Button asChild variant="outline" size="sm" className="pointer-coarse:h-10">
            <Link to={`/parts/edit?${new URLSearchParams({ id: part.id })}`} state={{ back: pathname + search }}>
              <PencilIcon /> Edit part
            </Link>
          </Button>
          <DatasheetButton part={part} />
          {!part.has_datasheet && <UploadDatasheet part={part} label="Upload datasheet" />}
          <MoreActions part={part} onDeleted={onDeleted} />
        </div>
      </header>
      <TabNav
        label="About this part"
        replace
        tabs={TABS.map(({ key, label, icon }) => ({
          to: tabUrl(key),
          label,
          icon,
          isActive: key === tab,
          count: key === 'projects' ? projects.length : undefined,
        }))}
      />
      {tab === '' && (
        <div className="space-y-4">
          {part.specs.length > 0 && (
            <div className="rounded-xl border bg-card p-5">
              <MainValues specs={part.specs} />
            </div>
          )}
          <div className="grid items-start gap-4 lg:grid-cols-[22rem_minmax(0,1fr)]">
            <div className="min-w-0 space-y-4">
              <Stock part={part} last={changes[0]} />
              <Substitutes id={part.id} parts={substitutes} />
            </div>
            <Pictures part={part} filesUrl={tabUrl('files')} />
          </div>
        </div>
      )}
      {tab === 'specs' && (
        <div className="space-y-4">
          <Section title="Specifications">
            <Specifications part={part} />
          </Section>
          {hasData && <DatasheetValues part={part} />}
          {part.component_type === 'Others' && <PinTableSection part={part} />}
        </div>
      )}
      {tab === 'projects' && (
        <div className={cn('grid items-start gap-4', hasData && 'lg:grid-cols-2')}>
          <Section title="Used in">
            {projects.length > 0 ? <Projects projects={projects} /> : <p className="text-sm text-muted-foreground">No project uses it yet.</p>}
            <AddToProject withOffer parts={[{ component_id: part.id, quantity: 1 }]} />
          </Section>
          {hasData && <ProjectSections part={part} />}
        </div>
      )}
      {tab === 'files' && (
        <div className="grid items-start gap-4 lg:grid-cols-2">
          <KicadSection part={part} files={files} />
          <div className="min-w-0 space-y-4">
            <DatasheetSection part={part} />
            <div className="rounded-xl border bg-card p-4">
              <FilesSection
                files={attachments}
                upload={`part/attachments?${new URLSearchParams({ id: part.id })}`}
                url={(id) => apiUrl(`part/attachments/${id}`, { id: part.id })}
                empty="None yet. Add a photo of the part or its bag, an application note or anything else that belongs to it."
              />
            </div>
            <Section title="Stock history">
              <StockHistory id={part.id} changes={changes} />
            </Section>
          </div>
        </div>
      )}
    </DatasheetDrop>
  )
}

/** The symbol, footprint and 3D model of the source in use, or how to get them. */
function Pictures({ part, filesUrl }: { part: Part; filesUrl: string }) {
  const { file_kinds } = useApp()
  const used = part.cad_sources.find((source) => source.is_used)
  if (used && file_kinds.some(({ key }) => part.cad[key])) {
    return (
      <section aria-label="Symbol, footprint and 3D model" data-slot="section" className="min-w-0 rounded-xl border bg-card p-4">
        {/* Starts over with another source, so that its first picture shows. */}
        <PreviewsWhenSeen key={used.name} part={part} />
      </section>
    )
  }
  return (
    <section
      aria-label="Symbol, footprint and 3D model"
      className="flex min-w-0 flex-col items-center justify-center gap-3 rounded-xl border border-dashed p-8 text-center text-sm lg:min-h-80"
    >
      <BoxIcon className="size-8 text-muted-foreground/60" aria-hidden />
      <div className="space-y-1">
        <p className="font-medium">No symbol, footprint or 3D model yet</p>
        <p className="text-muted-foreground">The app can look for them on PartReel and EasyEDA.</p>
      </div>
      <div className="flex flex-wrap justify-center gap-2">
        <GetFootprint part={part} />
        <Button asChild variant="ghost" size="sm" className="pointer-coarse:h-10">
          <Link to={filesUrl} replace>
            Add your own files
          </Link>
        </Button>
      </div>
    </section>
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
        <div key={index} className={cn('min-w-0', value.length > 60 ? 'col-span-full' : value.length > 24 && 'col-span-full sm:col-span-2')}>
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
