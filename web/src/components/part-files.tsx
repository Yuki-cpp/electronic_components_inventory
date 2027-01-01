/** The datasheet and the KiCad files of a part. */
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { cn } from 'cn'
import { ExternalLinkIcon, PencilIcon, SearchIcon, Trash2Icon, UploadIcon, XIcon } from 'lucide-react'
import { lazy, Suspense, useEffect, useRef, useState, type DragEvent, type ReactNode } from 'react'
import { Link } from 'react-router'
import { toast } from 'sonner'

import { Combobox } from '@/components/combobox'
import { BusyButton, ConfirmDialog, OutLink, Problem, Spinner } from '@/components/common'
import { LabeledField } from '@/components/part-fields'
import { ListTick } from '@/components/part-marks'
import { Button } from '@/components/ui/button'
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select'
import { ApiError, apiUrl, request } from '@/lib/api'
import { summarize } from '@/lib/cad-sites'
import { readDrop } from '@/lib/dropped-files'
import { editPinsUrl } from '@/lib/pins'
import { showProblem, useApp, useChange } from '@/lib/queries'
import { count, safeUrl } from '@/lib/text'
import type { CadSource, FetchReply, FileKind, FilesReply, Part, SupplierKey } from '@/lib/types'
import { Section } from './part-details'

// Not part of the page, so that opening a part does not wait for it.
const Previews = lazy(() => import('./previews'))

interface Upload {
  files: File[]
  choices: Record<string, string>
}

interface Choice extends Upload {
  field: string
  options: string[]
  question: string
}

export function useFiles(part: Part) {
  const [choice, setChoice] = useState<Choice | null>(null)
  const client = useQueryClient()
  const add = useChange(
    ({ files, choices }: Upload) => {
      const body = new FormData()
      for (const file of files) body.append('files', file, file.name)
      for (const [name, value] of Object.entries(choices)) body.append(name, value)
      return request<FilesReply>('part/files', { method: 'POST', query: { id: part.id }, body })
    },
    {
      quiet: true,
      onSuccess: ({ message }) => {
        // A new file can have the same name as the old one.
        void client.resetQueries({ queryKey: ['preview', part.id] })
        toast.success(message)
      },
    },
  )
  const upload = (input: Upload) => {
    setChoice(null)
    add.mutate(input, {
      onError: (error) => {
        // Several symbols, footprints or models fit, so ask which one.
        const wanted = error instanceof ApiError ? (error.details.choice as Pick<Choice, 'field' | 'options'>) : null
        if (wanted) setChoice({ ...input, ...wanted, question: (error as Error).message })
        else showProblem(error)
      },
    })
  }
  return { upload, choice, setChoice, isBusy: add.isPending }
}

type Files = ReturnType<typeof useFiles>

/** Downloading the datasheet. Without a link, the user chooses the supplier to ask for one, if there are several. */
export function useDatasheetFetch(part: Part, quiet = false) {
  const { ready } = useApp()
  const fetchIt = useChange(
    (supplier: string) =>
      request<FilesReply>('part/datasheet', { method: 'POST', query: { id: part.id }, body: { supplier } }),
    { quiet, onSuccess: ({ message }) => void toast.success(message) },
  )
  const sources = part.datasheet_url || ready.length < 2 ? [{ key: '', label: 'Download PDF' }] : []
  if (!sources.length) for (const { key, name } of ready) sources.push({ key, label: `Download from ${name}` })
  return { fetchIt, sources }
}

const isPdf = (file: File) => file.type === 'application/pdf' || /\.pdf$/i.test(file.name)

/** Chooses a PDF on this device and saves it as the datasheet. */
export function UploadDatasheet({ part, label }: { part: Part; label: string }) {
  const picker = useRef<HTMLInputElement>(null)
  const { upload, isBusy } = useFiles(part)
  return (
    <>
      <input
        ref={picker}
        type="file"
        accept=".pdf,application/pdf"
        hidden
        aria-label={`${label}: choose the file`}
        onChange={(event) => {
          const chosen = [...(event.target.files ?? [])]
          // So that choosing the same file again counts as a change.
          event.target.value = ''
          if (chosen.length) upload({ files: chosen, choices: {} })
        }}
      />
      <BusyButton variant="outline" size="sm" className="pointer-coarse:h-10" busy={isBusy} onClick={() => picker.current?.click()}>
        <UploadIcon /> {label}
      </BusyButton>
    </>
  )
}

/** Saves a PDF that is dropped anywhere on it as the datasheet, except on a place inside that takes files itself. */
export function DatasheetDrop({ part, className, children }: { part: Part; className?: string; children: ReactNode }) {
  const { upload } = useFiles(part)
  const [isDragging, setIsDragging] = useState(false)
  // Dialogs are children too, but not inside it on the page.
  const isForUs = (event: DragEvent) =>
    !event.defaultPrevented &&
    event.dataTransfer.types.includes('Files') &&
    event.currentTarget.contains(event.target as Node)
  const drop = (event: DragEvent) => {
    setIsDragging(false)
    if (!isForUs(event)) return
    event.preventDefault()
    const files = [...event.dataTransfer.files]
    if (!files.length || !files.every(isPdf)) {
      toast.error('Only a datasheet PDF can be dropped here. KiCad files go under Details, Files and history.')
      return
    }
    const save = () => upload({ files, choices: {} })
    if (!part.has_datasheet) save()
    else toast.info(`${part.id} already has a datasheet.`, { duration: 10_000, action: { label: 'Replace it', onClick: save } })
  }
  return (
    <div
      className={cn('relative', className)}
      onDragOver={(event) => {
        const isOver = isForUs(event)
        if (isOver) event.preventDefault()
        setIsDragging(isOver)
      }}
      onDragLeave={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setIsDragging(false)
      }}
      onDrop={drop}
    >
      {children}
      {isDragging && (
        <div className="pointer-events-none absolute inset-0 z-20 rounded-xl border-2 border-dashed border-ring bg-background/70">
          <p className="sticky top-24 mx-auto mt-24 flex w-fit items-center gap-2 rounded-lg border bg-popover px-4 py-3 text-sm font-medium shadow-md">
            <UploadIcon className="size-4" aria-hidden /> Drop the datasheet PDF here
          </p>
        </div>
      )}
    </div>
  )
}

export function DatasheetSection({ part }: { part: Part }) {
  const { enabled } = useApp()
  const [error, setError] = useState<unknown>(null)
  const { fetchIt, sources } = useDatasheetFetch(part, true)
  const remove = useChange(
    () => request<FilesReply>('part/datasheet', { method: 'DELETE', query: { id: part.id } }),
    { onSuccess: ({ message }) => void toast.success(message) },
  )
  const download = (supplier: string) => {
    setError(null)
    fetchIt.mutate(supplier, { onError: setError })
  }
  return (
    <Section title="Datasheet">
      <div className="flex flex-wrap gap-2">
        {part.has_datasheet ? (
          <>
            <Button asChild variant="outline" size="sm" className="pointer-coarse:h-10">
              <a href={apiUrl('part/datasheet', { id: part.id })} target="_blank" rel="noopener noreferrer">
                Open datasheet
              </a>
            </Button>
            <UploadDatasheet part={part} label="Replace PDF" />
            <BusyButton variant="ghost" size="sm" className="pointer-coarse:h-10" busy={remove.isPending} onClick={() => remove.mutate()}>
              Remove saved PDF
            </BusyButton>
          </>
        ) : (
          <>
            {sources.map(({ key, label }) => (
              <BusyButton
                key={key}
                variant="outline"
                size="sm"
                className="pointer-coarse:h-10"
                busy={fetchIt.isPending && fetchIt.variables === key}
                disabled={fetchIt.isPending}
                onClick={() => download(key)}
              >
                {label}
              </BusyButton>
            ))}
            <UploadDatasheet part={part} label="Upload PDF" />
            {part.datasheet_url ? (
              <Button asChild variant="ghost" size="sm" className="pointer-coarse:h-10">
                <OutLink href={part.datasheet_url}>Open datasheet link</OutLink>
              </Button>
            ) : (
              enabled.map(({ key, name }) => (
                <Button asChild key={key} variant="ghost" size="sm" className="pointer-coarse:h-10">
                  <OutLink href={part.search_urls[key]}>Find on {name}</OutLink>
                </Button>
              ))
            )}
          </>
        )}
      </div>
      <Problem error={error} />
    </Section>
  )
}

type Source = SupplierKey | 'componentsearch'

const HINTS: Record<Source, string> = {
  digikey: 'On the DigiKey page, find “EDA/CAD Models”, choose KiCad and download the zip.',
  mouser: 'On the Mouser page, click “ECAD Model” and download the zip for KiCad. You may have to sign in first.',
  lcsc: 'On the LCSC page, look for the KiCad files among the part’s CAD models. LCSC may only offer EasyEDA’s, which “Fetch” gets for you.',
  componentsearch: 'On Component Search Engine, sign in, open the part and download its model as a zip.',
}
const WATCH_TIME = 30 * 60 * 1000

export function KicadSection({ part, files }: { part: Part; files: Files }) {
  const { enabled, file_kinds, can_manage, is_server, cad_source_names } = useApp()
  const [watch, setWatch] = useState<{ source: Source; since: number } | null>(null)
  const [isDragging, setIsDragging] = useState(false)
  const [origin, setOrigin] = useState('')
  const used = part.cad_sources.find((source) => source.is_used)
  // Without a name, the app recognizes the website of a zip.
  const add = (chosen: File[], choices: Record<string, string> = {}) =>
    files.upload({ files: chosen, choices: origin.trim() ? { ...choices, source: origin.trim() } : choices })
  const remove = useChange(
    (kind: FileKind) => request<FilesReply>('part/files', { method: 'DELETE', query: { id: part.id, kind } }),
    { onSuccess: ({ message }) => void toast.success(message) },
  )

  const open = async (source: Source) => {
    setWatch({ source, since: Date.now() })
    if (source === 'componentsearch') {
      window.open(part.search_urls.componentsearch, '_blank', 'noopener,noreferrer')
      return
    }
    // Opened before asking, because browsers block a tab that opens later than the click.
    const tab = window.open('about:blank', '_blank')
    let url = part.search_urls[source]
    try {
      url = (await request<{ url: string }>('part/product-page', { query: { id: part.id, supplier: source } })).url
    } catch {
      // The search for the part number still helps.
    }
    if (!tab) return
    tab.opener = null
    tab.location.replace(url)
  }

  const drop = async (event: DragEvent) => {
    event.preventDefault()
    setIsDragging(false)
    try {
      const dropped = await readDrop(event.dataTransfer)
      if (dropped.length) add(dropped)
      else toast.error('That folder holds no KiCad or STEP files.')
    } catch {
      toast.error('Those files could not be read. Try choosing them instead.')
    }
  }

  const sources: { key: Source; name: string }[] = [
    ...enabled,
    { key: 'componentsearch', name: 'Component Search Engine' },
  ]
  return (
    <Section title="KiCad files">
      <label className="flex w-fit items-center gap-2 text-sm">
        <ListTick part={part} list="library" /> In the KiCad library
      </label>
      <FetchFiles part={part} />
      {part.cad_sources.length > 0 && <Sources part={part} />}
      {used && <ul aria-label={`Files from ${used.name}`} className="divide-y rounded-lg border text-sm">
        {file_kinds.map(({ key, label }) => (
          <li key={key} className="flex min-h-10 items-center gap-3 px-3">
            <span className="w-20 shrink-0 text-muted-foreground">{label}</span>
            <span className={cn('min-w-0 flex-1 py-2 wrap-anywhere', !part.cad[key] && 'text-muted-foreground')}>
              {part.cad[key] ?? 'Not added'}
              {key === 'symbol' && used.edited_pins > 0 && <span className="text-muted-foreground"> · {count(used.edited_pins, 'pin')} changed</span>}
            </span>
            {key === 'symbol' && part.cad.symbol && (
              <Button asChild variant="ghost" size="sm" className="pointer-coarse:h-10">
                <Link to={editPinsUrl(part.id)}>
                  <PencilIcon /> Edit pins
                </Link>
              </Button>
            )}
            {part.cad[key] && (
              <Button
                variant="ghost"
                size="icon"
                className="size-8"
                aria-label={`Remove the ${label.toLowerCase()} file`}
                disabled={remove.isPending}
                onClick={() => remove.mutate(key)}
              >
                <XIcon />
              </Button>
            )}
          </li>
        ))}
      </ul>}

      <label
        onDragOver={(event) => {
          event.preventDefault()
          setIsDragging(true)
        }}
        onDragLeave={() => setIsDragging(false)}
        onDrop={drop}
        className={cn(
          'flex cursor-pointer flex-col items-center gap-1 rounded-lg border border-dashed p-5 text-center text-sm hover:bg-muted/50 has-focus-visible:ring-[3px] has-focus-visible:ring-ring/50',
          isDragging && 'border-ring bg-muted',
        )}
      >
        {files.isBusy ? <Spinner label="Adding files" /> : <UploadIcon className="size-4 text-muted-foreground" aria-hidden />}
        <strong className="font-medium">
          {files.isBusy ? 'Adding files…' : (
            <>
              <span className="pointer-coarse:hidden">Drop files here, or click to choose</span>
              <span className="hidden pointer-coarse:inline">Tap to choose files</span>
            </>
          )}
        </strong>
        <span className="text-xs text-muted-foreground">
          A zip or folder from Ultra Librarian, SnapMagic or Component Search Engine, single KiCad and STEP files, or a
          datasheet PDF.
        </span>
        <input
          type="file"
          multiple
          className="sr-only"
          disabled={files.isBusy}
          aria-label="Add KiCad files or a datasheet"
          onChange={(event) => {
            const chosen = [...(event.target.files ?? [])]
            event.target.value = ''
            if (chosen.length) add(chosen)
          }}
        />
      </label>
      {files.choice && <ChoiceForm choice={files.choice} files={files} />}
      <LabeledField label="Where your files are from" optional>
        {(id) => (
          <Combobox
            id={id}
            maxLength={60}
            placeholder="Recognized from the zip, or “My files”"
            value={origin}
            onChange={setOrigin}
            options={[
              ...new Set([
                ...part.cad_sources.filter((source) => !source.is_fetched).map((source) => source.name),
                ...cad_source_names,
              ]),
            ]}
          />
        )}
      </LabeledField>

      <div className="space-y-2">
        <p className="text-xs font-medium">Get KiCad files from</p>
        <div className="flex flex-wrap gap-2">
          {sources.map(({ key, name }) => (
            <Button key={key} variant="outline" size="sm" className="pointer-coarse:h-10" onClick={() => void open(key)}>
              {name} <ExternalLinkIcon aria-hidden />
            </Button>
          ))}
        </div>
      </div>
      {watch &&
        (!can_manage || is_server ? (
          <p role="status" className="rounded-lg bg-muted p-3 text-sm">
            {HINTS[watch.source]} Then add the file above.
          </p>
        ) : (
          <DownloadWatch
            key={watch.since}
            {...watch}
            onAdd={(download) => {
              setWatch(null)
              add([], { download })
            }}
            onEnd={() => setWatch(null)}
          />
        ))}
    </Section>
  )
}

/** Looks on the websites that let the app fetch files. */
export function useFetchFiles(part: Part, options: { quiet?: boolean; onSuccess?: (reply: FetchReply) => void } = {}) {
  const client = useQueryClient()
  return useChange(() => request<FetchReply>('part/files/fetch', { method: 'POST', query: { id: part.id } }), {
    quiet: options.quiet,
    onSuccess: (reply) => {
      void client.resetQueries({ queryKey: ['preview', part.id] })
      options.onSuccess?.(reply)
    },
  })
}

function FetchFiles({ part }: { part: Part }) {
  const fetchThem = useFetchFiles(part, { quiet: true })
  return (
    <div className="space-y-2">
      <BusyButton variant="outline" size="sm" className="pointer-coarse:h-10" busy={fetchThem.isPending} onClick={() => fetchThem.mutate()}>
        <SearchIcon aria-hidden /> Fetch from PartReel and EasyEDA
      </BusyButton>
      <div role="status" className="text-sm">
        {fetchThem.isPending ? (
          <p className="text-muted-foreground">Looking for this part number. This can take a while.</p>
        ) : (
          fetchThem.data && (
            <ul className="space-y-1">
              {fetchThem.data.sites.map((site) => (
                <li key={site.name} className={cn('wrap-anywhere', !site.added.length && 'text-muted-foreground')}>
                  {summarize(site)}
                </li>
              ))}
            </ul>
          )
        )}
      </div>
      <Problem error={fetchThem.error} />
    </div>
  )
}

/** Lets the user choose whose files the part uses. The files of different sources are never mixed. */
function Sources({ part }: { part: Part }) {
  const { file_kinds } = useApp()
  const [doomed, setDoomed] = useState<CadSource | null>(null)
  const use = useChange((source: string) =>
    request<FilesReply>('part/source', { method: 'PUT', query: { id: part.id }, body: { source } }),
  )
  const remove = useChange(
    (source: string) => request<FilesReply>('part/source', { method: 'DELETE', query: { id: part.id, source } }),
    {
      onSuccess: ({ message }) => {
        setDoomed(null)
        toast.success(message)
      },
    },
  )
  const used = part.cad_sources.find((source) => source.is_used)
  if (!used) return null
  const kinds = file_kinds.filter(({ key }) => used.files[key]).map(({ label }) => label)
  return (
    <div className="space-y-2">
      <LabeledField label="Use the files from">
        {(id) => (
          <NativeSelect
            id={id}
            value={use.isPending ? use.variables : used.name}
            onChange={(event) => use.mutate(event.target.value)}
          >
            {part.cad_sources.map(({ name }) => (
              <NativeSelectOption key={name} value={name}>
                {name}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        )}
      </LabeledField>
      <div className="flex items-start gap-1">
        <p className="min-w-0 flex-1 py-1.5 text-xs wrap-anywhere text-muted-foreground">
          {[kinds.join(', '), used.details, used.license && `license ${used.license}`].filter(Boolean).join(' · ')}
        </p>
        {safeUrl(used.url) && (
          <Button asChild variant="ghost" size="icon" className="size-8 pointer-coarse:size-11">
            <a href={used.url} target="_blank" rel="noopener noreferrer" aria-label={`Open the page of ${used.name}`}>
              <ExternalLinkIcon />
            </a>
          </Button>
        )}
        <Button
          variant="ghost"
          size="icon"
          className="size-8 pointer-coarse:size-11"
          aria-label={`Remove the files from ${used.name}`}
          onClick={() => setDoomed(used)}
        >
          <Trash2Icon />
        </Button>
      </div>
      <ConfirmDialog
        open={!!doomed}
        title={`Remove the files from ${doomed?.name}?`}
        text={doomed?.is_fetched ? 'You can fetch them again later.' : 'The app keeps no copy of them.'}
        action="Remove files"
        busy={remove.isPending}
        onConfirm={() => doomed && remove.mutate(doomed.name)}
        onClose={() => setDoomed(null)}
      />
    </div>
  )
}

/** Loads the previews when the user gets to them, and keeps their place until then. */
export function PreviewsWhenSeen({ part }: { part: Part }) {
  const place = useRef<HTMLDivElement>(null)
  const [isSeen, setIsSeen] = useState(false)
  useEffect(() => {
    const observer = new IntersectionObserver((entries) => {
      if (entries.some((entry) => entry.isIntersecting)) setIsSeen(true)
    })
    observer.observe(place.current!)
    return () => observer.disconnect()
  }, [])
  return (
    <div ref={place} className="min-h-75">
      {isSeen && (
        <Suspense>
          <Previews part={part} />
        </Suspense>
      )}
    </div>
  )
}

function ChoiceForm({ choice, files }: { choice: Choice; files: Files }) {
  const [value, setValue] = useState(choice.options[0])
  return (
    <form
      className="space-y-3 rounded-lg border p-3"
      onSubmit={(event) => {
        event.preventDefault()
        files.upload({ files: choice.files, choices: { ...choice.choices, [choice.field]: value } })
      }}
    >
      <LabeledField label={choice.question}>
        {(id) => (
          <NativeSelect id={id} autoFocus value={value} onChange={(event) => setValue(event.target.value)}>
            {choice.options.map((option) => (
              <NativeSelectOption key={option} value={option}>
                {option}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        )}
      </LabeledField>
      <div className="flex gap-2">
        <Button type="submit" size="sm">
          Use this one
        </Button>
        <Button type="button" size="sm" variant="ghost" onClick={() => files.setChoice(null)}>
          Cancel
        </Button>
      </div>
    </form>
  )
}

/** Looks for a new zip in the Downloads folder and offers to add it. */
function DownloadWatch({
  source,
  since,
  onAdd,
  onEnd,
}: {
  source: Source
  since: number
  onAdd: (file: string) => void
  onEnd: () => void
}) {
  const [ignored, setIgnored] = useState<string[]>([])
  const { data } = useQuery({
    queryKey: ['downloads', since],
    queryFn: () => request<{ files: string[] }>('downloads', { query: { since } }),
    refetchInterval: 2_000,
    // The user is on the other page while it downloads, and comes back to this one afterwards.
    refetchIntervalInBackground: true,
    refetchOnWindowFocus: 'always',
    retry: false,
  })
  useEffect(() => {
    const timer = setTimeout(onEnd, WATCH_TIME)
    return () => clearTimeout(timer)
    // The time counts from the click, and not from the last render.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])
  const offer = data?.files.find((name) => !ignored.includes(name))
  return (
    <div role="status" className="space-y-3 rounded-lg bg-muted p-3 text-sm">
      {offer ? (
        <>
          <p className="wrap-anywhere">Found {offer} in your Downloads folder.</p>
          <div className="flex gap-2">
            <Button size="sm" onClick={() => onAdd(offer)}>
              Add to this part
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setIgnored([...ignored, offer])}>
              Ignore
            </Button>
          </div>
        </>
      ) : (
        <p>{HINTS[source]} It will show up here.</p>
      )}
    </div>
  )
}
