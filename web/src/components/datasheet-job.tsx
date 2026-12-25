import { useQueryClient } from '@tanstack/react-query'
import { CircleAlertIcon, CircleCheckIcon, XIcon } from 'lucide-react'
import { useEffect, useRef } from 'react'

import { Spinner } from '@/components/common'
import { Button } from '@/components/ui/button'
import { request } from '@/lib/api'
import { refreshData, useApp, useChange } from '@/lib/queries'
import { count } from '@/lib/text'

/** Tells how the datasheet downloads are going, on every page, until the result was read. */
export function DatasheetJobStatus() {
  const { datasheet_job: job } = useApp()
  const dismiss = useChange(() => request('datasheets/seen', { method: 'POST', body: {} }))
  // The downloads change parts without a click, so what is on the screen has to follow them.
  const client = useQueryClient()
  const progress = `${job.running} ${job.saved.length}`
  const shown = useRef(progress)
  useEffect(() => {
    if (shown.current === progress) return
    shown.current = progress
    void refreshData(client)
  }, [client, progress])
  if (!job.running && (job.seen || !job.total)) return null
  const done = job.saved.length + job.failed.length
  return (
    <div role="status" className="flex items-start gap-3 border-b bg-muted/50 px-4 py-3 text-sm md:px-6">
      {job.running ? (
        <Spinner className="mt-0.5" />
      ) : job.failed.length ? (
        <CircleAlertIcon className="mt-0.5 size-4 shrink-0 text-warning" />
      ) : (
        <CircleCheckIcon className="mt-0.5 size-4 shrink-0 text-success" />
      )}
      <div className="min-w-0 flex-1">
        <p>
          {job.running
            ? `Downloading datasheets: ${done} of ${job.total} done. You can keep using the app.`
            : `${count(job.saved.length, 'datasheet')} saved${job.failed.length ? `, ${job.failed.length} not found` : ''}.`}
        </p>
        {!job.running && job.failed.length > 0 && (
          <ul className="mt-1 max-h-40 overflow-y-auto text-muted-foreground">
            {job.failed.map((failure) => (
              <li key={failure.id} className="wrap-anywhere">
                <b className="font-medium text-foreground">{failure.id}</b>: {failure.error}
              </li>
            ))}
          </ul>
        )}
      </div>
      {!job.running && (
        <Button size="icon" variant="ghost" className="size-7" aria-label="Close" onClick={() => dismiss.mutate()}>
          <XIcon />
        </Button>
      )}
    </div>
  )
}
