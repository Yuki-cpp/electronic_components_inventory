/** The first page: the projects in work next to the state of the inventory, so that both are a click away. */
import {
  ArrowRightIcon,
  BoxesIcon,
  CalculatorIcon,
  FileDownIcon,
  FolderKanbanIcon,
  Grid3x3Icon,
  PlusIcon,
  ShoppingCartIcon,
  TriangleAlertIcon,
  type LucideIcon,
} from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router'

import { Empty, LoadingRows, Page, PageHeader, Problem, StockNumber } from '@/components/common'
import { ProjectForm } from '@/components/project-form'
import { Button } from '@/components/ui/button'
import { useApp, usePartList, useProjects } from '@/lib/queries'
import { partUrl } from '@/lib/text'
import { ProjectCard } from './projects'

const SHOWN_PROJECTS = 6
const SHOWN_LOW = 8

export function HomePage() {
  const { counts } = useApp()
  const projects = useProjects()
  const low = usePartList({ stock: 'low' })
  const navigate = useNavigate()
  const [isAdding, setIsAdding] = useState(false)
  const all = projects.data?.projects ?? []
  const current = all.filter(({ status }) => status !== 'done')
  const shown = (current.length ? current : all).slice(0, SHOWN_PROJECTS)
  const building = all.filter(({ status }) => status === 'building').length
  return (
    <Page>
      <PageHeader title="Home" text="Your projects and your parts at a glance.">
        <Button variant="outline" className="pointer-coarse:h-11" asChild>
          <Link to="/parts/new">
            <PlusIcon /> Add a part
          </Link>
        </Button>
        <Button className="pointer-coarse:h-11" onClick={() => setIsAdding(true)}>
          <PlusIcon /> New project
        </Button>
      </PageHeader>
      <ul aria-label="Figures" className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Figure to="/projects" icon={FolderKanbanIcon} label="Projects" value={counts.projects} note={`${building.toLocaleString('en-US')} being built`} />
        <Figure to="/parts" icon={BoxesIcon} label="Parts" value={counts.parts} note="In your inventory" />
        <Figure
          to="/parts?stock=low"
          icon={TriangleAlertIcon}
          label="Running low"
          value={counts.low}
          note="Below their minimum"
          tone={counts.low ? 'warning' : undefined}
        />
        <Figure to="/refill" icon={ShoppingCartIcon} label="To buy" value={counts.refill} note="On the refill list" />
      </ul>
      <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <section aria-labelledby="home-projects" className="min-w-0 space-y-3">
          <SectionTitle id="home-projects" title={current.length ? 'Projects in work' : 'Projects'} to="/projects" more="All projects" />
          <Problem error={projects.error} />
          {!projects.data && !projects.error && <LoadingRows rows={3} label="Loading the projects" />}
          {projects.data && !all.length && (
            <Empty icon={FolderKanbanIcon} title="No projects yet">
              A project lists the parts that it needs, plans its power, and finds the parts that go with them.
            </Empty>
          )}
          {shown.length > 0 && (
            <ul aria-label="Projects" className="grid gap-4 sm:grid-cols-2">
              {shown.map((project) => (
                <ProjectCard key={project.id} project={project} />
              ))}
            </ul>
          )}
        </section>
        <aside className="min-w-0 space-y-8">
          <section aria-labelledby="home-low" className="space-y-3">
            <SectionTitle id="home-low" title="Running low" to="/parts?stock=low" more="All of them" />
            {low.data && !low.data.parts.length && <p className="text-sm text-muted-foreground">Nothing is below its minimum.</p>}
            {!!low.data?.parts.length && (
              <ul className="divide-y rounded-lg border text-sm">
                {low.data.parts.slice(0, SHOWN_LOW).map((part) => (
                  <li key={part.id} className="flex items-center justify-between gap-3 px-3 py-2">
                    <span className="min-w-0">
                      <Link to={partUrl(part.id)} className="block truncate font-medium underline-offset-4 hover:underline">
                        {part.id}
                      </Link>
                      <span className="block truncate text-xs text-muted-foreground">{part.description}</span>
                    </span>
                    <StockNumber quantity={part.quantity} isLow={part.is_low} minimum={part.minimum_quantity} />
                  </li>
                ))}
              </ul>
            )}
          </section>
          <section aria-labelledby="home-tools" className="space-y-3">
            <h2 id="home-tools" className="font-semibold">
              Shortcuts
            </h2>
            <ul className="grid gap-2 text-sm">
              {(
                [
                  ['/import', FileDownIcon, 'Import an order'],
                  ['/calculators', CalculatorIcon, 'Calculators'],
                  ['/matrix', Grid3x3Icon, 'Stock matrix'],
                ] as const
              ).map(([to, Icon, label]) => (
                <li key={to}>
                  <Link to={to} className="flex items-center gap-2 rounded-lg border px-3 py-2 hover:bg-muted/60">
                    <Icon className="size-4 text-primary" aria-hidden /> {label}
                    <ArrowRightIcon className="ml-auto size-4 text-muted-foreground" aria-hidden />
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        </aside>
      </div>
      {isAdding && <ProjectForm onSaved={(id) => void navigate(`/projects/${id}`)} onClose={() => setIsAdding(false)} />}
    </Page>
  )
}

function SectionTitle({ id, title, to, more }: { id: string; title: string; to: string; more: string }) {
  return (
    <div className="flex items-baseline justify-between gap-3">
      <h2 id={id} className="font-semibold">
        {title}
      </h2>
      <Link to={to} className="text-sm text-muted-foreground hover:text-foreground">
        {more}
      </Link>
    </div>
  )
}

function Figure({ to, icon: Icon, label, value, note, tone }: { to: string; icon: LucideIcon; label: string; value: number; note: string; tone?: 'warning' }) {
  return (
    <li>
      <Link
        to={to}
        className="group block h-full rounded-xl border bg-card p-4 transition-shadow hover:shadow-md focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none"
      >
        <span className="flex items-center gap-2 text-sm text-muted-foreground">
          <Icon className={tone === 'warning' && value ? 'size-4 text-warning' : 'size-4 text-primary'} aria-hidden /> {label}
        </span>
        <span className="block text-2xl font-semibold tracking-tight tabular-nums">{value.toLocaleString('en-US')}</span>
        <span className="block text-xs text-muted-foreground">{note}</span>
      </Link>
    </li>
  )
}
