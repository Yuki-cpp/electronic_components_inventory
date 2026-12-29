/** The details of a project, in a dialog. */
import { PlusIcon, XIcon } from 'lucide-react'
import { useState } from 'react'

import { BusyButton, Problem } from '@/components/common'
import { LabeledField } from '@/components/part-fields'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { request } from '@/lib/api'
import { useChange } from '@/lib/queries'
import type { ProjectDetails, ProjectLink } from '@/lib/types'

interface Props {
  /** Without one, this makes a new project. */
  project?: ProjectDetails['project']
  onSaved: (id: number) => void
  onClose: () => void
}

export function ProjectForm({ project, onSaved, onClose }: Props) {
  const [values, setValues] = useState({
    name: project?.name ?? '',
    description: project?.description ?? '',
    notes: project?.notes ?? '',
  })
  const [links, setLinks] = useState<ProjectLink[]>(project?.links ?? [])
  const save = useChange(
    () =>
      request<{ id?: number }>(project ? `projects/${project.id}` : 'projects', {
        method: project ? 'PUT' : 'POST',
        body: { ...values, links },
      }),
    { quiet: true, onSuccess: ({ id }) => onSaved(id ?? project!.id) },
  )
  const set = (changes: Partial<typeof values>) => setValues({ ...values, ...changes })
  const setLink = (index: number, changes: Partial<ProjectLink>) =>
    setLinks(links.map((link, at) => (at === index ? { ...link, ...changes } : link)))
  return (
    <Dialog open onOpenChange={(isOpen) => !isOpen && onClose()}>
      <DialogContent
        className="max-h-[90svh] overflow-y-auto"
        // A click beside the dialog would lose what was typed.
        onInteractOutside={(event) => event.preventDefault()}
      >
        <DialogHeader>
          <DialogTitle>{project ? 'Edit project' : 'New project'}</DialogTitle>
          <DialogDescription>
            {project ? 'The parts are changed on the page of the project.' : 'You add the parts next.'}
          </DialogDescription>
        </DialogHeader>
        <form
          className="space-y-5"
          onSubmit={(event) => {
            event.preventDefault()
            save.mutate()
          }}
        >
          <Problem error={save.error} />
          <LabeledField label="Name">
            {(id) => (
              <Input id={id} required maxLength={80} autoComplete="off" value={values.name} onChange={(event) => set({ name: event.target.value })} />
            )}
          </LabeledField>
          <LabeledField label="Description" optional>
            {(id) => (
              <Input
                id={id}
                maxLength={500}
                autoComplete="off"
                placeholder="What it is, in a sentence"
                value={values.description}
                onChange={(event) => set({ description: event.target.value })}
              />
            )}
          </LabeledField>
          {project && (
            <>
              <LabeledField label="Notes" optional>
                {(id) => (
                  <Textarea
                    id={id}
                    className="min-h-32"
                    placeholder="Ideas, decisions, things to remember"
                    value={values.notes}
                    onChange={(event) => set({ notes: event.target.value })}
                  />
                )}
              </LabeledField>
              <fieldset className="space-y-2">
                <legend className="mb-2 text-sm font-medium">Links</legend>
                {links.map((link, index) => (
                  <div key={index} className="grid grid-cols-[1fr_1.5fr_auto] gap-2">
                    <Input
                      aria-label={`Title of link ${index + 1}`}
                      placeholder="Title"
                      value={link.title}
                      onChange={(event) => setLink(index, { title: event.target.value })}
                    />
                    <Input
                      aria-label={`Address of link ${index + 1}`}
                      type="url"
                      placeholder="https://…"
                      value={link.url}
                      onChange={(event) => setLink(index, { url: event.target.value })}
                    />
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon"
                      aria-label={`Remove link ${index + 1}`}
                      onClick={() => setLinks(links.filter((_, at) => at !== index))}
                    >
                      <XIcon />
                    </Button>
                  </div>
                ))}
                <Button type="button" variant="outline" size="sm" onClick={() => setLinks([...links, { title: '', url: '' }])}>
                  <PlusIcon /> Add a link
                </Button>
              </fieldset>
            </>
          )}
          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose}>
              Cancel
            </Button>
            <BusyButton type="submit" busy={save.isPending}>
              {project ? 'Save' : 'Create project'}
            </BusyButton>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
