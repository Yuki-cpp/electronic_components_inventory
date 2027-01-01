/** Changing what the symbol of a part says about its pins: their names, their types and what else they can be. */
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { cn } from 'cn'
import { ArrowLeftIcon, BotIcon, CheckIcon, ChevronLeftIcon, ChevronRightIcon, CopyIcon, CpuIcon, PlusIcon, Undo2Icon, XIcon } from 'lucide-react'
import { useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { toast } from 'sonner'

import { BusyButton, ConfirmDialog, Empty, LoadingRows, Page, PageHeader, Problem } from '@/components/common'
import { LabeledField } from '@/components/part-fields'
import { SavedInput } from '@/components/saved-input'
import { SymbolWithPins } from '@/components/symbol-with-pins'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select'
import { ApiError, request } from '@/lib/api'
import { addFunctions, findPins, optionsLabel, pinTitle, splitFunctions, type EditablePin, type SymbolPins } from '@/lib/pins'
import { useChange } from '@/lib/queries'
import { count, detailsUrl, joinNames } from '@/lib/text'

type Reply = SymbolPins & { message: string }
type Change = { pin: string; name?: string; type?: string; functions?: string[] }

const MAX_LENGTH = 60
const NO_CHECKS = new Set<string>()
const labelOf = ({ can_be }: EditablePin) => optionsLabel(can_be)
const fullLabel = ({ can_be }: EditablePin) => can_be.join(', ')

/** The pin planner leads here with where to go back to. Only its page is taken. */
function useBack(id: string) {
  const wanted = useSearchParams()[0].get('back') ?? ''
  return /^\/projects\/\d+\/pins(\?[\w=&]*)?$/.test(wanted) ? { to: wanted, label: 'Back to the pins of the project' } : { to: detailsUrl(id), label: id }
}

export default function SymbolPinsPage() {
  const id = useSearchParams()[0].get('id') ?? ''
  const back = useBack(id)
  const { data, error } = useQuery({
    queryKey: ['part', id, 'pins'],
    queryFn: () => request<SymbolPins>('part/pins', { query: { id } }),
    retry: false,
  })
  const hasNone = error instanceof ApiError && error.status === 404
  return (
    <Page wide className="max-w-screen-2xl">
      <Link to={back.to} className="-mb-3 inline-flex w-fit items-center gap-1 text-sm wrap-anywhere text-muted-foreground hover:text-foreground">
        <ArrowLeftIcon className="size-4 shrink-0" aria-hidden /> {back.label}
      </Link>
      <PageHeader
        title={`Pins of ${id}`}
        text="Say what each pin of the symbol can be. The pin planner offers and checks these functions in every project, and the KiCad library you download has them too."
      />
      {hasNone ? (
        <Empty icon={CpuIcon} title="No pins to edit">
          {error.message} Fetch or add one under <Link to={`${detailsUrl(id)}&tab=files`} className="font-medium text-foreground underline underline-offset-4">the part&rsquo;s KiCad files</Link>.
        </Empty>
      ) : (
        <Problem error={error} />
      )}
      {!data && !error && <LoadingRows label="Loading the pins" />}
      {data && !data.pins.length && <Problem error={['The symbol has no pins with a number.']} />}
      {data && data.pins.length > 0 && <Editor key={`${id} ${data.source}`} id={id} data={data} />}
    </Page>
  )
}

function Editor({ id, data }: { id: string; data: SymbolPins }) {
  const wanted = useSearchParams()[0].get('pin') ?? ''
  const placeOf = (number: string) => data.pins.find((pin) => pin.number === number)?.places ?? []
  const [selected, setSelected] = useState(wanted)
  const [unit, setUnit] = useState(placeOf(wanted)[0]?.view ?? 0)
  const [isResetting, setIsResetting] = useState(false)
  const client = useQueryClient()
  const query = { id, source: data.source }
  const onSuccess = (reply: Reply) => client.setQueryData<SymbolPins>(['part', id, 'pins'], (old) => ({ ...old, ...reply }))
  const change = useChange((pin: Change) => request<Reply>('part/pins', { method: 'PUT', query, body: { pins: [pin] } }), { queue: `symbol ${id}`, onSuccess })
  const reset = useChange((pin: string | undefined) => request<Reply>('part/pins', { method: 'DELETE', query: pin === undefined ? query : { ...query, pin } }), {
    queue: `symbol ${id}`,
    onSuccess: (reply) => {
      onSuccess(reply)
      setIsResetting(false)
      toast.success(reply.message)
    },
  })
  const select = (number: string) => {
    setSelected(number)
    const places = placeOf(number)
    if (places.length && !places.some(({ view }) => view === unit)) setUnit(places[0].view)
  }
  const at = data.pins.findIndex(({ number }) => number === selected)
  const pin = data.pins[at]
  const edited = data.pins.filter(({ original }) => original).length
  const isBusy = change.isPending || reset.isPending
  return (
    <>
      <Unchecked pins={data.pins} query={query} onDone={onSuccess} />
      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_22rem]">
        <section aria-label="Symbol" className="min-w-0 space-y-2">
          {data.views.length > 1 && (
            <NativeSelect aria-label="Unit of the symbol" value={unit} onChange={(event) => setUnit(Number(event.target.value))}>
              {data.views.map(({ name }, index) => (
                <NativeSelectOption key={index} value={index}>
                  {name}
                </NativeSelectOption>
              ))}
            </NativeSelect>
          )}
          <div className="h-[50dvh] overflow-hidden rounded-xl border bg-card lg:h-[calc(100dvh-15rem)] lg:min-h-96">
            <SymbolWithPins key={unit} name={id} views={data.views} pins={data.pins} labelOf={labelOf} fullLabel={fullLabel} toCheck={NO_CHECKS} unit={unit} selected={selected} onSelect={select} />
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
            <p className="min-w-0 wrap-anywhere">
              {edited ? `${count(edited, 'pin')} changed. ` : ''}The file from “{data.source}” stays as it is, also when you fetch it again.
            </p>
            {edited > 0 && (
              <Button variant="ghost" size="sm" className="pointer-coarse:h-10" disabled={isBusy} onClick={() => setIsResetting(true)}>
                <Undo2Icon /> Undo all changes
              </Button>
            )}
          </div>
        </section>
        <div className="flex min-w-0 flex-col gap-4">
          {pin ? (
            <PinForm
              key={pin.number}
              pin={pin}
              types={data.types ?? []}
              isBusy={isBusy}
              onChange={(fields) => change.mutateAsync({ pin: pin.number, ...fields })}
              onReset={() => reset.mutate(pin.number)}
              previous={data.pins[at - 1]?.number}
              next={data.pins[at + 1]?.number}
              onSelect={select}
            />
          ) : (
            <p className="rounded-xl border border-dashed p-4 text-sm text-muted-foreground">Choose a pin on the symbol or in the list to change it.</p>
          )}
          <PinList pins={data.pins} selected={selected} onSelect={select} />
          <AgentHint id={id} />
        </div>
      </div>
      <ConfirmDialog
        open={isResetting}
        title="Undo all changes of these pins?"
        text={`The names, types and functions of ${count(edited, 'pin')} will be as in the file from “${data.source}” again.`}
        action="Undo all changes"
        busy={reset.isPending}
        onConfirm={() => reset.mutate(undefined)}
        onClose={() => setIsResetting(false)}
      />
    </>
  )
}

interface FormProps {
  pin: EditablePin
  types: { key: string; label: string }[]
  isBusy: boolean
  onChange: (fields: Omit<Change, 'pin'>) => Promise<unknown>
  onReset: () => void
  previous?: string
  next?: string
  onSelect: (pin: string) => void
}

function PinForm({ pin, types, isBusy, onChange, onReset, previous, next, onSelect }: FormProps) {
  const [text, setText] = useState('')
  const { alternates, original } = pin
  const inName = pin.can_be.filter((one) => !alternates.includes(one))
  const save = (fields: Omit<Change, 'pin'>) => void onChange(fields).catch(() => undefined)
  const add = async () => {
    const functions = addFunctions(alternates, splitFunctions(text))
    if (functions.length > alternates.length) {
      try {
        await onChange({ functions })
      } catch {
        // What was typed stays, so that it can be put right.
        return
      }
    }
    setText('')
  }
  return (
    <section aria-label={pinTitle(pin)} className="space-y-4 rounded-xl border bg-card p-4">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <h2 className="font-semibold wrap-anywhere">{pin.name || `Pin ${pin.number}`}</h2>
          <p className="text-xs text-muted-foreground">Pin {pin.number}</p>
        </div>
        <div className="flex">
          <Button variant="ghost" size="icon" className="pointer-coarse:size-11" aria-label="Previous pin" disabled={!previous} onClick={() => previous && onSelect(previous)}>
            <ChevronLeftIcon />
          </Button>
          <Button variant="ghost" size="icon" className="pointer-coarse:size-11" aria-label="Next pin" disabled={!next} onClick={() => next && onSelect(next)}>
            <ChevronRightIcon />
          </Button>
        </div>
      </div>
      <div className="space-y-2">
        <h3 className="text-sm font-medium">What it can be</h3>
        {alternates.length > 0 && (
          <ul aria-label="Functions" className="flex max-h-48 flex-wrap gap-1.5 overflow-y-auto">
            {alternates.map((one) => (
              <li key={one} className="inline-flex max-w-full items-center gap-1 rounded-full bg-primary/10 py-0.5 pr-1 pl-2.5 text-sm font-medium">
                <span className="wrap-anywhere">{one}</span>
                <button
                  type="button"
                  aria-label={`Remove ${one}`}
                  disabled={isBusy}
                  onClick={() => save({ functions: alternates.filter((other) => other !== one) })}
                  className="rounded-full p-1 outline-none hover:bg-foreground/10 focus-visible:ring-[3px] focus-visible:ring-ring/50 pointer-coarse:p-2"
                >
                  <XIcon className="size-3.5" aria-hidden />
                </button>
              </li>
            ))}
          </ul>
        )}
        <form
          className="flex gap-2"
          onSubmit={(event) => {
            event.preventDefault()
            if (!isBusy) void add()
          }}
        >
          <Input aria-label="Functions to add" placeholder="e.g. I2C1_SCL, TIM4_CH1" autoComplete="off" value={text} onChange={(event) => setText(event.target.value)} />
          <Button type="submit" variant="outline" size="icon" aria-label="Add the functions" disabled={isBusy || !text.trim()}>
            <PlusIcon />
          </Button>
        </form>
        <p className="text-xs text-muted-foreground">
          Separate several with commas.{inName.length > 0 && ` ${joinNames(inName)} ${inName.length === 1 ? 'is' : 'are'} offered too, from its name.`}
        </p>
      </div>
      <LabeledField label="Name">
        {(field) => <SavedInput id={field} maxLength={MAX_LENGTH} value={pin.name} onSave={(name) => onChange({ name })} />}
      </LabeledField>
      <LabeledField label="Electrical type">
        {(field) => (
          <NativeSelect id={field} value={pin.type} disabled={isBusy} onChange={(event) => save({ type: event.target.value })}>
            {/* A file can have a type that the app does not know. */}
            {!types.some(({ key }) => key === pin.type) && <NativeSelectOption value={pin.type}>{pin.type || 'None'}</NativeSelectOption>}
            {types.map(({ key, label }) => (
              <NativeSelectOption key={key} value={key}>
                {label}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        )}
      </LabeledField>
      {original && (
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
          <p className="min-w-0 flex-1 basis-40 wrap-anywhere">{describeOriginal(pin, types)}</p>
          <Button variant="outline" size="sm" className="pointer-coarse:h-10" disabled={isBusy} onClick={onReset}>
            <Undo2Icon /> Undo changes
          </Button>
        </div>
      )}
    </section>
  )
}

/** What the file has for what was changed. */
function describeOriginal({ name, type, alternates, original }: EditablePin, types: FormProps['types']) {
  if (!original) return ''
  const before = [
    original.name !== name && `the name ${original.name || 'empty'}`,
    original.type !== type && `the type ${types.find(({ key }) => key === original.type)?.label ?? original.type}`,
    original.alternates.join() !== alternates.join() && (original.alternates.length ? `the functions ${original.alternates.join(', ')}` : 'no functions'),
  ].filter((one) => typeof one === 'string')
  return `The file has ${joinNames(before)}.`
}

function PinList({ pins, selected, onSelect }: { pins: EditablePin[]; selected: string; onSelect: (pin: string) => void }) {
  const [search, setSearch] = useState('')
  const found = findPins(pins, search)
  return (
    <section aria-label="All pins" className="space-y-2 rounded-xl border bg-card p-4">
      <div className="flex items-baseline justify-between gap-2">
        <h2 className="font-semibold">Pins</h2>
        <p className="text-xs text-muted-foreground tabular-nums">
          {pins.filter(({ can_be }) => can_be.length).length} of {pins.length} with functions
        </p>
      </div>
      <Input type="search" aria-label="Find a pin" placeholder="Number, name or function" value={search} onChange={(event) => setSearch(event.target.value)} />
      <ul className="max-h-80 overflow-y-auto p-0.5">
        {found.map((pin) => (
          <li key={pin.number}>
            <button
              type="button"
              aria-pressed={pin.number === selected}
              onClick={() => onSelect(pin.number)}
              className="grid w-full grid-cols-[2.5rem_minmax(0,1fr)_minmax(0,1.4fr)] items-baseline gap-2 rounded-md px-1.5 py-1 text-left text-sm outline-none hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50 aria-pressed:bg-accent pointer-coarse:py-2.5"
            >
              <span className="text-xs text-muted-foreground tabular-nums">{pin.number}</span>
              <span className="wrap-anywhere">{pin.name}</span>
              <span className={cn('truncate text-xs', pin.original ? 'font-medium' : 'text-muted-foreground')}>{pin.can_be.join(', ')}</span>
            </button>
          </li>
        ))}
      </ul>
      {!found.length && <p className="text-sm text-muted-foreground">No pin matches.</p>}
    </section>
  )
}

/** Asks to check what agents filled in. */
function Unchecked({ pins, query, onDone }: { pins: EditablePin[]; query: Record<string, string>; onDone: (reply: Reply) => void }) {
  const confirm = useChange(() => request<Reply>('part/pins/checked', { method: 'POST', query }), {
    onSuccess: (reply) => {
      onDone(reply)
      toast.success(reply.message)
    },
  })
  const agents = pins.map(({ agent }) => agent).filter(Boolean)
  if (!agents.length) return null
  return (
    <div className="flex flex-wrap items-center gap-3 rounded-lg border border-warning/40 bg-warning/10 px-3 py-2 text-sm">
      <p className="min-w-40 flex-1">
        {joinNames([...new Set(agents)])} filled in {count(agents.length, 'pin')}. Compare them with the datasheet before you rely on them.
      </p>
      <BusyButton variant="outline" size="sm" className="bg-background pointer-coarse:h-10" busy={confirm.isPending} onClick={() => confirm.mutate()}>
        <CheckIcon /> They are right
      </BusyButton>
    </div>
  )
}

/** A chip has too many pins to type them all, and an agent can read them from the datasheet. */
function AgentHint({ id }: { id: string }) {
  const prompt = `In my component inventory, read the datasheet of ${id} and fill in what each pin of its symbol can be, with set_symbol_pins.`
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(prompt)
      toast.success('Copied. Paste it into your agent.')
    } catch {
      toast.error('The browser did not allow copying. Select the text instead.')
    }
  }
  return (
    <section aria-label="With an AI agent" className="space-y-2 rounded-xl border border-dashed p-4 text-sm">
      <h2 className="flex items-center gap-2 font-semibold">
        <BotIcon className="size-4" aria-hidden /> Let an AI agent fill them in
      </h2>
      <p className="text-muted-foreground">
        An agent that is connected under <Link to="/settings#ai-agents" className="font-medium text-foreground underline underline-offset-4">Settings</Link> can read the datasheet and fill in all pins at once. What you typed stays. Ask it:
      </p>
      <p className="rounded-md bg-muted p-2 text-xs wrap-anywhere select-all">{prompt}</p>
      {'clipboard' in navigator && (
        <Button variant="outline" size="sm" className="pointer-coarse:h-10" onClick={() => void copy()}>
          <CopyIcon /> Copy
        </Button>
      )}
    </section>
  )
}
