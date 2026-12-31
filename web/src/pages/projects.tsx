import { CircuitBoardIcon, ColumnsIcon, FolderKanbanIcon, ListChecksIcon, PlusIcon, Undo2Icon, WaypointsIcon } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { toast } from 'sonner'

import { Empty, LoadingRows, Page, PageHeader, Problem } from '@/components/common'
import { ProjectForm } from '@/components/project-form'
import { StatusBadge } from '@/components/project-marks'
import { Button } from '@/components/ui/button'
import { apiUrl, request } from '@/lib/api'
import { useChange, useProjects } from '@/lib/queries'
import { count } from '@/lib/text'
import type { ProjectSummary } from '@/lib/types'

export function useRestoreProject() {
  return useChange((id: number) => request<{ message: string }>(`projects/${id}/restore`, { method: 'POST', body: {} }), {
    onSuccess: ({ message }) => void toast.success(message),
  })
}

export function ProjectsPage() {
  const { data, error } = useProjects()
  const navigate = useNavigate()
  const restore = useRestoreProject()
  const [isAdding, setIsAdding] = useState(false)
  return (
    <Page>
      <PageHeader title="Projects" text="What your parts are for, and whether you have enough of them.">
        {data && data.projects.length > 1 && (
          <>
            <Button asChild variant="outline" className="pointer-coarse:h-11">
              <Link to="/projects/compare">
                <ColumnsIcon /> Compare two
              </Link>
            </Button>
            <Button asChild variant="outline" className="pointer-coarse:h-11">
              <Link to="/projects/plan">
                <ListChecksIcon /> Plan several
              </Link>
            </Button>
          </>
        )}
        <Button asChild variant="outline" className="pointer-coarse:h-11">
          <Link to="/projects/supply-designer">
            <WaypointsIcon /> Supply designer
          </Link>
        </Button>
        <Button className="pointer-coarse:h-11" onClick={() => setIsAdding(true)}>
          <PlusIcon /> New project
        </Button>
      </PageHeader>
      <Problem error={error} />
      {!data && !error && <LoadingRows label="Loading the projects" />}
      {data && !data.projects.length && (
        <Empty icon={FolderKanbanIcon} title="No projects yet">
          Create one and list the parts it needs. The app then tells you what is missing, and takes the parts from your stock
          when you build it.
        </Empty>
      )}
      {!!data?.projects.length && (
        <ul aria-label="Projects" className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {data.projects.map((project) => (
            <ProjectCard key={project.id} project={project} />
          ))}
        </ul>
      )}
      {!!data?.deleted.length && (
        <section aria-labelledby="deleted-projects" className="space-y-2">
          <h2 id="deleted-projects" className="text-sm font-semibold">
            Recently deleted
          </h2>
          <ul className="divide-y rounded-lg border text-sm">
            {data.deleted.map(({ id, name }) => (
              <li key={id} className="flex items-center justify-between gap-3 px-4 py-2">
                <span className="min-w-0 text-muted-foreground wrap-anywhere">{name}</span>
                <Button
                  variant="ghost"
                  size="sm"
                  className="pointer-coarse:h-10"
                  aria-label={`Restore ${name}`}
                  disabled={restore.isPending}
                  onClick={() => restore.mutate(id)}
                >
                  <Undo2Icon /> Restore
                </Button>
              </li>
            ))}
          </ul>
        </section>
      )}
      {isAdding && <ProjectForm onSaved={(id) => void navigate(`/projects/${id}`)} onClose={() => setIsAdding(false)} />}
    </Page>
  )
}

export function ProjectCard({ project }: { project: ProjectSummary }) {
  const { id, name, description, status, parts, buildable, built, cover } = project
  return (
    <li className="group relative flex flex-col overflow-hidden rounded-xl border bg-card transition-shadow focus-within:ring-[3px] focus-within:ring-ring/50 hover:shadow-md">
      <div className="grid aspect-video place-items-center overflow-hidden border-b bg-linear-to-br from-primary/15 to-primary/5">
        {cover ? (
          <img
            src={apiUrl(`projects/${id}/files/${cover}`)}
            alt=""
            loading="lazy"
            className="size-full object-cover transition-transform duration-300 group-hover:scale-[1.03] motion-reduce:transition-none"
          />
        ) : (
          <CircuitBoardIcon className="size-12 text-primary/35" aria-hidden />
        )}
      </div>
      <div className="flex flex-1 flex-col gap-2 p-4">
        <div className="flex items-start justify-between gap-2">
          <h2 className="min-w-0 font-semibold wrap-anywhere">
            {/* The whole card is the link. */}
            <Link to={`/projects/${id}`} className="outline-none after:absolute after:inset-0">
              {name}
            </Link>
          </h2>
          <StatusBadge status={status} />
        </div>
        {description && <p className="line-clamp-2 text-sm text-muted-foreground">{description}</p>}
        <p className="mt-auto pt-1 text-xs text-muted-foreground">
          {[count(parts, 'part'), built > 0 && `${built.toLocaleString('en-US')} built`].filter(Boolean).join(' · ')}
          {buildable !== null && (
            <>
              {' · '}
              <span className={buildable ? 'font-medium text-success' : 'font-medium text-warning'}>
                {buildable ? `enough for ${buildable.toLocaleString('en-US')}` : 'parts missing'}
              </span>
            </>
          )}
        </p>
      </div>
    </li>
  )
}
