/** Small pieces that several pages use. */
import { CircleAlertIcon, ExternalLinkIcon, Loader2Icon, type LucideIcon } from 'lucide-react'
import { cn } from 'cn'
import { useEffect, useRef, type ComponentProps, type ReactNode } from 'react'

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { errorMessages } from '@/lib/api'
import { useTitle } from '@/lib/hooks'
import { safeUrl } from '@/lib/text'

export function Page({ className, wide, ...props }: ComponentProps<'div'> & { wide?: boolean }) {
  return (
    <div
      className={cn('mx-auto flex w-full flex-col gap-6 p-4 md:p-6', wide ? 'max-w-none' : 'max-w-6xl', className)}
      {...props}
    />
  )
}

export function PageHeader({ title, text, children }: { title: string; text?: ReactNode; children?: ReactNode }) {
  useTitle(title)
  return (
    <header className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
      <div className="min-w-0 flex-1 basis-72 space-y-1">
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        {text && <p className="max-w-3xl text-sm text-muted-foreground">{text}</p>}
      </div>
      {children && <div className="flex flex-wrap items-center gap-2">{children}</div>}
    </header>
  )
}

export function Spinner({ className, label = 'Loading' }: { className?: string; label?: string }) {
  return <Loader2Icon role="img" aria-label={label} className={cn('size-4 animate-spin', className)} />
}

export function Loading({ children }: { children: ReactNode }) {
  return (
    <p role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
      <Spinner /> {children}
    </p>
  )
}

export function LoadingRows({ rows = 6, label = 'Loading' }: { rows?: number; label?: string }) {
  return (
    <div role="status" aria-label={label} className="space-y-2">
      {Array.from({ length: rows }, (_, index) => (
        <Skeleton key={index} className="h-11 w-full" />
      ))}
    </div>
  )
}

export function Problem({
  error,
  title = 'Please review the following and try again.',
  children,
}: {
  error: unknown
  title?: string
  children?: ReactNode
}) {
  if (!error) return null
  const messages = Array.isArray(error) ? (error as string[]) : errorMessages(error)
  if (!messages.length) return null
  return (
    <Alert variant="destructive">
      <CircleAlertIcon />
      {messages.length > 1 && <AlertTitle>{title}</AlertTitle>}
      <AlertDescription>
        {messages.length > 1 ? (
          <ul className="list-disc pl-4">
            {messages.map((message) => (
              <li key={message}>{message}</li>
            ))}
          </ul>
        ) : (
          <p>{messages[0]}</p>
        )}
        {children}
      </AlertDescription>
    </Alert>
  )
}

export function Empty({ icon: Icon, title, children }: { icon: LucideIcon; title: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-2 rounded-lg border border-dashed px-6 py-16 text-center">
      <span className="mb-2 rounded-lg bg-muted p-3">
        <Icon className="size-5 text-muted-foreground" />
      </span>
      <h2 className="font-medium">{title}</h2>
      <div className="max-w-md text-sm text-muted-foreground">{children}</div>
    </div>
  )
}

export function BusyButton({
  busy,
  children,
  disabled,
  ...props
}: ComponentProps<typeof Button> & { busy: boolean }) {
  return (
    <Button type="button" {...props} disabled={busy || disabled} aria-busy={busy}>
      {busy && <Spinner label="Working" />}
      {children}
    </Button>
  )
}

/** A link to another website. Without a safe address it is only text. */
export function OutLink({ href, children, className }: { href?: string | null; children: ReactNode; className?: string }) {
  const url = safeUrl(href)
  if (!url) return <span className={className}>{children}</span>
  return (
    <a
      href={url}
      target="_blank"
      rel="noopener noreferrer"
      className={cn('inline-flex items-center gap-1 underline-offset-4 hover:underline', className)}
    >
      {children}
      <ExternalLinkIcon className="size-3 shrink-0" aria-hidden />
    </a>
  )
}

/** A row of choices of which one is on. */
export function Segmented<Value extends string>({
  label,
  value,
  options,
  onChange,
}: {
  label: string
  value: Value
  options: { value: Value; label: ReactNode }[]
  onChange: (value: Value) => void
}) {
  const group = useRef<HTMLDivElement>(null)
  useEffect(() => {
    // On a phone, the chosen one can be outside of what is visible.
    const chosen = group.current?.querySelector('[aria-pressed=true]')?.getBoundingClientRect()
    const box = group.current?.getBoundingClientRect()
    if (!chosen || !box) return
    if (chosen.right > box.right) group.current!.scrollLeft += chosen.right - box.right + 4
    else if (chosen.left < box.left) group.current!.scrollLeft -= box.left - chosen.left + 4
  }, [value])
  return (
    <div ref={group} role="group" aria-label={label} className="flex max-w-full overflow-x-auto rounded-lg bg-muted p-1">
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          aria-pressed={option.value === value}
          onClick={() => onChange(option.value)}
          className="h-7 rounded-md px-3 text-sm font-medium whitespace-nowrap text-muted-foreground outline-none hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50 aria-pressed:bg-background aria-pressed:text-foreground aria-pressed:shadow-sm pointer-coarse:h-9 dark:aria-pressed:bg-input/50"
        >
          {option.label}
        </button>
      ))}
    </div>
  )
}

export function ConfirmDialog({
  open,
  title,
  text,
  action,
  cancel = 'Cancel',
  busy = false,
  onConfirm,
  onClose,
}: {
  open: boolean
  title: string
  text: ReactNode
  action: string
  cancel?: string
  busy?: boolean
  onConfirm: () => void
  onClose: () => void
}) {
  return (
    <AlertDialog open={open} onOpenChange={(isOpen) => !isOpen && onClose()}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle className="wrap-anywhere">{title}</AlertDialogTitle>
          <AlertDialogDescription>{text}</AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>{cancel}</AlertDialogCancel>
          <BusyButton variant="destructive" busy={busy} onClick={onConfirm}>
            {action}
          </BusyButton>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}

/** The stock. Below the minimum it also says how many there should be. */
export function StockNumber({ quantity, isLow, minimum }: { quantity: number; isLow: boolean; minimum: number | null }) {
  const text = quantity.toLocaleString('en-US')
  const isEmpty = quantity === 0
  if (!isEmpty && !isLow) {
    return (
      <span className="tabular-nums" title={minimum ? `Minimum ${minimum}` : undefined}>
        {text}
      </span>
    )
  }
  return (
    <span
      className={cn(
        'inline-block rounded-full px-2.5 text-[0.9em] leading-6 font-semibold whitespace-nowrap tabular-nums',
        isEmpty ? 'bg-destructive/13 text-destructive' : 'bg-warning/16 text-warning',
      )}
    >
      {text}
      {isLow && minimum && ` of ${minimum.toLocaleString('en-US')}`}
      {isLow && <span className="sr-only"> (running low)</span>}
    </span>
  )
}
