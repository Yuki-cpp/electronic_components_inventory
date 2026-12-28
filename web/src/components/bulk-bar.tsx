import { useState } from 'react'
import { toast } from 'sonner'

import { Combobox } from '@/components/combobox'
import { BusyButton, ConfirmDialog } from '@/components/common'
import { CategoryInput } from '@/components/part-fields'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select'
import { request } from '@/lib/api'
import { fetchForParts } from '@/lib/cad-sites'
import { useApp, useChange, useRestore } from '@/lib/queries'
import { count } from '@/lib/text'

const ACTIONS = {
  location: 'Change storage location',
  category: 'Change category',
  minimum_quantity: 'Change minimum stock',
  refill: 'Add to refill list',
  library: 'Add to KiCad library',
  fetch: 'Fetch KiCad files',
  delete: 'Delete',
}

/** What can be done with all the ticked parts at once. */
export function BulkBar({ ids, onDone }: { ids: string[]; onDone: () => void }) {
  const { suggestions } = useApp()
  const [action, setAction] = useState<keyof typeof ACTIONS>('location')
  const [value, setValue] = useState('')
  const [isAsking, setIsAsking] = useState(false)
  const [done, setDone] = useState(0)
  const restore = useRestore()
  const fetchFiles = useChange(() => fetchForParts(ids, setDone), {
    onSuccess: ({ withFiles, asked, problems }) => {
      const text = `KiCad files found for ${withFiles} of ${count(asked, 'part')}.`
      if (problems.length) toast.warning(text, { description: problems.join(' '), duration: 15_000 })
      else toast.success(text)
      onDone()
    },
  })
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
  return (
    <form
      aria-label="Change the selected parts"
      onSubmit={(event) => {
        event.preventDefault()
        if (action === 'delete') setIsAsking(true)
        else if (action === 'fetch') {
          setDone(0)
          fetchFiles.mutate()
        }
        else apply.mutate()
      }}
      className="sticky bottom-3 z-10 mx-auto flex w-full max-w-4xl flex-wrap items-center gap-2 rounded-xl border bg-popover p-3 shadow-lg"
    >
      <strong role="status" className="px-1 text-sm font-medium whitespace-nowrap">
        {fetchFiles.isPending ? `${done} of ${count(ids.length, 'part')} done` : `${count(ids.length, 'part')} selected`}
      </strong>
      <div className="min-w-52 flex-1 sm:flex-none">
        <NativeSelect
          aria-label="What to do with the selected parts"
          value={action}
          disabled={fetchFiles.isPending}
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
        <BusyButton type="submit" busy={apply.isPending || fetchFiles.isPending} variant={action === 'delete' ? 'destructive' : 'default'}>
          {action === 'delete' ? 'Delete' : 'Apply'}
        </BusyButton>
        <Button type="button" variant="ghost" onClick={onDone}>
          Clear selection
        </Button>
      </div>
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
