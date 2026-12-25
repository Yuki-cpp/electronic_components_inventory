/** A symbol or footprint. The app sends only paths and texts, and React writes them as such. */
import { cn } from 'cn'
import { MinusIcon, PlusIcon, ScanIcon } from 'lucide-react'
import { memo, useEffect, useRef, useState, type PointerEvent } from 'react'

import { Button } from '@/components/ui/button'
import type { DrawingText, DrawingView } from '@/lib/types'
import './drawing.css'

type Box = [number, number, number, number]

// How large letters are drawn for KiCad's text size, which only counts the height of capitals.
const LETTER_SIZE = 1.35
const DROP = { top: 1, middle: 0.5, bottom: 0 }
const MOST_ZOOM = 40

/** Makes the picture larger (factor below 1) or smaller around a point. */
export function zoom(box: Box, whole: Box, factor: number, [x, y]: [number, number]): Box {
  const scale = Math.min(Math.max(factor, whole[2] / MOST_ZOOM / box[2]), (whole[2] * 1.5) / box[2])
  return [x - (x - box[0]) * scale, y - (y - box[1]) * scale, box[2] * scale, box[3] * scale]
}

const Text = ({ text }: { text: DrawingText }) => (
  <text
    className={text.style}
    transform={`translate(${text.x} ${text.y}) rotate(${text.angle})`}
    y={DROP[text.baseline] * text.size}
    fontSize={text.size * LETTER_SIZE}
    textAnchor={text.anchor}
  >
    {text.runs.map(([run, hasBar], index) => (
      <tspan key={index} textDecoration={hasBar ? 'overline' : undefined}>
        {run}
      </tspan>
    ))}
  </text>
)

// Moving the picture only changes its frame, so its content is not made again.
const Content = memo(({ view }: { view: DrawingView }) => (
  <>
    {view.shapes.map((shape, index) => (
      <path key={index} className={`${shape.style} fill-with-${shape.fill}`} d={shape.d} strokeWidth={shape.width} />
    ))}
    {view.texts.map((text, index) => (
      <Text key={index} text={text} />
    ))}
  </>
))

interface Props {
  view: DrawingView
  kind: 'symbol' | 'footprint'
  label: string
}

export default function Drawing({ isLarge = false, ...props }: Props & { isLarge?: boolean }) {
  return isLarge ? <MovableDrawing {...props} /> : <Picture {...props} box={props.view.box} />
}

function Picture({ view, kind, label, box, ...others }: Props & { box: Box } & React.ComponentProps<'svg'>) {
  return (
    <svg {...others} role="img" aria-label={label} viewBox={box.join(' ')} className={cn('drawing size-full', kind, others.className)}>
      <Content view={view} />
    </svg>
  )
}

/** Can be moved by dragging, and made larger with the wheel, two fingers or the buttons. */
function MovableDrawing(props: Props) {
  const whole = props.view.box
  const [box, setBox] = useState(whole)
  const svg = useRef<SVGSVGElement>(null)
  const pointers = useRef(new Map<number, [number, number]>())

  const toDrawing = (x: number, y: number): [number, number] => {
    const place = new DOMPoint(x, y).matrixTransform(svg.current!.getScreenCTM()!.inverse())
    return [place.x, place.y]
  }
  const zoomBy = (factor: number) => setBox((old) => zoom(old, whole, factor, [old[0] + old[2] / 2, old[1] + old[3] / 2]))

  useEffect(() => {
    const element = svg.current!
    // React listens to the wheel in a way that cannot keep the page from scrolling.
    const onWheel = (event: WheelEvent) => {
      event.preventDefault()
      const place = toDrawing(event.clientX, event.clientY)
      setBox((old) => zoom(old, whole, Math.exp(Math.sign(event.deltaY) * Math.min(Math.abs(event.deltaY), 100) * 0.002), place))
    }
    element.addEventListener('wheel', onWheel, { passive: false })
    return () => element.removeEventListener('wheel', onWheel)
  }, [whole])

  const move = (event: PointerEvent) => {
    const known = pointers.current
    const before = known.get(event.pointerId)
    if (!before) return
    const others = [...known].filter(([id]) => id !== event.pointerId).map(([, place]) => place)
    const now: [number, number] = [event.clientX, event.clientY]
    known.set(event.pointerId, now)
    if (others.length) {
      const [other] = others
      const spread = (place: [number, number]) => Math.hypot(place[0] - other[0], place[1] - other[1]) || 1
      const middle = toDrawing((now[0] + other[0]) / 2, (now[1] + other[1]) / 2)
      setBox((old) => zoom(old, whole, spread(before) / spread(now), middle))
    } else {
      const from = toDrawing(...before)
      const to = toDrawing(...now)
      setBox((old) => [old[0] + from[0] - to[0], old[1] + from[1] - to[1], old[2], old[3]])
    }
  }
  const release = (event: PointerEvent) => void pointers.current.delete(event.pointerId)

  return (
    <div className="relative size-full">
      <Picture
        {...props}
        ref={svg}
        box={box}
        className="cursor-grab touch-none active:cursor-grabbing"
        onPointerDown={(event) => {
          event.currentTarget.setPointerCapture(event.pointerId)
          pointers.current.set(event.pointerId, [event.clientX, event.clientY])
        }}
        onPointerMove={move}
        onPointerUp={release}
        onPointerCancel={release}
      />
      <div className="absolute right-2 bottom-2 flex gap-1">
        <Button variant="outline" size="icon" aria-label="Zoom out" onClick={() => zoomBy(1.4)}>
          <MinusIcon />
        </Button>
        <Button variant="outline" size="icon" aria-label="Zoom in" onClick={() => zoomBy(1 / 1.4)}>
          <PlusIcon />
        </Button>
        <Button variant="outline" size="icon" aria-label="Show all of it" onClick={() => setBox(whole)}>
          <ScanIcon />
        </Button>
      </div>
    </div>
  )
}
