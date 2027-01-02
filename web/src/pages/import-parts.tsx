/** Adding the parts of a file that another inventory saved, and choosing what happens to the ones that are here already. */
import { CheckIcon, FileJsonIcon, FileUpIcon, GitMergeIcon } from 'lucide-react'
import { useRef, useState } from 'react'
import { Link } from 'react-router'
import { toast } from 'sonner'

import { BusyButton, Page, PageHeader, Problem, Segmented } from '@/components/common'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select'
import { request } from '@/lib/api'
import { useChange } from '@/lib/queries'
import { count, partUrl } from '@/lib/text'

type Status = 'new' | 'same' | 'conflict'
type Action = 'add' | 'skip' | 'keep' | 'replace' | 'data' | 'copy'
type Stock = 'add' | 'keep' | 'replace'

interface Difference {
  field: string
  mine: string
  theirs: string
}

interface ReviewedPart {
  id: string
  own_id?: string
  description: string
  component_type: string
  quantity: number
  own_quantity: number | null
  status: Status
  differences: Difference[]
  has_datasheet: boolean
  has_cad: boolean
}

interface FileReview {
  parts: ReviewedPart[]
  counts: Record<Status, number>
  has_files: boolean
  exported_at: string
}

interface Choice {
  action?: Action
  stock: Stock
}

const ACTIONS: Record<Status, { value: Action; label: string }[]> = {
  new: [
    { value: 'add', label: 'Add it' },
    { value: 'skip', label: 'Skip it' },
  ],
  same: [
    { value: 'keep', label: 'Keep it' },
    { value: 'skip', label: 'Skip it' },
  ],
  conflict: [
    { value: 'keep', label: 'Keep mine' },
    { value: 'replace', label: 'Take the file’s' },
    { value: 'data', label: 'Take only the file’s datasheet data' },
    { value: 'copy', label: 'Add it under a new ID' },
    { value: 'skip', label: 'Skip it' },
  ],
}

const FILTERS = [
  { value: 'all', label: 'All' },
  { value: 'conflict', label: 'Different' },
  { value: 'same', label: 'The same' },
  { value: 'new', label: 'New' },
] as const

export function ImportPartsPage() {
  const [file, setFile] = useState<File | null>(null)
  const [review, setReview] = useState<FileReview | null>(null)
  const [choices, setChoices] = useState<Record<string, Choice>>({})
  const [shown, setShown] = useState<(typeof FILTERS)[number]['value']>('all')
  const [done, setDone] = useState<string | null>(null)
  // The file whose review is wanted. A review of a file chosen before it arrives too late, and is left out.
  const latest = useRef<File | null>(null)
  const check = useChange(
    (chosen: File) => {
      const body = new FormData()
      body.append('file', chosen)
      return request<FileReview>('exchange/review', { method: 'POST', body })
    },
    {
      quiet: true,
      onSuccess: (found, chosen) => {
        if (chosen !== latest.current) return
        setReview(found)
        setDone(null)
        setChoices(
          Object.fromEntries(
            found.parts.map(({ id, status }) => [id, { action: status === 'new' ? 'add' : status === 'same' ? 'keep' : undefined, stock: status === 'same' ? 'keep' : 'add' }]),
          ),
        )
        setShown(found.counts.conflict ? 'conflict' : 'all')
      },
    },
  )
  const apply = useChange(
    () => {
      const body = new FormData()
      body.append('file', file!)
      body.append('choices', JSON.stringify(choices))
      return request<{ message: string }>('exchange/import', { method: 'POST', body })
    },
    {
      onSuccess: ({ message }) => {
        toast.success(message)
        setDone(message)
        setReview(null)
        setFile(null)
      },
    },
  )
  const choose = (id: string, change: Partial<Choice>) => setChoices((old) => ({ ...old, [id]: { ...old[id], ...change } }))
  const chooseAll = (action: Action) =>
    setChoices((old) => Object.fromEntries(Object.entries(old).map(([id, choice]) => [id, review!.parts.find((part) => part.id === id)!.status === 'conflict' ? { ...choice, action } : choice])))
  const open = review?.parts.filter(({ id, status }) => status === 'conflict' && !choices[id]?.action) ?? []
  const parts = review?.parts.filter(({ status }) => shown === 'all' || status === shown) ?? []
  const adding = review?.parts.filter(({ id }) => ['add', 'copy'].includes(choices[id]?.action ?? '')).length ?? 0
  const changing = review?.parts.filter(({ id }) => ['keep', 'replace', 'data'].includes(choices[id]?.action ?? '')).length ?? 0

  return (
    <Page className="max-w-4xl">
      <PageHeader
        title="Parts from a file"
        text="Add the parts that another inventory saved with Save to a file. You see first which are new, which you have already, and how those differ, and you choose what happens to each."
      />
      {done && (
        <p role="status" className="flex items-center gap-2 text-sm text-success">
          <CheckIcon className="size-4" aria-hidden /> {done}{' '}
          <Link to="/parts" className="text-foreground underline underline-offset-4">
            Open the parts list
          </Link>
        </p>
      )}
      <Card>
        <CardHeader>
          <CardTitle>Choose the file</CardTitle>
          <CardDescription>
            A .json file from <b className="font-medium">Save to a file</b> in the parts list or under Settings. Nothing changes until you choose{' '}
            <b className="font-medium">Add the parts</b>, and the app keeps a backup from just before.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-wrap items-center gap-3">
          <Button asChild variant="outline" className="pointer-coarse:h-11">
            <label>
              <FileUpIcon /> {file ? 'Choose another file' : 'Choose a file'}
              <input
                type="file"
                accept=".json,application/json"
                aria-label="File of parts"
                className="sr-only"
                onChange={(event) => {
                  const chosen = event.target.files?.[0]
                  event.target.value = ''
                  if (!chosen) return
                  latest.current = chosen
                  setFile(chosen)
                  setReview(null)
                  setDone(null)
                  check.mutate(chosen)
                }}
              />
            </label>
          </Button>
          {file && (
            <span className="flex min-w-0 items-center gap-1.5 text-sm text-muted-foreground">
              <FileJsonIcon className="size-4 shrink-0" aria-hidden /> <span className="truncate">{file.name}</span>
            </span>
          )}
          {check.isPending && <span className="text-sm text-muted-foreground">Reading the file…</span>}
        </CardContent>
      </Card>
      {check.variables === file && <Problem error={check.error} />}

      {review && (
        <section aria-label="What the file has" className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-sm">
              {count(review.parts.length, 'part')}: {review.counts.new} new, {review.counts.same} the same as yours, {review.counts.conflict} different from yours.
              {!review.has_files && <span className="block text-muted-foreground">The file has no datasheets or KiCad files, so yours stay as they are.</span>}
            </p>
            <Segmented label="Show" value={shown} onChange={setShown} options={FILTERS.map((filter) => ({ ...filter }))} />
          </div>
          {review.counts.conflict > 1 && (
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <span className="text-muted-foreground">For all different parts:</span>
              <Button size="sm" variant="outline" onClick={() => chooseAll('keep')}>
                Keep mine
              </Button>
              <Button size="sm" variant="outline" onClick={() => chooseAll('replace')}>
                Take the file’s
              </Button>
              <Button size="sm" variant="outline" onClick={() => chooseAll('data')}>
                Take only its datasheet data
              </Button>
            </div>
          )}
          <ul className="space-y-3">
            {parts.map((part) => (
              <PartRow key={part.id} part={part} choice={choices[part.id]} onChange={(change) => choose(part.id, change)} />
            ))}
          </ul>
          <div className="sticky bottom-3 z-10 flex flex-wrap items-center justify-between gap-3 rounded-xl border bg-popover p-3 shadow-lg">
            <p className="text-sm" role="status">
              {open.length ? (
                <span className="text-warning">Choose what happens to {count(open.length, 'part')} that differ from yours.</span>
              ) : (
                <>
                  {adding} to add, {changing} to keep or update
                </>
              )}
            </p>
            <BusyButton busy={apply.isPending} disabled={open.length > 0 || adding + changing === 0} onClick={() => apply.mutate()}>
              <GitMergeIcon /> Add the parts
            </BusyButton>
          </div>
        </section>
      )}
    </Page>
  )
}

function PartRow({ part, choice, onChange }: { part: ReviewedPart; choice?: Choice; onChange: (change: Partial<Choice>) => void }) {
  const badge = { new: 'New', same: 'The same', conflict: 'Different' }[part.status]
  const hasStock = part.own_quantity !== null && ['keep', 'replace'].includes(choice?.action ?? '')
  return (
    <li aria-label={part.id} className="space-y-3 rounded-xl border bg-card p-4 text-sm">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="flex flex-wrap items-center gap-2 font-medium wrap-anywhere">
            {part.own_id ? <Link to={partUrl(part.own_id)}>{part.id}</Link> : part.id}
            <Badge variant={part.status === 'conflict' ? 'destructive' : 'secondary'}>{badge}</Badge>
          </p>
          <p className="text-muted-foreground wrap-anywhere">
            {part.description} · {count(part.quantity, 'piece')} in the file
            {part.own_quantity !== null && `, ${part.own_quantity} here`}
          </p>
        </div>
        <NativeSelect aria-label={`What happens to ${part.id}`} value={choice?.action ?? ''} onChange={(event) => onChange({ action: event.target.value as Action })}>
          {!choice?.action && <NativeSelectOption value="">Choose…</NativeSelectOption>}
          {ACTIONS[part.status].map(({ value, label }) => (
            <NativeSelectOption key={value} value={value}>
              {label}
            </NativeSelectOption>
          ))}
        </NativeSelect>
      </div>
      {part.differences.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full text-left">
            <caption className="sr-only">How {part.id} differs</caption>
            <thead className="text-muted-foreground">
              <tr>
                <th className="py-1 pr-4 font-medium">What</th>
                <th className="py-1 pr-4 font-medium">Yours</th>
                <th className="py-1 font-medium">In the file</th>
              </tr>
            </thead>
            <tbody>
              {part.differences.map(({ field, mine, theirs }) => (
                <tr key={field} className="border-t align-top">
                  <td className="py-1 pr-4 text-muted-foreground">{field}</td>
                  <td className="py-1 pr-4 wrap-anywhere">{mine}</td>
                  <td className="py-1 wrap-anywhere">{theirs}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {choice?.action === 'keep' && part.status === 'conflict' && (
        <p className="text-muted-foreground">Your part stays as it is. Only what yours lacks is added, such as a missing datasheet or values.</p>
      )}
      {choice?.action === 'data' && (
        <p className="text-muted-foreground">
          Its datasheet values, companion parts, pin table and power profile become those of the file. Everything else stays yours, the stock too.
        </p>
      )}
      {hasStock && (
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-muted-foreground">Stock:</span>
          <NativeSelect aria-label={`Stock of ${part.id}`} value={choice!.stock} onChange={(event) => onChange({ stock: event.target.value as Stock })}>
            <NativeSelectOption value="add">
              Add them together: {part.own_quantity} + {part.quantity} = {part.own_quantity! + part.quantity}
            </NativeSelectOption>
            <NativeSelectOption value="keep">Keep mine: {part.own_quantity}</NativeSelectOption>
            <NativeSelectOption value="replace">Take the file’s: {part.quantity}</NativeSelectOption>
          </NativeSelect>
        </div>
      )}
    </li>
  )
}
