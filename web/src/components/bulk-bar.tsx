import { ColumnsIcon } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { toast } from 'sonner'

import { Combobox } from '@/components/combobox'
import { BusyButton, ConfirmDialog } from '@/components/common'
import { CompanionOffer, useAddParts, type Offer } from '@/components/companion-offer'
import { ExportDialog } from '@/components/export-parts'
import { CategoryInput } from '@/components/part-fields'
import { useTags } from '@/components/part-tags'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select'
import { request } from '@/lib/api'
import { MOST_COMPARED } from '@/lib/compare'
import { useApp, useChange, useProjects, useRestore } from '@/lib/queries'
import { compareUrl, count } from '@/lib/text'

const ACTIONS = {
  location: 'Change storage location',
  category: 'Change category',
  minimum_quantity: 'Change minimum stock',
  tag: 'Add a tag',
  untag: 'Remove a tag',
  favorite: 'Add to favorites',
  review: 'Mark that they need a review',
  reviewed: 'Mark as reviewed',
  project: 'Add to a project',
  refill: 'Add to refill list',
  library: 'Add to KiCad library',
  fetch: 'Fetch KiCad files',
  export: 'Save to a file',
  labels: 'Print labels',
  delete: 'Delete',
}

/** What can be done with all the ticked parts at once. */
export function BulkBar({ ids, onDone }: { ids: string[]; onDone: () => void }) {
  const { suggestions } = useApp()
  const [action, setAction] = useState<keyof typeof ACTIONS>('location')
  const [value, setValue] = useState('')
  const [isAsking, setIsAsking] = useState(false)
  const [isSaving, setIsSaving] = useState(false)
  const navigate = useNavigate()
  const restore = useRestore()
  // It takes a while, so it goes on in the background, and every page shows how far it is.
  const fetchFiles = useChange(() => request<{ message: string }>('cad-files', { method: 'POST', body: { ids } }), {
    onSuccess: ({ message }) => {
      toast.success(message)
      onDone()
    },
  })
  const projects = useProjects(action === 'project')
  const tags = useTags()
  // Which quantity each part needs is set on the project's page.
  const [offer, setOffer] = useState<Offer | null>(null)
  const addToProject = useAddParts({ canOpen: true, onDone: (found) => (found ? setOffer(found) : onDone()) })
  const apply = useChange(
    () =>
      request<{ message: string; deleted?: number[] }>('parts/change', { method: 'POST', body: { ids, action, value } }),
    {
      onSuccess: ({ message, deleted }) => {
        toast.success(message, {
          duration: deleted ? 15_000 : undefined,
          action: deleted && { label: 'Undo', onClick: () => restore.mutate(deleted) },
        })
        setIsAsking(false)
        onDone()
      },
    },
  )
  if (offer) return <CompanionOffer offer={offer} onClose={onDone} />
  return (
    <form
      aria-label="Change the selected parts"
      onSubmit={(event) => {
        event.preventDefault()
        if (action === 'delete') setIsAsking(true)
        else if (action === 'fetch') fetchFiles.mutate()
        else if (action === 'export') setIsSaving(true)
        else if (action === 'labels') void navigate(`/labels?${new URLSearchParams(ids.map((id) => ['ids', id]))}`)
        else if (action === 'project') addToProject.mutate({ project: value, parts: ids.map((id) => ({ component_id: id, quantity: 1 })) })
        else apply.mutate()
      }}
      className="sticky bottom-3 z-10 mx-auto flex w-full max-w-4xl flex-wrap items-center gap-2 rounded-xl border bg-popover p-3 shadow-lg"
    >
      <strong role="status" className="px-1 text-sm font-medium whitespace-nowrap">
        {count(ids.length, 'part')} selected
      </strong>
      <div className="min-w-52 flex-1 sm:flex-none">
        <NativeSelect
          aria-label="What to do with the selected parts"
          value={action}
          onChange={(event) => {
            setAction(event.target.value as keyof typeof ACTIONS)
            setValue('')
          }}
        >
          {Object.entries(ACTIONS).map(([key, label]) => (
            <NativeSelectOption key={key} value={key}>
              {label}
            </NativeSelectOption>
          ))}
        </NativeSelect>
      </div>
      {action === 'location' && (
        <Combobox
          className="min-w-52 flex-1"
          aria-label="New storage location"
          placeholder="New location, or empty for none"
          value={value}
          onChange={setValue}
          options={suggestions.locations}
        />
      )}
      {action === 'project' && (
        <div className="min-w-52 flex-1">
          <NativeSelect aria-label="Project" required value={value} onChange={(event) => setValue(event.target.value)}>
            <NativeSelectOption value="">{projects.data?.projects.length === 0 ? 'No projects yet' : 'Choose a project…'}</NativeSelectOption>
            {projects.data?.projects.map(({ id, name }) => (
              <NativeSelectOption key={id} value={id}>
                {name}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </div>
      )}
      {(action === 'tag' || action === 'untag') && (
        <Combobox
          className="min-w-52 flex-1"
          aria-label="Tag"
          placeholder="Tag, such as audio"
          value={value}
          onChange={setValue}
          options={tags.data?.tags.map(({ tag }) => tag) ?? []}
        />
      )}
      {action === 'category' && (
        <div className="min-w-52 flex-1">
          <CategoryInput label="New category" value={value} onChange={setValue} />
        </div>
      )}
      {action === 'minimum_quantity' && (
        <Input
          type="number"
          min={0}
          step={1}
          className="min-w-52 flex-1"
          aria-label="New minimum stock"
          placeholder="New minimum, or empty for none"
          value={value}
          onChange={(event) => setValue(event.target.value)}
        />
      )}
      <div className="ml-auto flex gap-2">
        {ids.length > 1 && ids.length <= MOST_COMPARED && (
          <Button asChild variant="outline">
            <Link to={compareUrl(ids)}>
              <ColumnsIcon /> Compare
            </Link>
          </Button>
        )}
        <BusyButton type="submit" busy={apply.isPending || fetchFiles.isPending || addToProject.isPending} variant={action === 'delete' ? 'destructive' : 'default'}>
          {action === 'delete' ? 'Delete' : 'Apply'}
        </BusyButton>
        <Button type="button" variant="ghost" onClick={onDone}>
          Clear selection
        </Button>
      </div>
      {isSaving && <ExportDialog scope={{ ids }} onClose={() => setIsSaving(false)} />}
      <ConfirmDialog
        open={isAsking}
        title={`Delete ${count(ids.length, 'part')}?`}
        text="This removes the parts with their stock and files. You can bring them back with Undo, or later from Settings."
        action={ids.length === 1 ? 'Delete part' : 'Delete parts'}
        busy={apply.isPending}
        onConfirm={() => apply.mutate()}
        onClose={() => setIsAsking(false)}
      />
    </form>
  )
}
