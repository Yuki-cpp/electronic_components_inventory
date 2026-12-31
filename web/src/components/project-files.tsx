/** The photos and other files of a project or a part. */
import { FileIcon, PaperclipIcon, Trash2Icon } from 'lucide-react'
import { useRef, useState } from 'react'
import { toast } from 'sonner'

import { BusyButton, ConfirmDialog } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { apiUrl, request } from '@/lib/api'
import { shrinkPhoto } from '@/lib/projects'
import { useChange } from '@/lib/queries'
import { fileSize } from '@/lib/text'
import type { ProjectFile } from '@/lib/types'

export function ProjectFiles({ project, files }: { project: number; files: ProjectFile[] }) {
  return <FilesSection files={files} upload={`projects/${project}/files`} url={(id) => apiUrl(`projects/${project}/files/${id}`)} empty="None yet. The first photo is shown on the project's card." />
}

/** Photos and files at an address of the API: the list is sent to upload, and each one is at url. */
export function FilesSection({ files, upload, url: address, empty }: { files: ProjectFile[]; upload: string; url: (id: number) => string; empty: string }) {
  const picker = useRef<HTMLInputElement>(null)
  const [shown, setShown] = useState<ProjectFile | null>(null)
  const [doomed, setDoomed] = useState<ProjectFile | null>(null)
  const add = useChange(
    async (chosen: File[]) => {
      const body = new FormData()
      // One after the other, because a large photo needs a lot of memory.
      for (const file of chosen) body.append('files', await shrinkPhoto(file))
      return request<{ message: string }>(upload, { method: 'POST', body })
    },
    { onSuccess: ({ message }) => void toast.success(message) },
  )
  const remove = useChange(
    (id: number) => request<{ message: string }>(address(id).replace(/^\/api\//, ''), { method: 'DELETE' }),
    {
      onSuccess: ({ message }) => {
        toast.success(message)
        setDoomed(null)
        setShown(null)
      },
    },
  )
  const photos = files.filter(({ is_photo }) => is_photo)
  const others = files.filter(({ is_photo }) => !is_photo)
  const url = (file: ProjectFile) => address(file.id)
  return (
    <section
      aria-label="Photos and files"
      className="space-y-3"
      onDragOver={(event) => event.preventDefault()}
      onDrop={(event) => {
        event.preventDefault()
        const dropped = [...event.dataTransfer.files]
        if (dropped.length) add.mutate(dropped)
      }}
    >
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-sm font-semibold">Photos and files</h2>
        <input
          ref={picker}
          type="file"
          multiple
          hidden
          aria-label="Photos and files to add"
          onChange={(event) => {
            const chosen = [...(event.target.files ?? [])]
            // So that choosing the same file again counts as a change.
            event.target.value = ''
            if (chosen.length) add.mutate(chosen)
          }}
        />
        <BusyButton variant="outline" size="sm" className="pointer-coarse:h-10" busy={add.isPending} onClick={() => picker.current?.click()}>
          <PaperclipIcon /> Attach
        </BusyButton>
      </div>
      {!files.length && <p className="text-sm text-muted-foreground">{empty}</p>}
      {photos.length > 0 && (
        <ul className="grid grid-cols-3 gap-2">
          {photos.map((photo) => (
            <li key={photo.id}>
              <button
                type="button"
                aria-label={`Enlarge ${photo.filename}`}
                onClick={() => setShown(photo)}
                className="block aspect-square w-full overflow-hidden rounded-lg border outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
              >
                <img src={url(photo)} alt="" loading="lazy" className="size-full object-cover" />
              </button>
            </li>
          ))}
        </ul>
      )}
      {others.length > 0 && (
        <ul className="divide-y rounded-lg border text-sm">
          {others.map((file) => (
            <li key={file.id} className="flex items-center gap-2 py-1 pr-1 pl-3">
              <FileIcon className="size-4 shrink-0 text-muted-foreground" aria-hidden />
              <a href={url(file)} target="_blank" rel="noopener noreferrer" className="min-w-0 flex-1 underline-offset-4 wrap-anywhere hover:underline">
                {file.filename} <span className="text-xs whitespace-nowrap text-muted-foreground">{fileSize(file.size)}</span>
              </a>
              <Button variant="ghost" size="icon" aria-label={`Delete ${file.filename}`} onClick={() => setDoomed(file)}>
                <Trash2Icon />
              </Button>
            </li>
          ))}
        </ul>
      )}
      <Dialog open={!!shown} onOpenChange={(isOpen) => !isOpen && setShown(null)}>
        {shown && (
          <DialogContent className="sm:max-w-4xl">
            <DialogHeader>
              <DialogTitle className="pr-8 wrap-anywhere">{shown.filename}</DialogTitle>
              <DialogDescription>{fileSize(shown.size)}</DialogDescription>
            </DialogHeader>
            <img src={url(shown)} alt={shown.filename} className="mx-auto max-h-[70svh] rounded-lg object-contain" />
            <Button variant="outline" className="w-fit" onClick={() => setDoomed(shown)}>
              <Trash2Icon /> Delete photo
            </Button>
          </DialogContent>
        )}
      </Dialog>
      <ConfirmDialog
        open={!!doomed}
        title={`Delete ${doomed?.filename}?`}
        text="This cannot be undone."
        action="Delete"
        busy={remove.isPending}
        onConfirm={() => remove.mutate(doomed!.id)}
        onClose={() => setDoomed(null)}
      />
    </section>
  )
}
