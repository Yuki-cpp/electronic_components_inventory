/** Tags, favorites and parts whose details need a review: marks that the user gives a part to find it again. */
import { useQuery } from '@tanstack/react-query'
import { cn } from 'cn'
import { FlagIcon, StarIcon, TagIcon, XIcon } from 'lucide-react'
import { useEffect, useId, useState } from 'react'
import { Link } from 'react-router'
import { toast } from 'sonner'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { request } from '@/lib/api'
import { useChange } from '@/lib/queries'
import type { Part } from '@/lib/types'

type Marks = Partial<{ is_favorite: boolean; needs_review: boolean; tags: string[] }>

export const useTags = () =>
  useQuery({ queryKey: ['tags'], queryFn: ({ signal }) => request<{ tags: { tag: string; parts: number }[] }>('tags', { signal }) })

function useMarks(part: Part) {
  return useChange((marks: Marks) => request<{ message: string }>('part/marks', { method: 'PUT', query: { id: part.id }, body: marks }), {
    queue: `marks ${part.id}`,
  })
}

export function FavoriteButton({ part, className }: { part: Part; className?: string }) {
  const change = useMarks(part)
  const isOn = change.isPending ? !!change.variables?.is_favorite : part.is_favorite
  return (
    <Button
      variant="ghost"
      size="icon"
      className={cn('size-8 pointer-coarse:size-10', className)}
      aria-pressed={isOn}
      aria-label={isOn ? 'Favorite. Remove from favorites' : 'Add to favorites'}
      title={isOn ? 'Remove from favorites' : 'Add to favorites'}
      onClick={() => change.mutate({ is_favorite: !isOn })}
    >
      <StarIcon className={cn(isOn && 'fill-warning text-warning')} />
    </Button>
  )
}

/** The review mark and the tags of a part, with a way to change them. */
export function MarksEditor({ part }: { part: Part }) {
  const change = useMarks(part)
  const tags = useTags()
  const [text, setText] = useState('')
  const list = useId()
  // What was sent last, until the part comes back with it. Each change builds on it, so that a quick second change does
  // not undo the first.
  const [sent, setSent] = useState<string[] | null>(null)
  const shown = sent ?? part.tags
  const isPending = change.isPending
  useEffect(() => {
    // Once the part is read again after the last change.
    if (!isPending) setSent(null)
    // Not when the change ends, which is before the part is read again.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [part.tags])
  const save = (next: string[], done?: () => void) => {
    setSent(next)
    change.mutate({ tags: next }, { onSuccess: done, onError: () => setSent(null) })
  }
  const add = () => {
    const tag = text.trim().replace(/\s+/g, ' ')
    if (!tag) return
    setText('')
    if (shown.some((old) => old.toLowerCase() === tag.toLowerCase())) return
    save([...shown, tag], () => void toast.success(`Tagged ${tag}.`))
  }
  return (
    <section aria-label="Tags and review" className="space-y-2">
      <div className="flex flex-wrap items-center gap-1.5">
        {shown.map((tag) => (
          <Badge key={tag} variant="secondary" className="gap-1 pr-1 font-normal">
            <Link to={`/parts?${new URLSearchParams({ tag })}`} className="hover:underline">
              <TagIcon className="mr-1 inline size-3" aria-hidden />
              {tag}
            </Link>
            <button
              type="button"
              aria-label={`Remove the tag ${tag}`}
              className="rounded-sm p-0.5 hover:bg-background/60 pointer-coarse:p-1.5"
              onClick={() => save(shown.filter((old) => old !== tag))}
            >
              <XIcon className="size-3" />
            </button>
          </Badge>
        ))}
        <form
          className="flex items-center gap-1"
          onSubmit={(event) => {
            event.preventDefault()
            add()
          }}
        >
          <Input
            aria-label="New tag"
            placeholder="Add a tag"
            className="h-7 w-32 text-xs pointer-coarse:h-9"
            list={list}
            maxLength={40}
            value={text}
            onChange={(event) => setText(event.target.value)}
          />
          <datalist id={list}>
            {tags.data?.tags.filter(({ tag }) => !shown.includes(tag)).map(({ tag }) => <option key={tag} value={tag} />)}
          </datalist>
        </form>
      </div>
      <Button
        variant={part.needs_review ? 'secondary' : 'ghost'}
        size="sm"
        className={cn('h-7 px-2 text-xs pointer-coarse:h-9', part.needs_review && 'text-warning')}
        aria-pressed={part.needs_review}
        onClick={() => change.mutate({ needs_review: !part.needs_review })}
      >
        <FlagIcon className={cn(part.needs_review && 'fill-warning')} />
        {part.needs_review ? 'Needs a review. Mark as checked' : 'Mark that its details need a review'}
      </Button>
    </section>
  )
}

/** What the list shows of the marks: a star, a flag and the tags. */
export function MarkIcons({ part }: { part: Pick<Part, 'is_favorite' | 'needs_review' | 'tags'> }) {
  if (!part.is_favorite && !part.needs_review && !part.tags.length) return null
  return (
    <span className="inline-flex flex-wrap items-center gap-1 align-middle">
      {part.is_favorite && <StarIcon role="img" aria-label="Favorite" className="size-3.5 fill-warning text-warning" />}
      {part.needs_review && <FlagIcon role="img" aria-label="Needs a review" className="size-3.5 fill-warning text-warning" />}
      {part.tags.map((tag) => (
        <span key={tag} className="rounded bg-muted px-1 text-[11px] leading-4 font-normal text-muted-foreground">
          {tag}
        </span>
      ))}
    </span>
  )
}
