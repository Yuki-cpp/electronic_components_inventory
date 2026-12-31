import { cn } from 'cn'
import { useEffect, useState } from 'react'

import { Input } from '@/components/ui/input'
import { readNumber, round } from '@/lib/placement'

/** A length that is saved when the field is left or Enter is pressed. Anything else goes back to what it was. */
export function Millimeters({
  label,
  value,
  low,
  high,
  onSave,
  className,
}: {
  label: string
  value: number
  low: number
  high: number
  onSave: (value: number) => void
  className?: string
}) {
  const [text, setText] = useState(String(round(value)))
  useEffect(() => setText(String(round(value))), [value])
  const number = readNumber(text, low, high)
  const save = () => {
    if (number === null) setText(String(round(value)))
    else if (number !== value) onSave(number)
  }
  return (
    <Input
      aria-label={label}
      inputMode="decimal"
      className={cn('h-8 pointer-coarse:h-11', className)}
      aria-invalid={number === null}
      value={text}
      onChange={(event) => setText(event.target.value)}
      onBlur={save}
      onKeyDown={(event) => event.key === 'Enter' && save()}
    />
  )
}
