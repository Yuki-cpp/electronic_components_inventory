/** The drawing of a symbol whose pins can be chosen, with a label beside each. */
import { cn } from 'cn'
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type RefObject } from 'react'

import Drawing from '@/components/previews/drawing'
import { LABEL_GAP, pinArea, pinFrame, pinTitle, pitchOf, textBox, textsOf, withRoom, type PinPlace, type Side, type SymbolPin } from '@/lib/pins'
import type { DrawingView } from '@/lib/types'

interface Props<Shown extends SymbolPin> {
  /** The name of the part. */
  name: string
  views: DrawingView[]
  pins: Shown[]
  /** What stands beside a pin, or nothing. */
  labelOf: (pin: Shown) => string
  /** The same in full, for the tooltip. */
  fullLabel: (pin: Shown) => string
  /** The numbers of the pins with a warning. */
  toCheck: Set<string>
  unit: number
  selected: string
  onSelect: (pin: string) => void
}

interface TextLengths {
  /** In the order of the texts of the symbol. */
  symbol: number[]
  labels: Record<string, number>
}

/** How long the texts of the drawing came out. That depends on the font, so only the browser knows it. */
function useTextLengths(marks: RefObject<SVGGElement | null>) {
  const [lengths, setLengths] = useState<TextLengths>({ symbol: [], labels: {} })
  const measure = useCallback(() => {
    const svg = marks.current?.ownerSVGElement
    if (!svg) return
    const lengthOf = (text: SVGTextElement) => Math.round(text.getComputedTextLength() * 100) / 100
    const next: TextLengths = {
      symbol: [...svg.querySelectorAll<SVGTextElement>(':scope > text')].map(lengthOf),
      labels: Object.fromEntries([...svg.querySelectorAll<SVGTextElement>('[data-label]')].map((text) => [text.dataset.label!, lengthOf(text)])),
    }
    setLengths((old) => (JSON.stringify(old) === JSON.stringify(next) ? old : next))
  }, [marks])
  // Every change of the plan can change a label. Nothing happens if all lengths are the same.
  useLayoutEffect(measure)
  useEffect(() => {
    // The font can arrive after the drawing, and another look has another font.
    void document.fonts.ready.then(measure)
    document.fonts.addEventListener('loadingdone', measure)
    return () => document.fonts.removeEventListener('loadingdone', measure)
  }, [measure])
  return lengths
}

export function SymbolWithPins<Shown extends SymbolPin>({ name, views, pins, labelOf, fullLabel, toCheck, unit, selected, onSelect }: Props<Shown>) {
  const places = pins.flatMap((pin) => pin.places.filter((place) => place.view === unit))
  const pitch = pitchOf(places)
  const sides = [...new Set(places.map(({ side }) => side))].sort().join(' ')
  // It stays the same while only the plan changes, so that the symbol is not drawn again.
  const view = useMemo(() => withRoom(views[unit], new Set(sides.split(' ') as Side[])), [views, unit, sides])
  const marks = useRef<SVGGElement>(null)
  const lengths = useTextLengths(marks)
  const shapeOf = (pin: Shown, place: PinPlace, key: string) => {
    const labelSize = Math.min(1.6, pitch * 0.75)
    const boxes = textsOf(place, view.texts).map((at) => textBox(view.texts[at], lengths.symbol[at] ?? 0))
    const label = labelOf(pin) ? (lengths.labels[key] ?? 0) : 0
    return { boxes, labelSize, frame: pinFrame(place, boxes, label, labelSize, pitch) }
  }
  const chosen = pins.find(({ number }) => number === selected)
  return (
    <Drawing
      view={view}
      kind="symbol"
      label={`Symbol of ${name}. Its pins are in the list beside it.`}
      isLarge
      behindTexts={
        chosen && (
          <g className={cn('plan-pin', toCheck.has(chosen.number) && 'has-warning')}>
            {chosen.places
              .filter((place) => place.view === unit)
              .map((place, index) => (
                <rect key={index} className="plan-chosen" rx={0.4} {...shapeOf(chosen, place, `${chosen.number} ${index}`).frame} />
              ))}
          </g>
        )
      }
      onTap={(target) => {
        const number = target.closest('[data-pin]')?.getAttribute('data-pin')
        if (number) onSelect(number)
      }}
    >
      <g ref={marks}>
      {pins.flatMap((pin) =>
        pin.places
          .filter((place) => place.view === unit)
          .map((place, index) => {
            const { tip, side } = place
            const isSide = side === 'left' || side === 'right'
            const hasWarning = toCheck.has(pin.number)
            const gap = side === 'left' || side === 'bottom' ? -LABEL_GAP : LABEL_GAP
            const key = `${pin.number} ${index}`
            const label = labelOf(pin)
            const { boxes, frame, labelSize } = shapeOf(pin, place, key)
            return (
              <g key={key} data-pin={pin.number} className={cn('plan-pin', pin.number === selected && 'is-selected', hasWarning && 'has-warning')}>
                <title>{[pinTitle(pin), fullLabel(pin)].filter(Boolean).join(': ')}</title>
                <rect className="plan-area" {...pinArea(place, pitch, boxes)} />
                <rect className="plan-frame" rx={0.4} {...frame} />
                {label && (
                  <>
                    <circle className="plan-dot" cx={tip[0]} cy={tip[1]} r={0.45} />
                    <text
                      className="plan-label"
                      data-label={key}
                      transform={`translate(${tip[0]} ${tip[1]}) rotate(${isSide ? 0 : -90})`}
                      x={gap}
                      y={0.45}
                      fontSize={labelSize}
                      textAnchor={gap < 0 ? 'end' : 'start'}
                    >
                      {label}
                    </text>
                  </>
                )}
              </g>
            )
          }),
      )}
      </g>
    </Drawing>
  )
}
