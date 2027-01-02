/** What a project gives, so that other projects can use it like a regulator or a battery. */
import { useQuery } from '@tanstack/react-query'
import { CodeIcon, PencilIcon, PlugZapIcon, PlusIcon, Trash2Icon } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'

import { CompanionForm, CompanionNote } from '@/components/part-data'
import { Button } from '@/components/ui/button'
import { ValuesForm } from '@/components/values-form'
import { request } from '@/lib/api'
import { useProfile } from '@/lib/profiles'
import { useChange, useProjectValues } from '@/lib/queries'
import { joinNames } from '@/lib/text'

export function ProjectSupply({ project, name }: { project: number; name: string }) {
  const { data } = useProjectValues(String(project))
  const [isEditing, setIsEditing] = useState(false)
  if (!data) return null
  const { values, missing, used_in } = data
  return (
    <section aria-label="Use in other projects" className="space-y-2 text-sm">
      <h2 className="font-semibold">Use in other projects</h2>
      {values.length ? (
        <>
          <dl className="grid gap-y-1">
            {values.map((value) => (
              <div key={value.name} className="flex justify-between gap-3">
                <dt className="text-muted-foreground">{value.label}</dt>
                <dd className="text-right">{value.text}</dd>
              </div>
            ))}
          </dl>
          {missing.length > 0 && <p className="text-warning">To make a rail by itself, it also needs: {joinNames(missing).toLowerCase()}.</p>}
        </>
      ) : (
        <p className="text-muted-foreground">
          Does it give power, like a buck converter does? Enter what it gives, and it makes a supply rail in the projects you add it to.
        </p>
      )}
      {used_in.length > 0 && <p className="wrap-anywhere">Used in {joinNames(used_in)}.</p>}
      <div className="flex flex-wrap gap-2">
        <Button variant="outline" size="sm" className="pointer-coarse:h-11" onClick={() => setIsEditing(true)}>
          {values.length ? (
            <>
              <PencilIcon /> Edit what it gives
            </>
          ) : (
            <>
              <PlugZapIcon /> Make it a power source
            </>
          )}
        </Button>
        <ProfileLink project={project} />
      </div>
      <OwnCompanions project={project} name={name} />
      {isEditing && (
        <ValuesForm
          title={`What ${name} gives`}
          text="Leave empty what you do not know. Give the unit, such as 2 A."
          hint="These values are from its power budget. Check them before you save."
          path={`projects/${project}/values`}
          kind={data.kind || 'regulator'}
          kinds={data.kinds}
          none={values.length ? 'No power source' : undefined}
          saved={values}
          suggested={data.suggested}
          onClose={() => setIsEditing(false)}
        />
      )}
    </section>
  )
}

/** Its power profile: inputs, outputs and a script, like a part's. */
function ProfileLink({ project }: { project: number }) {
  const { data } = useProfile({ kind: 'project', id: project, name: '' })
  return (
    <Button variant="outline" size="sm" className="pointer-coarse:h-11" asChild>
      <Link to={`/projects/${project}/profile`}>
        <CodeIcon /> {data?.is_own ? 'Edit its power profile' : 'Give it a power profile'}
      </Link>
    </Button>
  )
}

interface OwnCompanion {
  id: number
  type: string
  text: string
  purpose: string
  note: string
  quantity: number
  form: Record<string, string>
}

/** What a project needs around it when another project uses it, such as a capacitor at its input. */
function OwnCompanions({ project, name }: { project: number; name: string }) {
  const path = `projects/${project}/own-companions`
  const { data } = useQuery({
    queryKey: ['project', String(project), 'own-companions'],
    queryFn: () => request<{ companions: OwnCompanion[] }>(path),
  })
  const [editing, setEditing] = useState<OwnCompanion | 'new' | null>(null)
  const remove = useChange((id: number) => request(`${path}/${id}`, { method: 'DELETE' }))
  const companions = data?.companions ?? []
  return (
    <div className="space-y-1.5 pt-2">
      <h3 className="font-medium">What it needs around it</h3>
      {companions.length ? (
        <ul className="space-y-1">
          {companions.map((companion) => (
            <li key={companion.id} className="flex items-start gap-2">
              <button type="button" className="min-w-0 flex-1 text-left wrap-anywhere hover:underline" onClick={() => setEditing(companion)}>
                {companion.quantity > 1 && `${companion.quantity} × `}
                {companion.text}
                {companion.purpose && <span className="block text-xs text-muted-foreground">{companion.purpose}</span>}
                {companion.note && <CompanionNote note={companion.note} />}
              </button>
              <Button
                variant="ghost"
                size="icon"
                className="size-7 pointer-coarse:size-11"
                aria-label={`Remove ${companion.text}`}
                disabled={remove.isPending}
                onClick={() => remove.mutate(companion.id)}
              >
                <Trash2Icon />
              </Button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-muted-foreground">Nothing yet. Projects that use it get these added to their companions.</p>
      )}
      <Button variant="ghost" size="sm" className="-ml-2 pointer-coarse:h-11" onClick={() => setEditing('new')}>
        <PlusIcon /> Add a companion
      </Button>
      {editing && <CompanionForm path={path} owner={name} companion={editing === 'new' ? undefined : editing} onClose={() => setEditing(null)} />}
    </div>
  )
}
