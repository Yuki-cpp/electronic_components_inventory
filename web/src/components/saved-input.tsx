import { cn } from 'cn'
import { useEffect, useRef, useState, type ComponentProps } from 'react'

import { Input } from '@/components/ui/input'

/** A text that is saved when the field is left or Enter is pressed. It then shows what the app made of it. */
export function SavedInput({ value, onSave, className, ...props }: Omit<ComponentProps<typeof Input>, 'value' | 'onChange'> & { value: string; onSave: (text: string) => Promise<unknown> }) {
  const [text, setText] = useState(value)
  const latest = useRef(value)
  const sent = useRef(value)
  useEffect(() => {
    latest.current = value
    sent.current = value
    setText(value)
  }, [value])
  const save = async () => {
    const wanted = text.trim()
    if (wanted === sent.current) return
    sent.current = wanted
    // What went wrong is shown already. The field goes back to what is saved.
    await onSave(wanted).catch(() => undefined)
    sent.current = latest.current
    setText((now) => (now.trim() === wanted ? latest.current : now))
  }
  return (
    <Input
      {...props}
      autoComplete="off"
      className={cn('pointer-coarse:h-11', className)}
      value={text}
      onChange={(event) => setText(event.target.value)}
      onBlur={() => void save()}
      onKeyDown={(event) => event.key === 'Enter' && void save()}
    />
  )
}
