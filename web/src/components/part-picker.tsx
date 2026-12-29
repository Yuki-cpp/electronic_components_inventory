import { PlusIcon } from 'lucide-react'
import { useState } from 'react'

import { Spinner, StockNumber } from '@/components/common'
import { ValueAndSpecs } from '@/components/part-marks'
import { Button } from '@/components/ui/button'
import { Command, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from '@/components/ui/command'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { useDebounced } from '@/lib/hooks'
import { usePartList } from '@/lib/queries'
import type { Part } from '@/lib/types'

const SHOWN = 50

/** Finds a part of the inventory, like the search of the parts list. Before typing, it offers parts like the given one. */
export function PartPicker({ label, like, without, onChoose }: { label: string; like?: Part; without: string[]; onChoose: (id: string) => void }) {
  const [isOpen, setIsOpen] = useState(false)
  return (
    <Popover open={isOpen} onOpenChange={setIsOpen}>
      <PopoverTrigger asChild>
        <Button className="pointer-coarse:h-11">
          <PlusIcon /> {label}
        </Button>
      </PopoverTrigger>
      <PopoverContent align="end" className="w-[min(26rem,calc(100vw-2rem))] p-0">
        <Choices
          like={like}
          without={without}
          onChoose={(id) => {
            setIsOpen(false)
            onChoose(id)
          }}
        />
      </PopoverContent>
    </Popover>
  )
}

function Choices({ like, without, onChoose }: { like?: Part; without: string[]; onChoose: (id: string) => void }) {
  const [text, setText] = useState('')
  const [marked, setMarked] = useState('')
  const q = useDebounced(text.trim())
  const query: Record<string, string> = q ? { q } : like ? { component_type: like.component_type } : {}
  const { data, isPending, isFetching } = usePartList(query)
  const parts = data?.parts.filter(({ id }) => !without.includes(id)).slice(0, SHOWN) ?? []
  // New results take the mark along, so that Enter always chooses something.
  const value = parts.some(({ id }) => id === marked) ? marked : (parts[0]?.id ?? '')
  return (
    <Command shouldFilter={false} label="Find a part" value={value} onValueChange={setMarked}>
      <CommandInput placeholder="Part number, value such as 100nF, location…" value={text} onValueChange={setText} />
      <CommandList aria-busy={isFetching}>
        {isPending ? (
          <div className="grid place-items-center py-6">
            <Spinner />
          </div>
        ) : (
          <CommandEmpty>No other parts found.</CommandEmpty>
        )}
        {parts.length > 0 && (
          <CommandGroup heading={!q && like ? 'Of the same type' : undefined}>
            {parts.map((part) => (
              <CommandItem key={part.id} value={part.id} onSelect={() => onChoose(part.id)} className="justify-between gap-3 pointer-coarse:py-2.5">
                <span className="min-w-0">
                  <span className="block truncate">
                    <ValueAndSpecs part={part} />
                  </span>
                  <span className="block truncate text-xs text-muted-foreground">{part.id}</span>
                </span>
                <StockNumber quantity={part.quantity} isLow={part.is_low} minimum={part.minimum_quantity} />
              </CommandItem>
            ))}
          </CommandGroup>
        )}
      </CommandList>
    </Command>
  )
}
