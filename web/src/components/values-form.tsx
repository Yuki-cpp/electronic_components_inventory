/** What a part or a project gives or needs, by its datasheet, in a dialog. */
import { useState } from 'react'
import { toast } from 'sonner'

import { BusyButton, Problem } from '@/components/common'
import { LabeledField } from '@/components/part-fields'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { FieldDescription } from '@/components/ui/field'
import { Input } from '@/components/ui/input'
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select'
import { request } from '@/lib/api'
import { mergeUses } from '@/lib/feature-guide'
import { useChange } from '@/lib/queries'
import { joinNames } from '@/lib/text'
import type { DatasheetValue, Part, PartData, PartKind, ValueUse } from '@/lib/types'

type Saved = Pick<DatasheetValue, 'name' | 'text' | 'input'>

export function PartValuesForm({ part, data, onClose }: {
  part: Pick<Part, 'id' | 'component_type'>
  data: Pick<PartData, 'kind' | 'kinds' | 'values' | 'suggested'>
  onClose: () => void
}) {
  const isLed = part.component_type === 'LEDs'
  return (
    <ValuesForm
      title={`Datasheet values of ${part.id}`}
      text="Every field is optional. Below each, you see what it means and which features need it. Give the unit, such as 20 mA."
      hint="These values are a guess from the description. Check them before you save."
      path="part/values"
      query={{ id: part.id }}
      kind={data.kind || 'chip'}
      kinds={data.kinds.filter(({ key }) => (key === 'led') === isLed)}
      saved={data.values}
      suggested={data.suggested}
      onClose={onClose}
    />
  )
}

export function ValuesForm({ title, text, hint, path, query, kind: first, kinds, none, saved, suggested, onClose }: {
  title: string
  text: string
  /** Shown with the suggested values. */
  hint: string
  path: string
  query?: Record<string, string>
  kind: string
  kinds: PartKind[]
  /** What it is without any values, if that can be chosen. */
  none?: string
  saved: Saved[]
  /** Filled in until something is saved. */
  suggested: Record<string, string>
  onClose: () => void
}) {
  const [kind, setKind] = useState(first)
  const [values, setValues] = useState<Record<string, string>>(() => {
    const choices = new Set(kinds.flatMap(({ fields }) => fields.filter((field) => field.choices.length).map(({ name }) => name)))
    return { ...suggested, ...Object.fromEntries(saved.map(({ name, text, input }) => [name, choices.has(name) ? input : text])) }
  })
  const save = useChange(
    () => request<{ message: string }>(path, { method: 'PUT', query, body: { kind, values } }),
    {
      quiet: true,
      onSuccess: ({ message }) => {
        toast.success(message)
        onClose()
      },
    },
  )
  const chosen = kinds.find(({ key }) => key === kind)
  return (
    <Dialog open onOpenChange={(isOpen) => !isOpen && onClose()}>
      <DialogContent className="max-h-[90svh] overflow-y-auto sm:max-w-xl" onInteractOutside={(event) => event.preventDefault()}>
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>{text}</DialogDescription>
        </DialogHeader>
        <form
          className="space-y-5"
          onSubmit={(event) => {
            event.preventDefault()
            save.mutate()
          }}
        >
          <Problem error={save.error} />
          {!saved.length && Object.keys(suggested).length > 0 && (
            <p className="rounded-lg border border-warning/40 bg-warning/10 px-3 py-2 text-sm">{hint}</p>
          )}
          {(kinds.length > 1 || none) && (
            <LabeledField label={none ? 'What it is' : 'Kind of part'}>
              {(id) => (
                <NativeSelect id={id} value={kind} onChange={(event) => setKind(event.target.value)}>
                  {none && <NativeSelectOption value="">{none}</NativeSelectOption>}
                  {kinds.map(({ key, label }) => (
                    <NativeSelectOption key={key} value={key}>
                      {label}
                    </NativeSelectOption>
                  ))}
                </NativeSelect>
              )}
            </LabeledField>
          )}
          {chosen?.note && <p className="rounded-lg border bg-muted/40 px-3 py-2 text-sm">{chosen.note}</p>}
          <div className="grid items-start gap-x-5 gap-y-6 sm:grid-cols-2">
            {chosen?.fields.map(({ name, label, example, hint, choices, meaning, uses }) => (
              <LabeledField key={name} label={label}>
                {(id) => (
                  <>
                    {choices.length ? (
                      <NativeSelect id={id} value={values[name] ?? ''} onChange={(event) => setValues({ ...values, [name]: event.target.value })}>
                        <NativeSelectOption value="">Not filled in</NativeSelectOption>
                        {choices.map((choice) => (
                          <NativeSelectOption key={choice.value} value={choice.value}>
                            {choice.label}
                          </NativeSelectOption>
                        ))}
                      </NativeSelect>
                    ) : (
                      <Input
                        id={id}
                        autoComplete="off"
                        placeholder={`e.g. ${example}`}
                        value={values[name] ?? ''}
                        onChange={(event) => setValues({ ...values, [name]: event.target.value })}
                      />
                    )}
                    {(meaning || hint) && <FieldDescription className="text-xs">{[meaning, hint].filter(Boolean).join(' ')}</FieldDescription>}
                    {!!uses?.length && <Uses uses={uses} />}
                  </>
                )}
              </LabeledField>
            ))}
          </div>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose}>
              Cancel
            </Button>
            <BusyButton type="submit" busy={save.isPending}>
              Save
            </BusyButton>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

/** Which features use a value. Those that cannot do without it stand out. */
const Uses = ({ uses }: { uses: ValueUse[] }) => (
  <ul aria-label="Used by" className="space-y-0.5 text-xs text-muted-foreground">
    {mergeUses(uses).map(({ titles, text, isRequired }) => (
      <li key={`${isRequired} ${text}`}>
        <b className={isRequired ? 'font-semibold text-primary' : 'font-medium text-foreground'}>
          {isRequired ? 'Needed for' : 'Helps'} {joinNames(titles.map((title) => title.toLowerCase().replace(/^rc /, 'RC ')))}
        </b>
        : {text}
      </li>
    ))}
  </ul>
)
