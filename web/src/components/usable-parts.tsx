/** Choosing the part of the inventory that a calculator starts from. */
import { ChevronsUpDownIcon, XIcon } from 'lucide-react'
import { useId, useState } from 'react'

import { StockNumber } from '@/components/common'
import { ValueAndSpecs } from '@/components/part-marks'
import { Button } from '@/components/ui/button'
import { Command, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from '@/components/ui/command'
import { Field, FieldLabel } from '@/components/ui/field'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import type { UsablePart } from '@/lib/types'

interface Props {
  label: string
  parts: UsablePart[]
  chosen?: UsablePart
  /** Whether everything the calculator needs is filled in for a part. Those come first. */
  isReady: (part: UsablePart) => boolean
  onChoose: (part?: UsablePart) => void
}

export function UsablePartPicker({ label, parts, chosen, isReady, onChoose }: Props) {
  const id = useId()
  const [isOpen, setIsOpen] = useState(false)
  const groups = [
    { title: 'With datasheet values', parts: parts.filter(isReady) },
    { title: 'Nothing filled in yet', parts: parts.filter((part) => !isReady(part)) },
  ].filter((group) => group.parts.length)
  return (
    <Field className="gap-2">
      <FieldLabel htmlFor={id}>{label}</FieldLabel>
      <div className="flex gap-1">
        <Popover open={isOpen} onOpenChange={setIsOpen}>
          <PopoverTrigger asChild>
            <Button id={id} variant="outline" className="min-w-0 flex-1 justify-between font-normal pointer-coarse:h-11">
              <span className={chosen ? 'truncate' : 'truncate text-muted-foreground'}>{chosen?.part.id ?? 'Choose from your parts'}</span>
              <ChevronsUpDownIcon className="text-muted-foreground" />
            </Button>
          </PopoverTrigger>
          <PopoverContent align="start" className="w-[min(24rem,calc(100vw-2rem))] p-0">
            <Command label={label}>
              <CommandInput placeholder="Part number, value or description" />
              <CommandList>
                <CommandEmpty>No such part in your inventory.</CommandEmpty>
                {groups.map((group) => (
                  <CommandGroup key={group.title} heading={group.title}>
                    {group.parts.map((one) => (
                      <CommandItem
                        key={one.part.id}
                        value={one.part.id}
                        keywords={[one.part.description, ...one.part.specs.map(([, text]) => text)]}
                        className="justify-between gap-3 pointer-coarse:py-2.5"
                        onSelect={() => {
                          setIsOpen(false)
                          onChoose(one)
                        }}
                      >
                        <span className="min-w-0">
                          <span className="block truncate">{one.part.id}</span>
                          <span className="block truncate text-xs text-muted-foreground">
                            <ValueAndSpecs part={one.part} />
                          </span>
                        </span>
                        <StockNumber quantity={one.part.quantity} isLow={one.part.is_low} minimum={one.part.minimum_quantity} />
                      </CommandItem>
                    ))}
                  </CommandGroup>
                ))}
              </CommandList>
            </Command>
          </PopoverContent>
        </Popover>
        {chosen && (
          <Button variant="ghost" size="icon" className="pointer-coarse:size-11" aria-label={`Do not use ${chosen.part.id}`} onClick={() => onChoose()}>
            <XIcon />
          </Button>
        )}
      </div>
    </Field>
  )
}
