import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from 'react'

const MINIMUM = 360
/** What the list beside it keeps. */
const LIST_MINIMUM = 480
const KEY_STEP = 32

interface Props {
  /** In pixels, or null for the usual width. */
  width: number | null
  /** Called once a drag ends, so that the list is not drawn again for every pixel. */
  onResize: (width: number | null) => void
  children: ReactNode
}

/** The details beside the list. Drag the edge between them, or use the arrow keys on it, to change the width. */
export function DetailsPane({ width, onResize, children }: Props) {
  const pane = useRef<HTMLElement>(null)
  const drag = useRef<{ x: number; width: number } | null>(null)
  const [dragged, setDragged] = useState<number | null>(null)
  const [size, setSize] = useState({ width: MINIMUM, maximum: MINIMUM })

  const measure = () => ({
    width: pane.current!.offsetWidth,
    maximum: Math.max(MINIMUM, pane.current!.parentElement!.clientWidth - LIST_MINIMUM),
  })
  const limit = (next: number) => Math.round(Math.min(Math.max(next, MINIMUM), measure().maximum))

  useEffect(() => {
    const observer = new ResizeObserver(() => setSize(measure()))
    observer.observe(pane.current!)
    observer.observe(pane.current!.parentElement!)
    return () => observer.disconnect()
  }, [])

  const start = (event: PointerEvent<HTMLDivElement>) => {
    if (event.button !== 0) return
    event.currentTarget.setPointerCapture(event.pointerId)
    drag.current = { x: event.clientX, width: measure().width }
  }
  const move = (event: PointerEvent) => {
    if (drag.current) setDragged(limit(drag.current.width + drag.current.x - event.clientX))
  }
  const stop = () => {
    drag.current = null
    if (dragged !== null) onResize(dragged)
    setDragged(null)
  }
  const onKeyDown = (event: KeyboardEvent) => {
    if (event.ctrlKey || event.altKey || event.metaKey || event.shiftKey) return
    const now = measure()
    const next = {
      ArrowLeft: now.width + KEY_STEP,
      ArrowRight: now.width - KEY_STEP,
      Home: MINIMUM,
      End: now.maximum,
    }[event.key]
    if (next === undefined) return
    // Also keeps the page from going to another part, as the arrow keys do elsewhere.
    event.preventDefault()
    onResize(limit(next))
  }

  return (
    <aside
      ref={pane}
      aria-label="Part details"
      className="sticky top-0 h-svh w-100 shrink-0 border-l bg-background min-[1600px]:w-md"
      // A width chosen in a larger window comes back when the window is large again.
      style={{ width: dragged ?? width ?? undefined, minWidth: MINIMUM, maxWidth: `calc(100% - ${LIST_MINIMUM}px)` }}
    >
      <div
        role="separator"
        tabIndex={0}
        aria-label="Width of the details"
        aria-orientation="vertical"
        aria-valuenow={size.width}
        aria-valuemin={MINIMUM}
        aria-valuemax={size.maximum}
        title="Drag to change the width. Double-click for the usual width."
        className="group absolute inset-y-0 -left-1.5 z-10 grid w-3 cursor-col-resize touch-none place-items-center outline-none select-none pointer-coarse:-left-3 pointer-coarse:w-6"
        onPointerDown={start}
        onPointerMove={move}
        onPointerUp={stop}
        onPointerCancel={stop}
        onDoubleClick={() => onResize(null)}
        onKeyDown={onKeyDown}
      >
        <span className="absolute inset-y-0 w-0.5 bg-primary opacity-0 transition-opacity group-hover:opacity-100 group-focus-visible:opacity-100 group-active:opacity-100 motion-reduce:transition-none" />
        <span className="relative h-10 w-1.5 rounded-full border bg-muted-foreground/40 group-hover:bg-primary group-focus-visible:bg-primary group-active:bg-primary" />
      </div>
      <div className="h-full overflow-y-auto">{children}</div>
    </aside>
  )
}
