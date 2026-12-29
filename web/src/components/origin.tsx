import { apiUrl } from '@/lib/api'
import type { Origin, Part } from '@/lib/types'

/** Where in the datasheet something is, with a link to the page, and whether the user still has to check it. */
export function OriginNote({ part, origin }: { part: Part; origin: Origin }) {
  const { agent, source, page, is_checked } = origin
  if (!source && !page && is_checked) return null
  const pageText = page && `page ${page}`
  return (
    <span className="block text-xs wrap-anywhere text-muted-foreground">
      {!is_checked && <span className="text-warning">{agent}, not checked: </span>}
      {source}
      {source && page && ', '}
      {page && part.has_datasheet ? (
        <a
          href={`${apiUrl('part/datasheet', { id: part.id })}#page=${page}`}
          target="_blank"
          rel="noopener noreferrer"
          className="underline underline-offset-4 hover:text-foreground"
        >
          {pageText}
        </a>
      ) : (
        pageText
      )}
    </span>
  )
}
