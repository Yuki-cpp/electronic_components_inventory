import { ArrowLeftIcon, ClipboardListIcon, ColumnsIcon, CopyIcon, PencilIcon, Trash2Icon, Undo2Icon } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import { toast } from 'sonner'

import { BusyButton, ConfirmDialog, Empty, LoadingRows, OutLink, Page, PageHeader, Problem } from '@/components/common'
import { ProjectNav } from '@/components/project-nav'
import { ProjectSupply } from '@/components/project-supply'
import { PowerSummary } from '@/components/power-summary'
import { AddParts } from '@/components/project-add'
import { ProjectFiles } from '@/components/project-files'
import { ProjectForm } from '@/components/project-form'
import { CanBuild, ProjectParts } from '@/components/project-parts'
import { showTime } from '@/components/stock-history'
import { Button } from '@/components/ui/button'
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select'
import { request } from '@/lib/api'
import { compareProjectsUrl } from '@/lib/project-compare'
import { MAX_UNITS, STATUSES } from '@/lib/projects'
import { useChange, useProject } from '@/lib/queries'
import { count } from '@/lib/text'
import type { ProjectBuild, ProjectDetails } from '@/lib/types'
import { useRestoreProject } from './projects'

/** How many units to build. It is in the address, so that it is still there after coming back from the pick list. */
export function useUnits() {
  const [parameters, setParameters] = useSearchParams()
  const number = Number(parameters.get('units') ?? 1)
  const units = Number.isInteger(number) && number >= 1 && number <= MAX_UNITS ? number : 1
  return [units, (next: number) => setParameters({ units: String(next) }, { replace: true })] as const
}

export function useUndoBuild(project: number | string) {
  return useChange(
    (build: number) =>
      request<{ message: string; is_problem: boolean }>(`projects/${project}/builds/${build}/undo`, { method: 'POST', body: {} }),
    { onSuccess: (reply) => void (reply.is_problem ? toast.warning(reply.message) : toast.success(reply.message)) },
  )
}

export function ProjectPage() {
  const { id = '' } = useParams()
  const [units, setUnits] = useUnits()
  const { data, error, isPlaceholderData } = useProject(id, units)
  return (
    <Page>
      <Link to="/projects" className="-mb-3 inline-flex w-fit items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
        <ArrowLeftIcon className="size-4" aria-hidden /> All projects
      </Link>
      {data ? (
        <Details key={data.project.id} data={data} units={units} isLoading={isPlaceholderData} onUnits={setUnits} />
      ) : error ? (
        <Problem error={error} />
      ) : (
        <LoadingRows label="Loading the project" />
      )}
    </Page>
  )
}

function Details({ data, units, isLoading, onUnits }: { data: ProjectDetails; units: number; isLoading: boolean; onUnits: (units: number) => void }) {
  const { project, lines, files, builds } = data
  const [isEditing, setIsEditing] = useState(false)
  const status = useChange((value: string) => request(`projects/${project.id}`, { method: 'PUT', body: { status: value } }))
  return (
    <>
      <PageHeader title={project.name} text={project.description}>
        <div className="w-32">
          <NativeSelect
            aria-label="Status"
            className="pointer-coarse:h-11"
            value={status.isPending ? status.variables : project.status}
            disabled={status.isPending}
            onChange={(event) => status.mutate(event.target.value)}
          >
            {Object.entries(STATUSES).map(([key, label]) => (
              <NativeSelectOption key={key} value={key}>
                {label}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </div>
        <Button variant="outline" className="pointer-coarse:h-11" onClick={() => setIsEditing(true)}>
          <PencilIcon /> Edit
        </Button>
        <CopyProject project={project} />
        <Button asChild variant="outline" size="icon" className="pointer-coarse:size-11">
          <Link to={compareProjectsUrl(project.id)} aria-label="Compare with another version" title="Compare with another version">
            <ColumnsIcon />
          </Link>
        </Button>
        <DeleteProject project={project} />
      </PageHeader>
      <ProjectNav project={project.id} />
      <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_18rem]">
        <div className="min-w-0 space-y-4">
          {lines.length > 0 && <CanBuild data={data} units={units} isLoading={isLoading} onUnits={onUnits} />}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="font-semibold">Parts for one unit</h2>
            <AddParts project={project.id} />
          </div>
          {lines.length ? (
            <ProjectParts data={data} />
          ) : (
            <Empty icon={ClipboardListIcon} title="No parts yet">
              Choose “Add parts” to pick them from your inventory, or paste a list. You can also tick parts in <Link to="/parts">the parts list</Link> and choose
              “Add to a project”.
            </Empty>
          )}
        </div>
        <aside className="min-w-0 space-y-8">
          <PowerSummary project={project.id} />
          <ProjectSupply project={project.id} name={project.name} />
          <ProjectFiles project={project.id} files={files} />
          <section aria-label="Notes" className="space-y-2 text-sm">
            <h2 className="font-semibold">Notes</h2>
            {project.notes ? (
              <p className="whitespace-pre-wrap wrap-anywhere">{project.notes}</p>
            ) : (
              <p className="text-muted-foreground">None yet. Choose “Edit” to add notes and links.</p>
            )}
          </section>
          {project.links.length > 0 && (
            <section aria-label="Links" className="space-y-2 text-sm">
              <h2 className="font-semibold">Links</h2>
              <ul className="space-y-1.5">
                {project.links.map(({ title, url }, index) => (
                  <li key={index} className="wrap-anywhere">
                    <OutLink href={url}>{title || url}</OutLink>
                  </li>
                ))}
              </ul>
            </section>
          )}
          {builds.length > 0 && <Builds project={project.id} builds={builds} />}
        </aside>
      </div>
      {isEditing && <ProjectForm project={project} onSaved={() => setIsEditing(false)} onClose={() => setIsEditing(false)} />}
    </>
  )
}

/** Starts a new project from this one, such as for a new version of a board. */
function CopyProject({ project }: { project: ProjectDetails['project'] }) {
  const navigate = useNavigate()
  const copy = useChange(() => request<{ id: number; message: string }>(`projects/${project.id}/copy`, { method: 'POST', body: {} }), {
    onSuccess: ({ id, message }) => {
      toast.success(message)
      void navigate(`/projects/${id}`)
    },
  })
  return (
    <BusyButton
      variant="outline"
      size="icon"
      className="pointer-coarse:size-11"
      aria-label="Make a copy of the project"
      title="Make a copy, such as for a new version"
      busy={copy.isPending}
      onClick={() => copy.mutate()}
    >
      {!copy.isPending && <CopyIcon />}
    </BusyButton>
  )
}

function DeleteProject({ project }: { project: ProjectDetails['project'] }) {
  const navigate = useNavigate()
  const restore = useRestoreProject()
  const [isAsking, setIsAsking] = useState(false)
  const remove = useChange(() => request<{ message: string }>(`projects/${project.id}`, { method: 'DELETE' }), {
    onSuccess: ({ message }) => {
      toast.success(message, { duration: 15_000, action: { label: 'Undo', onClick: () => restore.mutate(project.id) } })
      void navigate('/projects')
    },
    gone: () => ['project', String(project.id)],
  })
  return (
    <>
      <Button variant="outline" size="icon" className="pointer-coarse:size-11" aria-label="Delete the project" onClick={() => setIsAsking(true)}>
        <Trash2Icon />
      </Button>
      <ConfirmDialog
        open={isAsking}
        title={`Delete ${project.name}?`}
        text="Your parts and their stock stay as they are. You can bring the project back from the list of projects."
        action="Delete project"
        busy={remove.isPending}
        onConfirm={() => remove.mutate()}
        onClose={() => setIsAsking(false)}
      />
    </>
  )
}

function Builds({ project, builds }: { project: number; builds: ProjectBuild[] }) {
  const undo = useUndoBuild(project)
  return (
    <section aria-label="Builds" className="space-y-2 text-sm">
      <h2 className="font-semibold">Builds</h2>
      <ul className="divide-y rounded-lg border">
        {builds.map((build) => (
          <li key={build.id} className="space-y-1 p-3">
            <div className="flex items-start justify-between gap-2">
              <div className="min-w-0">
                <p className={build.is_undone ? 'text-muted-foreground line-through' : 'font-medium'}>{count(build.units, 'unit')}</p>
                <p className="text-xs text-muted-foreground">
                  {showTime(build.built_at)}
                  {build.is_undone && ', undone later'}
                </p>
              </div>
              {!build.is_undone && (
                <BusyButton
                  variant="ghost"
                  size="sm"
                  className="pointer-coarse:h-10"
                  aria-label={`Undo the build of ${count(build.units, 'unit')}`}
                  busy={undo.isPending}
                  onClick={() => undo.mutate(build.id)}
                >
                  <Undo2Icon /> Undo
                </BusyButton>
              )}
            </div>
            {build.note && <p className="wrap-anywhere">{build.note}</p>}
            <details className="text-xs text-muted-foreground">
              <summary>{count(build.parts.length, 'part')} used</summary>
              <ul className="mt-1 space-y-0.5">
                {build.parts.map(({ part_number, quantity }) => (
                  <li key={part_number} className="flex justify-between gap-3">
                    <span className="min-w-0 wrap-anywhere">{part_number}</span>
                    <span className="tabular-nums">{quantity.toLocaleString('en-US')}</span>
                  </li>
                ))}
              </ul>
            </details>
          </li>
        ))}
      </ul>
    </section>
  )
}
