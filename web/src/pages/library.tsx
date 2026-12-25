import { useQuery } from '@tanstack/react-query'
import { CheckIcon, CircuitBoardIcon, XIcon } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { toast } from 'sonner'

import { BusyButton, Empty, LoadingRows, Page, PageHeader, Problem } from '@/components/common'
import { LabeledField } from '@/components/part-fields'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { downloadFile, request } from '@/lib/api'
import { useApp, useChange } from '@/lib/queries'
import { partUrl } from '@/lib/text'
import type { Part } from '@/lib/types'

interface Library {
  name: string
  parts: Part[]
  can_export: boolean
}

export function LibraryPage() {
  const { file_kinds } = useApp()
  const { data, error } = useQuery({ queryKey: ['library'], queryFn: () => request<Library>('library') })
  const remove = useChange((id: string) => request('library/items', { method: 'DELETE', query: id ? { id } : { all: 1 } }))
  return (
    <Page>
      <PageHeader
        title="KiCad library"
        text={
          <>
            Tick parts under “Library” in <Link to="/parts">the parts list</Link>, then download their symbols and footprints
            together.
          </>
        }
      />
      <Problem error={error} />
      {!data ? (
        !error && <LoadingRows label="Loading the library" />
      ) : data.parts.length === 0 ? (
        <Empty icon={CircuitBoardIcon} title="No parts selected">
          Tick “Library” next to a part in <Link to="/parts">the parts list</Link>, or open a part and tick “In the KiCad
          library”.
        </Empty>
      ) : (
        <>
          <div className="space-y-2">
            <ul className="divide-y rounded-lg border">
              {data.parts.map((part) => (
                <li key={part.id} className="flex items-center gap-3 p-3 pl-4 text-sm">
                  <div className="grid min-w-0 flex-1 gap-x-6 gap-y-2 md:grid-cols-[1fr_auto] md:items-center">
                    <div className="min-w-0">
                      <Link to={partUrl(part.id)} className="font-medium underline-offset-4 hover:underline">
                        {part.description || part.id}
                      </Link>
                      <p className="text-muted-foreground wrap-anywhere">{part.id}</p>
                    </div>
                    <ul className="flex flex-wrap gap-x-5 gap-y-1">
                      {file_kinds.map(({ key, label }) => (
                        <li
                          key={key}
                          title={part.cad[key]}
                          className={`flex items-center gap-1 ${part.cad[key] ? 'text-success' : 'text-muted-foreground'}`}
                        >
                          {part.cad[key] ? <CheckIcon className="size-3.5" aria-hidden /> : <XIcon className="size-3.5" aria-hidden />}
                          {label}
                          <span className="sr-only">{part.cad[key] ? 'added' : 'missing'}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label={`Remove ${part.id} from the library`}
                    disabled={remove.isPending}
                    onClick={() => remove.mutate(part.id)}
                  >
                    <XIcon />
                  </Button>
                </li>
              ))}
            </ul>
            <p className="text-xs text-muted-foreground">
              Missing files are left out. A 3D model needs a footprint, because it is stored inside it.
            </p>
          </div>
          <Export library={data} onClear={() => remove.mutate('')} />
        </>
      )}
    </Page>
  )
}

function Export({ library, onClear }: { library: Library; onClear: () => void }) {
  const [name, setName] = useState(library.name)
  const create = useChange(() => downloadFile('library/export', { name }), {
    onSuccess: (file) => void toast.success(`${file} was downloaded.`),
  })
  return (
    <Card>
      <CardHeader>
        <CardTitle>Create the library</CardTitle>
        <CardDescription>
          The name is used for the zip, the symbol library and the footprint library, and is remembered for next time. Spaces
          become underscores.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-6">
        <form
          className="flex flex-wrap items-end gap-3"
          onSubmit={(event) => {
            event.preventDefault()
            create.mutate()
          }}
        >
          <LabeledField label="Library name" className="min-w-52 flex-1 sm:max-w-xs">
            {(id) => <Input id={id} required maxLength={60} value={name} onChange={(event) => setName(event.target.value)} />}
          </LabeledField>
          <BusyButton type="submit" busy={create.isPending} disabled={!library.can_export}>
            Create library
          </BusyButton>
          <Button type="button" variant="ghost" onClick={onClear}>
            Clear selection
          </Button>
        </form>
        <div className="space-y-2 text-sm">
          <h3 className="font-medium">Adding it to KiCad</h3>
          <ol className="list-decimal space-y-1 pl-5 text-muted-foreground">
            <li>Unzip the download to a folder you'll keep.</li>
            <li>
              In <b>Preferences &gt; Manage Symbol Libraries</b>, add the <b>.kicad_sym</b> file.
            </li>
            <li>
              In <b>Preferences &gt; Manage Footprint Libraries</b>, add the <b>.pretty</b> folder.
            </li>
            <li>Keep the library name KiCad suggests. The symbols use it to find their footprints.</li>
          </ol>
        </div>
      </CardContent>
    </Card>
  )
}
