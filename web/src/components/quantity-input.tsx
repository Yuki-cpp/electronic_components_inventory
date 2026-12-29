import { cn } from 'cn'
import { useEffect, useRef, useState, type ComponentProps } from 'react'

import { Input } from '@/components/ui/input'

/** A whole number that is saved when the field is left or Enter is pressed. Anything else goes back to what it was. */
export function QuantityInput({
  value,
  max,
  onSave,
  className,
  ...props
}: Omit<ComponentProps<typeof Input>, 'value' | 'max' | 'onChange'> & {
  value: number
  max: number
  onSave: (value: number) => void
}) {
  const [text, setText] = useState(String(value))
  const sent = useRef(value)
  useEffect(() => {
    sent.current = value
    setText(String(value))
  }, [value])
  const number = Number(text)
  const isValid = Number.isInteger(number) && number >= 1 && number <= max
  const save = () => {
    if (!isValid) setText(String(sent.current))
    else if (number !== sent.current) {
      sent.current = number
      onSave(number)
    }
  }
  return (
    <Input
      {...props}
      type="number"
      min={1}
      max={max}
      step={1}
      className={cn('w-28', className)}
      aria-invalid={!isValid}
      value={text}
      onChange={(event) => setText(event.target.value)}
      onBlur={save}
      onKeyDown={(event) => event.key === 'Enter' && save()}
    />
  )
}
