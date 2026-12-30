/** Adds a part and what goes with it to a project, from a calculator or the page of a part. */
import { FolderPlusIcon } from 'lucide-react'
import { useId, useState } from 'react'
import { Link } from 'react-router'

import { BusyButton, Problem, Spinner } from '@/components/common'
import { CompanionOffer, useAddParts, type Offer } from '@/components/companion-offer'
import { LabeledField } from '@/components/part-fields'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { useProjects } from '@/lib/queries'

export interface ProjectPart {
  component_id?: string
  part_number?: string
  description?: string
  note?: string
  quantity: number
}

/** withOffer: also offer what the parts need around them. A calculator adds exactly that already. */
export function AddToProject({ main, parts, withOffer }: { main?: ProjectPart; parts: ProjectPart[]; withOffer?: boolean }) {
  const [isOpen, setIsOpen] = useState(false)
  const [offer, setOffer] = useState<Offer | null>(null)
  return (
    <>
      <Popover open={isOpen} onOpenChange={setIsOpen}>
        <PopoverTrigger asChild>
          <Button variant="outline" size="sm" className="pointer-coarse:h-10" disabled={!parts.length}>
            <FolderPlusIcon /> Add to a project
          </Button>
        </PopoverTrigger>
        <PopoverContent align="end" className="w-72">
          <Choice
            main={main}
            parts={parts}
            onDone={(found) => {
              setIsOpen(false)
              if (withOffer) setOffer(found)
            }}
          />
        </PopoverContent>
      </Popover>
      {offer && <CompanionOffer offer={offer} onClose={() => setOffer(null)} />}
    </>
  )
}

function Choice({ main, parts, onDone }: { main?: ProjectPart; parts: ProjectPart[]; onDone: (offer: Offer | null) => void }) {
  const mainId = useId()
  const { data, error } = useProjects()
  const [chosen, setChosen] = useState('')
  const [withMain, setWithMain] = useState(true)
  const project = chosen || String(data?.projects[0]?.id ?? '')
  const add = useAddParts({ canOpen: true, onDone })
  if (error) return <Problem error={error} />
  if (!data) return <Spinner />
  if (!data.projects.length) {
    return (
      <p className="text-sm">
        You have no projects yet.{' '}
        <Link to="/projects" className="font-medium underline underline-offset-4">
          Make one
        </Link>
      </p>
    )
  }
  return (
    <form
      className="space-y-4"
      onSubmit={(event) => {
        event.preventDefault()
        add.mutate({ project, parts: main && withMain ? [main, ...parts] : parts })
      }}
    >
      <LabeledField label="Project">
        {(id) => (
          <NativeSelect id={id} value={project} onChange={(event) => setChosen(event.target.value)}>
            {data.projects.map(({ id: number, name }) => (
              <NativeSelectOption key={number} value={number}>
                {name}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        )}
      </LabeledField>
      {main && (
        <div className="flex items-start gap-2 text-sm">
          <Checkbox id={mainId} checked={withMain} onCheckedChange={(checked) => setWithMain(checked === true)} />
          <label htmlFor={mainId} className="wrap-anywhere">
            Also add {main.component_id}. Untick this if the project has it already.
          </label>
        </div>
      )}
      <BusyButton type="submit" busy={add.isPending} className="w-full">
        Add
      </BusyButton>
    </form>
  )
}
