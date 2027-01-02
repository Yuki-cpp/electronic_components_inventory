/** The pin table of a part: every pin of its package as the datasheet lists it, also without a KiCad symbol. */
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeftIcon, BotIcon, CheckIcon, PlusIcon, SaveIcon, Trash2Icon, WandSparklesIcon } from 'lucide-react'
import { useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { toast } from 'sonner'

import { BusyButton, LoadingRows, Page, PageHeader, Problem } from '@/components/common'
import { LeaveGuard } from '@/components/leave-guard'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select'
import { request } from '@/lib/api'
import type { PinTable, TablePin } from '@/lib/pins'
import { useChange } from '@/lib/queries'
import { count, detailsUrl, joinNames } from '@/lib/text'

/** A row as it is typed, with its functions as one text. */
interface Row {
  key: number
  pin: string
  name: string
  type: string
  functions: string
  structure: string
  note: string
}

let lastKey = 0
const toRow = (pin: TablePin): Row => ({ key: ++lastKey, ...pin, functions: pin.functions.join(', ') })
const blank = (): Row => ({ key: ++lastKey, pin: '', name: '', type: '', functions: '', structure: '', note: '' })
const toPin = ({ key: _key, functions, ...row }: Row) => ({ ...row, functions: functions.split(/[,;\n]/).map((text) => text.trim()).filter(Boolean) })
/** Whether anything was typed. A pin without a number is sent too, so that the app asks for it instead of dropping the rest. */
const isFilled = ({ pin, name, type, functions, structure, note }: ReturnType<typeof toPin>) => Boolean([pin, name, type, ...functions, structure, note].join('').trim())

export default function PinTablePage() {
  const id = useSearchParams()[0].get('id') ?? ''
  const { data, error } = useQuery({
    queryKey: ['part', id, 'pin-table'],
    queryFn: () => request<PinTable>('part/pin-table', { query: { id } }),
    retry: false,
    // The details of the part may have just loaded the table, before an agent filled it in.
    staleTime: 0,
  })
  return (
    <Page wide className="max-w-screen-2xl">
      <Link to={detailsUrl(id)} className="-mb-3 inline-flex w-fit items-center gap-1 text-sm wrap-anywhere text-muted-foreground hover:text-foreground">
        <ArrowLeftIcon className="size-4 shrink-0" aria-hidden /> {id}
      </Link>
      <PageHeader
        title={`Pin table of ${id}`}
        text="Every pin of the part's package, as its datasheet lists it: what each is called, what else it can be, and what to know when using it. The pin planner of projects uses it, also when the part has no KiCad symbol."
      />
      <Problem error={error} />
      {!data && !error && <LoadingRows label="Loading the pin table" />}
      {data && <Editor key={id} id={id} data={data} />}
    </Page>
  )
}

function Editor({ id, data }: { id: string; data: PinTable }) {
  const [rows, setRows] = useState<Row[]>(() => (data.pins.length ? data.pins.map(toRow) : [blank()]))
  const [isChanged, setIsChanged] = useState(false)
  const [shown, setShown] = useState(data.pins)
  // What was loaded before shows at once. A newer table replaces it, unless the user has typed already.
  if (data.pins !== shown && !isChanged) {
    setShown(data.pins)
    setRows(data.pins.length ? data.pins.map(toRow) : [blank()])
  }
  const isDone = useRef(false)
  const client = useQueryClient()
  const onSuccess = (reply: PinTable & { message: string }) => {
    client.setQueryData(['part', id, 'pin-table'], reply)
    toast.success(reply.message)
  }
  const save = useChange(() => request<PinTable & { message: string }>('part/pin-table', { method: 'PUT', query: { id }, body: { pins: rows.map(toPin).filter(isFilled) } }), {
    quiet: true,
    onSuccess: (reply) => {
      onSuccess(reply)
      setRows(reply.pins.length ? reply.pins.map(toRow) : [blank()])
      setIsChanged(false)
    },
  })
  const check = useChange(() => request<PinTable & { message: string }>('part/pin-table/checked', { method: 'POST', query: { id } }), { onSuccess })
  const toSymbol = useChange(() => request<PinTable & { message: string }>('part/pin-table/to-symbol', { method: 'POST', query: { id } }), { onSuccess })
  const change = (key: number, field: keyof Row, value: string) => {
    setRows((old) => old.map((row) => (row.key === key ? { ...row, [field]: value } : row)))
    setIsChanged(true)
  }
  const byPin = new Map(data.pins.map((pin) => [pin.pin, pin]))
  return (
    <div className="space-y-4">
      <LeaveGuard isChanged={isChanged} isDone={isDone} />
      {data.unchecked_by.length > 0 && (
        <div role="status" className="flex flex-wrap items-center gap-3 rounded-xl border border-warning/40 bg-warning/10 p-3 text-sm">
          <BotIcon className="size-4 shrink-0 text-warning" aria-hidden />
          <span className="min-w-0 flex-1">
            {joinNames(data.unchecked_by)} filled in pins from the datasheet. Check them there before you rely on them: the place is under each pin.
          </span>
          <BusyButton size="sm" variant="outline" busy={check.isPending} disabled={isChanged} onClick={() => check.mutate()}>
            <CheckIcon /> Mark as checked
          </BusyButton>
        </div>
      )}
      <Problem error={save.error} />
      <div className="overflow-x-auto rounded-xl border bg-card">
        <table className="w-full min-w-[60rem] text-left text-sm">
          <caption className="sr-only">Pins of {id}</caption>
          <thead className="text-xs text-muted-foreground">
            <tr className="[&>th]:px-2 [&>th]:py-2 [&>th]:font-medium">
              <th className="w-20">Pin</th>
              <th className="w-44">Name</th>
              <th className="w-52">Type</th>
              <th>What else it can be</th>
              <th className="w-24">I/O structure</th>
              <th className="w-72">Note</th>
              <th className="w-10">
                <span className="sr-only">Remove</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => {
              const saved = byPin.get(row.pin)
              const label = row.pin || 'new pin'
              return (
                <tr key={row.key} className="border-t align-top [&>td]:px-2 [&>td]:py-1.5">
                  <td>
                    <Input aria-label={`Number of ${label}`} value={row.pin} maxLength={40} onChange={(event) => change(row.key, 'pin', event.target.value)} />
                  </td>
                  <td>
                    <Input aria-label={`Name of pin ${label}`} value={row.name} maxLength={60} onChange={(event) => change(row.key, 'name', event.target.value)} />
                  </td>
                  <td>
                    <NativeSelect aria-label={`Type of pin ${label}`} value={row.type} onChange={(event) => change(row.key, 'type', event.target.value)}>
                      <NativeSelectOption value="">Not known</NativeSelectOption>
                      {data.types.map(({ key, label: text }) => (
                        <NativeSelectOption key={key} value={key}>
                          {text}
                        </NativeSelectOption>
                      ))}
                    </NativeSelect>
                  </td>
                  <td>
                    <Input
                      aria-label={`Functions of pin ${label}`}
                      placeholder={row.pin ? undefined : 'e.g. USART2_TX, TIM2_CH3'}
                      spellCheck={false}
                      className="font-mono text-[0.8rem]"
                      value={row.functions}
                      onChange={(event) => change(row.key, 'functions', event.target.value)}
                    />
                  </td>
                  <td>
                    <Input aria-label={`I/O structure of pin ${label}`} placeholder={row.pin ? undefined : 'e.g. FT'} value={row.structure} maxLength={40} onChange={(event) => change(row.key, 'structure', event.target.value)} />
                  </td>
                  <td>
                    <Input aria-label={`Note on pin ${label}`} value={row.note} maxLength={500} onChange={(event) => change(row.key, 'note', event.target.value)} />
                    {saved && !saved.is_checked && saved.agent && (
                      <p className="px-1 pt-1 text-xs text-muted-foreground">
                        By {saved.agent}: {saved.source}
                        {saved.page && `, page ${saved.page}`}
                      </p>
                    )}
                  </td>
                  <td>
                    <Button
                      variant="ghost"
                      size="icon-sm"
                      aria-label={`Remove pin ${label}`}
                      onClick={() => {
                        setRows((old) => (old.length > 1 ? old.filter((other) => other.key !== row.key) : [blank()]))
                        setIsChanged(true)
                      }}
                    >
                      <Trash2Icon />
                    </Button>
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Button
          variant="outline"
          onClick={() => {
            setRows((old) => [...old, blank()])
            setIsChanged(true)
          }}
        >
          <PlusIcon /> Add a pin
        </Button>
        <BusyButton busy={save.isPending} disabled={!isChanged} onClick={() => save.mutate()}>
          <SaveIcon /> Save the table
        </BusyButton>
        {data.has_symbol && data.pins.length > 0 && (
          <BusyButton variant="outline" busy={toSymbol.isPending} disabled={isChanged} onClick={() => toSymbol.mutate()}>
            <WandSparklesIcon /> Put it into the symbol
          </BusyButton>
        )}
        <span className="text-sm text-muted-foreground">{count(data.pins.length, 'pin')} saved</span>
      </div>
      {data.has_symbol && (
        <p className="max-w-3xl text-xs text-muted-foreground">
          <b className="font-medium">Put it into the symbol</b> adds the functions of this table to the pins of the KiCad symbol with the same number, and their type where the
          symbol only says Unspecified or Passive. The drawing stays as it is, and what you changed in the symbol stays too.
        </p>
      )}
    </div>
  )
}
