/** The power profile of a part or a project: its parameters, inputs, outputs and script, with a place to try them. */
import { useQuery } from '@tanstack/react-query'
import { cn } from 'cn'
import {
  ArrowLeftIcon,
  BookOpenIcon,
  CheckIcon,
  CodeIcon,
  FlaskConicalIcon,
  PlugIcon,
  PlugZapIcon,
  PlusIcon,
  SlidersHorizontalIcon,
  Trash2Icon,
  TriangleAlertIcon,
  WandSparklesIcon,
  type LucideIcon,
} from 'lucide-react'
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import { toast } from 'sonner'

import { BusyButton, ConfirmDialog, LoadingRows, Page, PageHeader, Problem } from '@/components/common'
import { LeaveGuard } from '@/components/leave-guard'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select'
import { Textarea } from '@/components/ui/textarea'
import { request } from '@/lib/api'
import { useDebounced } from '@/lib/hooks'
import {
  completeProfile,
  emptyInput,
  emptyOutput,
  emptyParam,
  isFormula,
  newKey,
  profilePath,
  profileQuery,
  useProfile,
  useProfileHelp,
  type Profile,
  type ProfileInput,
  type ProfileOutput,
  type ProfileOwner,
  type ProfileParam,
  type ProfileReply,
  type ProfileTemplate,
  type TriedProfile,
} from '@/lib/profiles'
import { useChange, usePart } from '@/lib/queries'
import { partUrl } from '@/lib/text'

const UNIT_LABELS: Record<string, string> = { '': 'No unit', Ω: 'Ω (ohms)', '%': '%' }
const KIND_LABELS = { number: 'Number', choice: 'Choice', flag: 'Yes or no' }

/** The power page of a project leads here with where to go back to. Only a page of the app is taken. */
function useBack(fallback: string, name: string) {
  const [parameters] = useSearchParams()
  const wanted = parameters.get('back') ?? ''
  return /^\/projects\/\d+\/power$/.test(wanted) ? { to: wanted, label: 'Back to the power of the project' } : { to: fallback, label: name }
}

export function PartProfilePage() {
  const [parameters] = useSearchParams()
  const id = parameters.get('id') ?? ''
  const { data, error } = usePart(id)
  const back = useBack(partUrl(id), id)
  if (error) return <Page><Problem error={error} /></Page>
  if (!data) return <Page><LoadingRows label="Loading the part" /></Page>
  return <ProfilePage owner={{ kind: 'part', id, name: id }} back={back.to} backLabel={back.label} />
}

export function ProjectProfilePage() {
  const { id = '' } = useParams()
  const { data, error } = useQuery({
    queryKey: ['project', id, 'name'],
    queryFn: () => request<{ project: { name: string } }>(`projects/${encodeURIComponent(id)}`),
  })
  const back = useBack(`/projects/${id}`, data?.project.name ?? 'The project')
  if (error) return <Page><Problem error={error} /></Page>
  if (!data) return <Page><LoadingRows label="Loading the project" /></Page>
  return <ProfilePage owner={{ kind: 'project', id: Number(id), name: data.project.name }} back={back.to} backLabel={back.label} />
}

function ProfilePage({ owner, back, backLabel }: { owner: ProfileOwner; back: string; backLabel: string }) {
  const { data, error } = useProfile(owner)
  return (
    <Page>
      <Link to={back} className="-mb-3 inline-flex w-fit items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
        <ArrowLeftIcon className="size-4" aria-hidden /> {backLabel}
      </Link>
      {data ? <Editor key={JSON.stringify(data.profile)} owner={owner} data={data} back={back} /> : error ? <Problem error={error} /> : <LoadingRows label="Loading the profile" />}
    </Page>
  )
}

function Editor({ owner, data, back }: { owner: ProfileOwner; data: ProfileReply; back: string }) {
  const navigate = useNavigate()
  const help = useProfileHelp()
  const [profile, setProfile] = useState<Profile>(() => completeProfile(data.profile))
  const [template, setTemplate] = useState<ProfileTemplate>()
  const [withCompanions, setWithCompanions] = useState(true)
  const [isForgetting, setIsForgetting] = useState(false)
  const isDone = useRef(false)
  const original = useMemo(() => JSON.stringify(completeProfile(data.profile)), [data.profile])
  const isChanged = JSON.stringify(profile) !== original || (!!template && withCompanions)
  const save = useChange(
    () =>
      request<{ message: string }>(profilePath(owner), {
        method: 'PUT',
        query: profileQuery(owner),
        body: { profile, add_companions: template && withCompanions ? template.companions : [] },
      }),
    {
      quiet: true,
      onSuccess: ({ message }) => {
        toast.success(message)
        isDone.current = true
        void navigate(back)
      },
    },
  )
  const forget = useChange(() => request<{ message: string }>(profilePath(owner), { method: 'DELETE', query: profileQuery(owner) }), {
    onSuccess: ({ message }) => {
      toast.success(message)
      isDone.current = true
      void navigate(back)
    },
  })
  const change = (changes: Partial<Profile>) => setProfile((old) => ({ ...old, ...changes }))
  const from = owner.kind === 'part' ? 'its datasheet values' : 'what it gives'
  return (
    <>
      <PageHeader
        title={`Power profile of ${owner.name}`}
        text={
          <>
            What {owner.kind === 'part' ? 'this part' : 'this project'} needs and gives in a project: the rails its inputs take, what each draws, the
            rails its outputs make, and what each project chooses. Every field takes a value such as <b>20 mA</b>, or a formula that starts with <b>=</b>.
          </>
        }
      >
        {data.is_own && (
          <Button variant="outline" className="pointer-coarse:h-11" onClick={() => setIsForgetting(true)}>
            Use {from} instead
          </Button>
        )}
        <BusyButton className="pointer-coarse:h-11" busy={save.isPending} onClick={() => save.mutate()}>
          <CheckIcon /> Save the profile
        </BusyButton>
      </PageHeader>
      {!data.is_own && (
        <p className="rounded-lg border bg-muted/30 px-4 py-3 text-sm text-muted-foreground">
          It has no profile of its own yet. What you see follows from {from}. Change it and save, and it has its own.
        </p>
      )}
      {data.is_own && !data.is_checked && data.agent && (
        <p className="flex items-start gap-2 rounded-lg border border-warning/40 bg-warning/10 px-4 py-3 text-sm">
          <TriangleAlertIcon className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden />
          {data.agent} filled this in from the datasheet. Compare it with the datasheet, and save it to make it yours.
        </p>
      )}
      <Problem error={save.error} />
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_22rem]">
        <div className="min-w-0 space-y-6">
          {help.data && (
            <Templates
              templates={help.data.templates}
              chosen={template}
              withCompanions={withCompanions}
              onCompanions={setWithCompanions}
              onChoose={(next) => {
                setTemplate(next)
                setProfile(completeProfile(next.profile))
              }}
            />
          )}
          <Inputs inputs={profile.inputs} onChange={(inputs) => change({ inputs })} />
          <Outputs outputs={profile.outputs} inputs={profile.inputs} kinds={help.data?.output_kinds ?? []} onChange={(outputs) => change({ outputs })} />
          <Params params={profile.params} onChange={(params) => change({ params })} />
          <Script script={profile.script} onChange={(script) => change({ script })} />
        </div>
        <TryIt owner={owner} profile={profile} />
      </div>
      <LeaveGuard isChanged={isChanged} isDone={isDone} />
      <ConfirmDialog
        open={isForgetting}
        title="Forget this profile?"
        text={`It then follows ${from} again, in every project that uses it.`}
        action="Forget it"
        busy={forget.isPending}
        onConfirm={() => forget.mutate()}
        onClose={() => setIsForgetting(false)}
      />
    </>
  )
}

function Block({ icon: Icon, title, text, action, children }: { icon: LucideIcon; title: string; text: ReactNode; action?: ReactNode; children: ReactNode }) {
  return (
    <section aria-label={title} className="space-y-3 rounded-xl border bg-card p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1 basis-60 space-y-0.5">
          <h2 className="flex items-center gap-2 font-semibold">
            <Icon className="size-4 text-primary" aria-hidden /> {title}
          </h2>
          <p className="text-sm text-muted-foreground">{text}</p>
        </div>
        {action}
      </div>
      {children}
    </section>
  )
}

function Templates({
  templates,
  chosen,
  withCompanions,
  onChoose,
  onCompanions,
}: {
  templates: ProfileTemplate[]
  chosen?: ProfileTemplate
  withCompanions: boolean
  onChoose: (template: ProfileTemplate) => void
  onCompanions: (value: boolean) => void
}) {
  const [asking, setAsking] = useState<ProfileTemplate>()
  return (
    <Block icon={WandSparklesIcon} title="Start from a template" text="Each one fills in a usual part, which you then change to what its datasheet says.">
      <ul className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
        {templates.map((template) => (
          <li key={template.key}>
            <button
              type="button"
              onClick={() => setAsking(template)}
              className={cn(
                'h-full w-full rounded-lg border p-3 text-left text-sm transition-colors hover:bg-muted/60 focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none',
                chosen?.key === template.key && 'border-primary bg-primary/5',
              )}
            >
              <span className="block font-medium">{template.label}</span>
              <span className="block text-xs text-muted-foreground">{template.text}</span>
            </button>
          </li>
        ))}
      </ul>
      {chosen && chosen.companions.length > 0 && (
        <label className="flex items-center gap-2 text-sm">
          <Checkbox checked={withCompanions} onCheckedChange={(value) => onCompanions(value === true)} />
          Also add its {chosen.companions.length} companion {chosen.companions.length === 1 ? 'part' : 'parts'} when I save
        </label>
      )}
      <ConfirmDialog
        open={!!asking}
        title={`Start from “${asking?.label}”?`}
        text="This replaces what is in the editor now. Nothing is saved until you choose Save."
        action="Use the template"
        onConfirm={() => {
          if (asking) onChoose(asking)
          setAsking(undefined)
        }}
        onClose={() => setAsking(undefined)}
      />
    </Block>
  )
}

/** A text field that shows formulas in a font for code. */
function FieldInput({ label, value, placeholder, onChange, className }: { label: string; value: string; placeholder?: string; onChange: (value: string) => void; className?: string }) {
  return (
    <label className={cn('grid gap-1 text-xs text-muted-foreground', className)}>
      {label}
      <Input
        value={value}
        placeholder={placeholder}
        autoComplete="off"
        spellCheck={false}
        className={cn('h-8 text-sm text-foreground pointer-coarse:h-10', isFormula(value) && 'font-mono text-[0.8rem] text-primary')}
        onChange={(event) => onChange(event.target.value)}
      />
    </label>
  )
}

function Row({ title, onRemove, children }: { title: string; onRemove: () => void; children: ReactNode }) {
  return (
    <li className="space-y-2 rounded-lg border bg-background p-3">
      <div className="flex items-center justify-between gap-2">
        <p className="text-sm font-medium wrap-anywhere">{title}</p>
        <Button variant="ghost" size="icon" className="size-7 pointer-coarse:size-10" aria-label={`Remove ${title}`} onClick={onRemove}>
          <Trash2Icon />
        </Button>
      </div>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">{children}</div>
    </li>
  )
}

function replaceAt<T>(rows: T[], index: number, changes: Partial<T>) {
  return rows.map((row, at) => (at === index ? { ...row, ...changes } : row))
}

function Params({ params, onChange }: { params: ProfileParam[]; onChange: (params: ProfileParam[]) => void }) {
  const add = () => onChange([...params, emptyParam(newKey(params.map(({ key }) => key), 'value'))])
  return (
    <Block
      icon={SlidersHorizontalIcon}
      title="Parameters"
      text="What each project chooses for this part, such as an output voltage or a clock. Formulas read them as params.key."
      action={
        <Button variant="outline" size="sm" className="pointer-coarse:h-10" onClick={add}>
          <PlusIcon /> Add a parameter
        </Button>
      }
    >
      {params.length > 0 ? (
        <ul className="space-y-2">
          {params.map((param, index) => (
            <Row key={index} title={param.label || param.key} onRemove={() => onChange(params.filter((_, at) => at !== index))}>
              <FieldInput label="Key" value={param.key} onChange={(key) => onChange(replaceAt(params, index, { key }))} />
              <FieldInput label="Label" value={param.label} onChange={(label) => onChange(replaceAt(params, index, { label }))} />
              <label className="grid gap-1 text-xs text-muted-foreground">
                Kind
                <NativeSelect className="h-8 py-1 pointer-coarse:h-10" value={param.kind} onChange={(event) => onChange(replaceAt(params, index, { kind: event.target.value as ProfileParam['kind'] }))}>
                  {Object.entries(KIND_LABELS).map(([value, label]) => (
                    <NativeSelectOption key={value} value={value}>
                      {label}
                    </NativeSelectOption>
                  ))}
                </NativeSelect>
              </label>
              {param.kind === 'number' && (
                <label className="grid gap-1 text-xs text-muted-foreground">
                  Unit
                  <NativeSelect className="h-8 py-1 pointer-coarse:h-10" value={param.unit} onChange={(event) => onChange(replaceAt(params, index, { unit: event.target.value }))}>
                    {['', 'V', 'A', 'Ω', 'F', 'H', 'Hz', 'W', '%', 's'].map((unit) => (
                      <NativeSelectOption key={unit} value={unit}>
                        {UNIT_LABELS[unit] ?? unit}
                      </NativeSelectOption>
                    ))}
                  </NativeSelect>
                </label>
              )}
              {param.kind === 'choice' && (
                <FieldInput
                  label="Choices, with commas"
                  value={param.choices.join(', ')}
                  onChange={(text) => onChange(replaceAt(params, index, { choices: text.split(',').map((choice) => choice.trim()) }))}
                />
              )}
              <FieldInput
                label={param.kind === 'flag' ? 'Default: yes or no' : 'Default'}
                value={param.default}
                placeholder={param.kind === 'number' ? 'e.g. 3.3 V' : ''}
                onChange={(value) => onChange(replaceAt(params, index, { default: value }))}
              />
              <FieldInput className="col-span-2" label="Hint for the project" value={param.hint} onChange={(hint) => onChange(replaceAt(params, index, { hint }))} />
            </Row>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-muted-foreground">None. A part whose values are the same in every project needs none.</p>
      )}
    </Block>
  )
}

function Inputs({ inputs, onChange }: { inputs: ProfileInput[]; onChange: (inputs: ProfileInput[]) => void }) {
  const add = () => onChange([...inputs, emptyInput(newKey(inputs.map(({ key }) => key), inputs.length ? 'VDD' : 'VIN'))])
  return (
    <Block
      icon={PlugIcon}
      title="Inputs"
      text="Each takes power from a rail of the project, such as VDD and VDDA. The first one is its main input. Formulas read inputs.VIN.voltage."
      action={
        <Button variant="outline" size="sm" className="pointer-coarse:h-10" onClick={add}>
          <PlusIcon /> Add an input
        </Button>
      }
    >
      {inputs.length > 0 ? (
        <ul className="space-y-2">
          {inputs.map((input, index) => (
            <Row key={index} title={`${input.label || input.key}${index === 0 ? ' (main)' : ''}`} onRemove={() => onChange(inputs.filter((_, at) => at !== index))}>
              <FieldInput label="Key" value={input.key} onChange={(key) => onChange(replaceAt(inputs, index, { key }))} />
              <FieldInput label="Label" value={input.label} onChange={(label) => onChange(replaceAt(inputs, index, { label }))} />
              <FieldInput label="Lowest voltage" placeholder="e.g. 1.8 V" value={input.min_v} onChange={(min_v) => onChange(replaceAt(inputs, index, { min_v }))} />
              <FieldInput label="Highest voltage" placeholder="e.g. 3.6 V" value={input.max_v} onChange={(max_v) => onChange(replaceAt(inputs, index, { max_v }))} />
              <FieldInput label="Current while active" placeholder="e.g. 20 mA" value={input.current} onChange={(current) => onChange(replaceAt(inputs, index, { current }))} />
              <FieldInput label="Current asleep" placeholder="e.g. 5 uA" value={input.sleep_current} onChange={(sleep_current) => onChange(replaceAt(inputs, index, { sleep_current }))} />
              <FieldInput label="Time active (%)" placeholder="100" value={input.active_percent} onChange={(active_percent) => onChange(replaceAt(inputs, index, { active_percent }))} />
            </Row>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-muted-foreground">None. In a project, it then has one supply, whose current you enter there.</p>
      )}
    </Block>
  )
}

function Outputs({ outputs, inputs, kinds, onChange }: { outputs: ProfileOutput[]; inputs: ProfileInput[]; kinds: { value: string; label: string }[]; onChange: (outputs: ProfileOutput[]) => void }) {
  const add = () => onChange([...outputs, emptyOutput(newKey(outputs.map(({ key }) => key), 'VOUT'), inputs[0]?.key ?? '')])
  return (
    <Block
      icon={PlugZapIcon}
      title="Outputs"
      text="Each makes a rail in the projects it is in: a battery or a socket as a source, a regulator from one of its inputs. A pin or a load switch passes its input on, and with several, each project chooses the ones it uses. Formulas read outputs.VOUT.current, what is drawn."
      action={
        <Button variant="outline" size="sm" className="pointer-coarse:h-10" onClick={add}>
          <PlusIcon /> Add an output
        </Button>
      }
    >
      {outputs.length > 0 ? (
        <ul className="space-y-2">
          {outputs.map((output, index) => {
            const isSource = output.kind === 'source'
            return (
              <Row key={index} title={output.label || output.key} onRemove={() => onChange(outputs.filter((_, at) => at !== index))}>
                <FieldInput label="Key" value={output.key} onChange={(key) => onChange(replaceAt(outputs, index, { key }))} />
                <FieldInput label="Label" value={output.label} onChange={(label) => onChange(replaceAt(outputs, index, { label }))} />
                <label className="grid gap-1 text-xs text-muted-foreground">
                  Kind
                  <NativeSelect className="h-8 py-1 pointer-coarse:h-10" value={output.kind} onChange={(event) => onChange(replaceAt(outputs, index, { kind: event.target.value as ProfileOutput['kind'] }))}>
                    {kinds.map(({ value, label }) => (
                      <NativeSelectOption key={value} value={value}>
                        {label}
                      </NativeSelectOption>
                    ))}
                  </NativeSelect>
                </label>
                {!isSource && (
                  <label className="grid gap-1 text-xs text-muted-foreground">
                    Made from
                    <NativeSelect className="h-8 py-1 pointer-coarse:h-10" value={output.from} onChange={(event) => onChange(replaceAt(outputs, index, { from: event.target.value }))}>
                      <NativeSelectOption value="">The main input</NativeSelectOption>
                      {inputs.map(({ key, label }) => (
                        <NativeSelectOption key={key} value={key}>
                          {label || key}
                        </NativeSelectOption>
                      ))}
                    </NativeSelect>
                  </label>
                )}
                <FieldInput label="Voltage" placeholder={output.kind === 'passthrough' ? 'That of its input' : 'e.g. 3.3 V'} value={output.voltage} onChange={(voltage) => onChange(replaceAt(outputs, index, { voltage }))} />
                <FieldInput label="Most current" placeholder="e.g. 1 A" value={output.max_current} onChange={(max_current) => onChange(replaceAt(outputs, index, { max_current }))} />
                {output.kind === 'switching' && (
                  <FieldInput label="Efficiency (%)" placeholder="e.g. 85" value={output.efficiency} onChange={(efficiency) => onChange(replaceAt(outputs, index, { efficiency }))} />
                )}
                {!isSource && (
                  <FieldInput label="Current it uses itself" placeholder="e.g. 50 uA" value={output.own_current} onChange={(own_current) => onChange(replaceAt(outputs, index, { own_current }))} />
                )}
                {isSource && (
                  <FieldInput label="Battery capacity (mAh)" placeholder="e.g. 1200" value={output.battery_mah} onChange={(battery_mah) => onChange(replaceAt(outputs, index, { battery_mah }))} />
                )}
              </Row>
            )
          })}
        </ul>
      ) : (
        <p className="text-sm text-muted-foreground">None. Only batteries, sockets, regulators and the like give power.</p>
      )}
    </Block>
  )
}

const SCRIPT_HELP = `vref = values.reference_v if 'reference_v' in values else 0.8
if inputs.VIN.voltage is not None and inputs.VIN.voltage > 12:
    warn('Above 12 V, use the larger input capacitor.')
companion('Capacitors', 100e-9, 'Decoupling at VDD', quantity=2)`

function Script({ script, onChange }: { script: string; onChange: (script: string) => void }) {
  const [isHelping, setIsHelping] = useState(false)
  return (
    <Block
      icon={CodeIcon}
      title="Script"
      text="For what a formula cannot say alone. It runs first, so the fields can use the names it assigns. It is Python without imports, and cannot reach anything but this part."
      action={
        <Button variant="ghost" size="sm" className="pointer-coarse:h-10" aria-expanded={isHelping} onClick={() => setIsHelping(!isHelping)}>
          <BookOpenIcon /> {isHelping ? 'Hide the help' : 'What it can use'}
        </Button>
      }
    >
      {isHelping && <ScriptHelp />}
      <Textarea
        aria-label="Script"
        value={script}
        spellCheck={false}
        placeholder={SCRIPT_HELP}
        className="min-h-40 font-mono text-[0.8rem] leading-relaxed"
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={(event) => {
          // A tab indents, as in any editor for code.
          if (event.key !== 'Tab' || event.shiftKey) return
          event.preventDefault()
          const field = event.currentTarget
          const { selectionStart: start, selectionEnd: end } = field
          onChange(`${script.slice(0, start)}    ${script.slice(end)}`)
          requestAnimationFrame(() => field.setSelectionRange(start + 4, start + 4))
        }}
      />
    </Block>
  )
}

function ScriptHelp() {
  const rows: [string, string][] = [
    ['params.key', 'What the project chose, in the unit of the parameter'],
    ['inputs.VIN.voltage', 'The voltage of the rail the input is on, or None'],
    ['outputs.VOUT.current', 'What is drawn from the rail of an output, while active'],
    ['values.forward_v', 'A datasheet value of the part, if it is filled in'],
    ['pieces', 'How many of the part one unit of the project has'],
    ["nearest(x, 'E24', 'up')", 'The preferred value of an E series: E3 to E96, nearest, up or down'],
    ['parallel(a, b)', 'Resistors in parallel, or capacitors in series'],
    ["parse('4k7', 'Ω'), fmt(x, 'V')", 'Read a value as it is written, or write one'],
    ['min, max, round, sqrt, log, log10, exp, ceil, floor, clamp', 'The usual math'],
    ['draw(input, current, sleep, active)', 'Sets what an input draws'],
    ['provide(output, voltage, max_current, efficiency)', 'Sets what an output gives'],
    ["companion(type, value, purpose, quantity=1)", 'Adds a companion part, such as Capacitors and 100e-9'],
    ['warn(text)', 'Shows a warning in the project'],
  ]
  return (
    <dl className="grid gap-x-4 gap-y-1.5 rounded-lg bg-muted/40 p-3 text-xs sm:grid-cols-[auto_minmax(0,1fr)]">
      {rows.map(([name, text]) => (
        <div key={name} className="contents">
          <dt className="font-mono text-primary">{name}</dt>
          <dd className="text-muted-foreground">{text}</dd>
        </div>
      ))}
      <p className="col-span-full pt-1 text-muted-foreground">
        Formulas and scripts work in volts, amperes, ohms, farads and henries: 100 nF is 100e-9. A field without a formula takes the unit you type, and a current without one is in mA.
      </p>
    </dl>
  )
}

/** Works the profile out for voltages and loads that are typed here, as the user edits it. */
function TryIt({ owner, profile }: { owner: ProfileOwner; profile: Profile }) {
  const [params, setParams] = useState<Record<string, string>>({})
  const [inputs, setInputs] = useState<Record<string, string>>({})
  const [outputs, setOutputs] = useState<Record<string, string>>({})
  const query = useDebounced(JSON.stringify({ profile, params, inputs, outputs }))
  const { data, error } = useQuery({
    queryKey: ['profile-try', owner.kind, owner.id, query],
    queryFn: () =>
      request<TriedProfile>('profiles/try', {
        method: 'POST',
        body: { ...JSON.parse(query), ...(owner.kind === 'part' && { part_id: owner.id }) },
      }),
    placeholderData: (old) => old,
    retry: false,
  })
  useEffect(() => {
    // Ready to try at once: the main input at its lowest voltage, if it has one.
    setInputs((old) => {
      const next = { ...old }
      for (const input of profile.inputs) if (!(input.key in next) && input.min_v && !isFormula(input.min_v)) next[input.key] = input.min_v
      return next
    })
  }, [profile.inputs])
  return (
    <aside aria-label="Try it" className="space-y-4 rounded-xl border bg-card p-4 lg:sticky lg:top-4">
      <h2 className="flex items-center gap-2 font-semibold">
        <FlaskConicalIcon className="size-4 text-primary" aria-hidden /> Try it
      </h2>
      <p className="text-sm text-muted-foreground">As if it were in a project with these values. Nothing is saved.</p>
      {[
        ...profile.params.map((param) => ({ key: param.key, label: param.label || param.key, placeholder: param.default || 'default', values: params, set: setParams })),
        ...profile.inputs.map((input) => ({ key: input.key, label: `Voltage at ${input.label || input.key}`, placeholder: 'not on a rail', values: inputs, set: setInputs })),
        ...profile.outputs.map((output) => ({ key: output.key, label: `Drawn from ${output.label || output.key}`, placeholder: '0 mA', values: outputs, set: setOutputs })),
      ].map(({ key, label, placeholder, values, set }) => (
        <FieldInput key={`${label} ${key}`} label={label} placeholder={placeholder} value={values[key] ?? ''} onChange={(value) => set({ ...values, [key]: value })} />
      ))}
      <Problem error={error} />
      {data && (
        <div className="space-y-3 border-t pt-3 text-sm">
          {profile.inputs.map(({ key, label }) => (
            <Result key={key} title={label || key} rows={[['Draws', data.inputs[key]?.current], ['Asleep', data.inputs[key]?.sleep_current], ['Active', data.inputs[key]?.active_percent && `${data.inputs[key].active_percent}`]]} />
          ))}
          {profile.outputs.map(({ key, label }) => (
            <Result key={key} title={label || key} rows={[['Gives', data.outputs[key]?.voltage], ['At most', data.outputs[key]?.max_current], ['Efficiency', data.outputs[key]?.efficiency]]} />
          ))}
          {data.companions.length > 0 && (
            <div>
              <p className="font-medium">The script adds</p>
              <ul className="text-muted-foreground">
                {data.companions.map((companion, index) => (
                  <li key={index}>
                    {companion.quantity} × {companion.type.replace(/s$/, '').toLowerCase()} {companion.name}: {companion.purpose}
                  </li>
                ))}
              </ul>
            </div>
          )}
          {[...data.problems.map((text) => ['problem', text]), ...data.warnings.map((text) => ['warning', text])].map(([kind, text]) => (
            <p key={text} className={cn('flex items-start gap-1.5', kind === 'problem' ? 'text-destructive' : 'text-warning')}>
              <TriangleAlertIcon className="mt-0.5 size-4 shrink-0" aria-hidden /> {text}
            </p>
          ))}
          {!data.problems.length && !data.warnings.length && (
            <Badge variant="secondary" className="text-success">
              <CheckIcon /> No problems
            </Badge>
          )}
        </div>
      )}
    </aside>
  )
}

function Result({ title, rows }: { title: string; rows: [string, string | null | undefined][] }) {
  const shown = rows.filter(([, value]) => value)
  return (
    <div>
      <p className="font-medium wrap-anywhere">{title}</p>
      {shown.length ? (
        <dl className="grid grid-cols-[auto_1fr] gap-x-3 text-muted-foreground">
          {shown.map(([label, value]) => (
            <div key={label} className="contents">
              <dt>{label}</dt>
              <dd className="text-right text-foreground tabular-nums">{value}</dd>
            </div>
          ))}
        </dl>
      ) : (
        <p className="text-muted-foreground">Nothing is known yet.</p>
      )}
    </div>
  )
}
