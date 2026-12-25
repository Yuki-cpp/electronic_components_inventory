import { cn } from 'cn'
import { ChevronsUpDownIcon } from 'lucide-react'
import { useId, useRef, useState, type ComponentProps } from 'react'

import { Input } from '@/components/ui/input'
import { Popover, PopoverAnchor, PopoverContent } from '@/components/ui/popover'

const SHOWN = 100

/** A text field that offers the values already in use. Anything else can be typed too. */
export function Combobox({
  value,
  onChange,
  options,
  className,
  onKeyDown,
  ...props
}: Omit<ComponentProps<'input'>, 'value' | 'onChange'> & {
  value: string
  onChange: (value: string) => void
  options: string[]
}) {
  const [isOpen, setIsOpen] = useState(false)
  // Until something is typed, the whole list is shown and not only what matches the present value.
  const [isTyping, setIsTyping] = useState(false)
  const [active, setActive] = useState(-1)
  const listId = useId()
  const box = useRef<HTMLDivElement>(null)

  const words = isTyping ? value.toLowerCase().split(/\s+/).filter(Boolean) : []
  const matches = options.filter((option) => words.every((word) => option.toLowerCase().includes(word))).slice(0, SHOWN)
  const isShown = isOpen && matches.length > 0

  const close = () => {
    setIsOpen(false)
    setIsTyping(false)
    setActive(-1)
  }
  const choose = (option: string) => {
    onChange(option)
    close()
  }
  const move = (index: number) => {
    setIsOpen(true)
    setActive(index)
    document.getElementById(`${listId}-${index}`)?.scrollIntoView({ block: 'nearest' })
  }

  return (
    <Popover open={isShown} onOpenChange={(open) => !open && close()}>
      <PopoverAnchor asChild>
        <div ref={box} className={cn('relative w-full', className)}>
          <Input
            {...props}
            role="combobox"
            autoComplete="off"
            aria-expanded={isShown}
            aria-controls={isShown ? listId : undefined}
            aria-autocomplete="list"
            aria-activedescendant={isShown && active >= 0 ? `${listId}-${active}` : undefined}
            className="pr-9"
            value={value}
            onClick={() => setIsOpen(true)}
            onChange={(event) => {
              onChange(event.target.value)
              setIsTyping(true)
              setIsOpen(true)
              setActive(-1)
            }}
            onBlur={close}
            onKeyDown={(event) => {
              if (event.key === 'ArrowDown' && matches.length) {
                event.preventDefault()
                move(isShown ? Math.min(active + 1, matches.length - 1) : 0)
              } else if (event.key === 'ArrowUp' && isShown) {
                event.preventDefault()
                move(Math.max(active - 1, 0))
              } else if (event.key === 'Enter' && isShown && active >= 0) {
                event.preventDefault()
                choose(matches[active])
              } else if (event.key === 'Escape' && isShown) {
                // Closes only the list, not the panel or dialog around it.
                event.preventDefault()
                event.stopPropagation()
                close()
              } else {
                onKeyDown?.(event)
              }
            }}
          />
          <ChevronsUpDownIcon className="pointer-events-none absolute top-1/2 right-3 size-4 -translate-y-1/2 opacity-50" />
        </div>
      </PopoverAnchor>
      <PopoverContent
        align="start"
        className="max-h-72 w-(--radix-popover-trigger-width) min-w-48 overflow-y-auto p-1"
        onOpenAutoFocus={(event) => event.preventDefault()}
        onCloseAutoFocus={(event) => event.preventDefault()}
        onInteractOutside={(event) => box.current?.contains(event.target as Node) && event.preventDefault()}
        // Keeps the text field focused, so that a click on a value is not lost to its blur.
        onMouseDown={(event) => event.preventDefault()}
      >
        <ul role="listbox" id={listId} aria-label={props['aria-label'] ?? 'Values in use'}>
          {matches.map((option, index) => (
            <li
              key={option}
              id={`${listId}-${index}`}
              role="option"
              aria-selected={index === active}
              onClick={() => choose(option)}
              onMouseMove={() => setActive(index)}
              className="cursor-pointer rounded-sm px-2 py-1.5 text-sm wrap-anywhere aria-selected:bg-accent pointer-coarse:py-2.5"
            >
              {option}
            </li>
          ))}
        </ul>
      </PopoverContent>
    </Popover>
  )
}
