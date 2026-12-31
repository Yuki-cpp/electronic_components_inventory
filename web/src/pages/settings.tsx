import { useQuery, useQueryClient } from '@tanstack/react-query'
import { cn } from 'cn'
import { CheckIcon } from 'lucide-react'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Link, useLocation, useNavigate } from 'react-router'
import { toast } from 'sonner'

import { BusyButton, ConfirmDialog, LoadingRows, OutLink, Page, PageHeader, Problem, Segmented } from '@/components/common'
import { ExportDialog } from '@/components/export-parts'
import { LabeledField } from '@/components/part-fields'
import { ProviderLogo, type Provider } from '@/components/provider-logo'
import { showTime } from '@/components/stock-history'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Switch } from '@/components/ui/switch'
import { downloadFile, errorMessages, request } from '@/lib/api'
import { useApp, useChange, useRestore, useSession } from '@/lib/queries'
import { count, fileSize, joinNames, openTo } from '@/lib/text'
import { LOOKS, THEMES, useIsDark, useLook, useTheme, type Look } from '@/lib/theme'
import type { Agent, Backup, DeletedPart, Session, Settings } from '@/lib/types'

interface Reply {
  message: string
  problem?: string
}

const report = ({ message, problem }: Reply) => {
  toast.success(message)
  if (problem) toast.warning(problem, { duration: 15_000 })
}

const send = (path: string, method: string, body?: unknown) =>
  request<Reply>(`settings/${path}`, { method, ...(body !== undefined && { body }) })

// Other pages lead to a single setting, so each tab knows what is in it.
const TABS = [
  { key: 'access', label: 'Access', settings: ['password', 'network'], isManaged: true },
  {
    key: 'suppliers',
    label: 'Suppliers',
    settings: ['digikey', 'digikey-lists', 'mouser', 'lcsc', 'kicad-sources', 'kicad-files'],
    isManaged: true,
  },
  { key: 'inventory', label: 'Data', settings: ['lists', 'datasheets', 'deleted', 'backups', 'data', 'reset'] },
  { key: 'agents', label: 'Agents', settings: ['ai-agents'], isManaged: true },
  { key: 'appearance', label: 'Appearance', settings: ['theme', 'look'] },
  { key: 'find-button', label: 'Find', settings: ['find'], isManaged: true },
]

export function SettingsPage() {
  const { can_manage, is_server } = useApp()
  const { data: session } = useSession()
  const { hash } = useLocation()
  const navigate = useNavigate()
  const wanted = hash.slice(1)
  const tabs = TABS.filter((tab) => can_manage || !tab.isManaged)
  const tab = tabs.find(({ key, settings }) => key === wanted || settings.includes(wanted)) ?? tabs[0]
  const { data, error } = useQuery({
    queryKey: ['settings'],
    queryFn: () => request<Settings>('settings'),
    enabled: can_manage,
  })
  const isLoaded = !!data
  useEffect(() => {
    if (hash && (isLoaded || !can_manage)) document.getElementById(hash.slice(1))?.scrollIntoView()
  }, [hash, isLoaded, can_manage])
  return (
    <Page className="max-w-3xl">
      <PageHeader title="Settings" />
      {!can_manage && (
        <p className="rounded-lg border bg-muted/30 p-4 text-sm text-muted-foreground">
          The supplier keys, the password, the network access, the agents, the Find button, backups, files of parts and the reset are only on the computer that runs the app.
        </p>
      )}
      <Problem error={error} />
      {can_manage && !data && !error && <LoadingRows label="Loading the settings" />}
      <Tabs value={tab.key} onValueChange={(key) => navigate(`#${key}`, { replace: true })} className="gap-6">
        <div className="max-w-full overflow-x-auto">
          <TabsList aria-label="Settings" className="pointer-coarse:h-11!">
            {tabs.map(({ key, label }) => (
              <TabsTrigger key={key} value={key}>
                {label}
              </TabsTrigger>
            ))}
          </TabsList>
        </div>
        {data && session && (
          <>
            <TabsContent value="access" className="space-y-6">
              <Password session={session} />
              {is_server ? (
                <ServerNetwork hasPassword={session.has_password} />
              ) : (
                // A new key shows a saved choice the way the app understood it.
                <Network key={`${data.network.address} ${data.network.clients}`} network={data.network} hasPassword={session.has_password} />
              )}
            </TabsContent>
            <TabsContent value="suppliers">
              <Providers data={data} wanted={wanted} />
            </TabsContent>
            <TabsContent value="agents">
              <Agents networkUrl={data.network.urls[0]} />
            </TabsContent>
            <TabsContent value="find-button">
              <Find url={data.find.url} />
            </TabsContent>
          </>
        )}
        <TabsContent value="inventory" className="space-y-6">
          <Lists />
          <Datasheets />
          {!can_manage && <KicadFiles />}
          <Deleted />
          {data && (
            <>
              <Backups />
              <PartsFile />
              <DataFolder folder={data.data_folder} copiedFrom={data.copied_from} />
              <Reset word={data.reset_word} />
            </>
          )}
        </TabsContent>
        <TabsContent value="appearance">
          <Appearance />
        </TabsContent>
      </Tabs>
    </Page>
  )
}

function Setting({
  id,
  title,
  text,
  action,
  children,
}: {
  id: string
  title: string
  text?: ReactNode
  action?: ReactNode
  children?: ReactNode
}) {
  return (
    <section id={id} aria-label={title} className="scroll-mt-20 md:scroll-mt-6">
      <Card>
        <CardHeader>
          <CardTitle>
            <h2>{title}</h2>
          </CardTitle>
          {text && <CardDescription>{text}</CardDescription>}
          {action && <CardAction>{action}</CardAction>}
        </CardHeader>
        {children && <CardContent className="space-y-5 text-sm">{children}</CardContent>}
      </Card>
    </section>
  )
}

function Appearance() {
  const { theme, setTheme } = useTheme()
  const { look, setLook, colorOf, setColor } = useLook()
  const isDark = useIsDark()
  return (
    <div className="space-y-6">
      <Setting id="theme" title="Light or dark" text="This is only for the browser you use now.">
        <Segmented label="Light or dark" value={theme} options={THEMES} onChange={setTheme} />
      </Setting>
      <Setting id="look" title="Look" text="The colors, shapes and font of the app. Each look has a light and a dark version.">
        <div role="radiogroup" aria-label="Look" className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {LOOKS.map((option) => {
            const isChosen = look === option.value
            const color = colorOf(option.value)
            return (
              <div
                key={option.value}
                className={cn('flex flex-col rounded-lg border transition-colors', isChosen && 'border-primary bg-primary/5 ring-1 ring-primary')}
              >
                <button
                  type="button"
                  role="radio"
                  aria-checked={isChosen}
                  onClick={() => setLook(option.value)}
                  className="flex flex-1 flex-col gap-3 rounded-lg p-3 text-left hover:bg-muted/60 focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none"
                >
                  <LookPreview look={option.value} color={color} isDark={isDark} />
                  <span className="min-w-0 space-y-0.5">
                    <span className="flex items-center gap-1.5 font-medium">
                      {option.label}
                      {isChosen && <CheckIcon className="size-4 text-primary" aria-label="Chosen" />}
                    </span>
                    <span className="block text-xs text-muted-foreground">{option.text}</span>
                  </span>
                </button>
                {option.colors && (
                  <div role="group" aria-label={`Colors of ${option.label}`} className="flex flex-wrap gap-1.5 px-3 pb-3">
                    {option.colors.map(({ value, label, swatch }, index) => (
                      <button
                        key={value}
                        type="button"
                        title={label}
                        aria-label={`${option.label} in ${label.toLowerCase()}`}
                        aria-pressed={isChosen && (color || option.colors![0].value) === value}
                        onClick={() => setColor(option.value, index ? value : '')}
                        className="grid size-7 place-items-center rounded-full border-2 border-transparent outline-none hover:border-border focus-visible:ring-[3px] focus-visible:ring-ring/50 aria-pressed:border-foreground pointer-coarse:size-10"
                      >
                        <span className="size-4.5 rounded-full border border-foreground/20 pointer-coarse:size-7" style={{ background: swatch }} />
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )
          })}
        </div>
      </Setting>
    </div>
  )
}

/** A small piece of a page in that look. looks.css also shapes it. */
function LookPreview({ look, color, isDark }: { look: Look; color: string; isDark: boolean }) {
  return (
    <span aria-hidden data-look={look} data-color={color || undefined} className={cn('look-preview block w-full overflow-hidden rounded-md border bg-background p-3 font-sans text-foreground', isDark && 'dark')}>
      <span className="look-card flex items-center justify-between gap-3 rounded-lg border bg-card p-2.5">
        <span className="min-w-0">
          <span className="block text-sm font-semibold">10 kΩ</span>
          <span className="block text-xs text-muted-foreground">480 in stock</span>
        </span>
        <span className="look-button rounded-md bg-primary px-2.5 py-1 text-xs font-medium text-primary-foreground">Add</span>
      </span>
    </span>
  )
}

function Find({ url }: { url: string }) {
  const [address, setAddress] = useState(url)
  const save = useChange((next: string) => send('find', 'PUT', { url: next }), {
    quiet: true,
    onSuccess: report,
  })
  const test = useChange(() => request<Reply>('find', { method: 'POST', body: { location: 'Test' } }), { onSuccess: report })
  return (
    <Setting
      id="find"
      title="Find button"
      text="For your own device or home automation, such as lights on your drawers. Every part with a storage location gets a Find button, which calls this address."
    >
      <form
        className="space-y-5"
        onSubmit={(event) => {
          event.preventDefault()
          save.mutate(address)
        }}
      >
        <Problem error={save.error} />
        <LabeledField label="Address to call">
          {(id) => (
            <Input
              id={id}
              type="url"
              autoComplete="off"
              placeholder="http://192.168.1.50/find"
              value={address}
              onChange={(event) => setAddress(event.target.value)}
            />
          )}
        </LabeledField>
        <div className="flex flex-wrap gap-2">
          <BusyButton type="submit" busy={save.isPending} disabled={address.trim() === url}>
            Save
          </BusyButton>
          {url && (
            <BusyButton variant="outline" busy={test.isPending} onClick={() => test.mutate()}>
              Try it
            </BusyButton>
          )}
        </div>
        <Note>
          The app sends a POST request with JSON, such as{' '}
          <code className="font-mono wrap-anywhere">
            {'{"part": "SS14", "description": "…", "location": "Drawer A15", "quantity": 36}'}
          </code>
          . From the page of storage locations, it sends only the location. Nothing is sent until you press the button. Leave the
          address empty to remove the button.
        </Note>
      </form>
    </Setting>
  )
}

const Note = ({ children }: { children: ReactNode }) => <p className="text-xs text-muted-foreground">{children}</p>

const Steps = ({ children }: { children: ReactNode }) => (
  <ol className="list-decimal space-y-1.5 pl-5 text-muted-foreground">{children}</ol>
)

/** Turning the password on or off changes what the whole app shows, so it asks again who is signed in. */
function usePasswordSwitch(path: string, onDone?: () => void) {
  const client = useQueryClient()
  return useChange((body: Record<string, string>) => request<Reply>(path, { method: 'POST', body }), {
    quiet: true,
    onSuccess: async (reply) => {
      report(reply)
      onDone?.()
      await client.refetchQueries({ queryKey: ['session'] })
    },
  })
}

const Password = ({ session }: { session: Session }) =>
  session.has_password ? <ChangePassword session={session} /> : <ChoosePassword session={session} />

function ChoosePassword({ session }: { session: Session }) {
  const [password, setPassword] = useState('')
  const [repeated, setRepeated] = useState('')
  const [isDifferent, setIsDifferent] = useState(false)
  const turnOn = usePasswordSwitch('session/setup')
  const fields = [
    ['New password', password, setPassword],
    ['New password again', repeated, setRepeated],
  ] as const
  return (
    <Setting id="password" title="Password" text={`The app has no password. ${openTo(session)}`}>
      <form
        className="space-y-5"
        onSubmit={(event) => {
          event.preventDefault()
          setIsDifferent(password !== repeated)
          if (password === repeated) turnOn.mutate({ password })
        }}
      >
        <Problem error={isDifferent ? ['The two passwords are not the same.'] : turnOn.error} />
        <input className="hidden" name="username" autoComplete="username" value="inventory" readOnly />
        <div className="grid gap-5 sm:grid-cols-2">
          {fields.map(([label, value, setValue]) => (
            <LabeledField key={label} label={label}>
              {(id) => (
                <Input
                  id={id}
                  type="password"
                  autoComplete="new-password"
                  required
                  minLength={session.min_password}
                  value={value}
                  onChange={(event) => setValue(event.target.value)}
                />
              )}
            </LabeledField>
          ))}
        </div>
        <BusyButton type="submit" busy={turnOn.isPending}>
          Turn on the password
        </BusyButton>
        <Note>Use at least {session.min_password} characters. Every other device then has to sign in.</Note>
      </form>
    </Setting>
  )
}

function TurnPasswordOff({ session, onClose }: { session: Session; onClose: () => void }) {
  const [current, setCurrent] = useState('')
  const turnOff = usePasswordSwitch('session/password/off', onClose)
  return (
    <Dialog open onOpenChange={(isOpen) => !isOpen && !turnOff.isPending && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Turn off the password?</DialogTitle>
          <DialogDescription>{openTo(session)} You can turn it on again here.</DialogDescription>
        </DialogHeader>
        <form
          className="space-y-5"
          onSubmit={(event) => {
            event.preventDefault()
            turnOff.mutate({ current })
          }}
        >
          <Problem error={turnOff.error} />
          <input className="hidden" name="username" autoComplete="username" value="inventory" readOnly />
          <LabeledField label="Current password">
            {(id) => (
              <Input
                id={id}
                type="password"
                autoComplete="current-password"
                required
                value={current}
                onChange={(event) => setCurrent(event.target.value)}
              />
            )}
          </LabeledField>
          <DialogFooter>
            <Button type="button" variant="outline" disabled={turnOff.isPending} onClick={onClose}>
              Cancel
            </Button>
            <BusyButton type="submit" variant="destructive" busy={turnOff.isPending}>
              Turn off
            </BusyButton>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

function ChangePassword({ session }: { session: Session }) {
  const [isTurningOff, setIsTurningOff] = useState(false)
  const [current, setCurrent] = useState('')
  const [password, setPassword] = useState('')
  const change = useChange(
    () => request<Reply>('session/password', { method: 'POST', body: { current, password } }),
    {
      quiet: true,
      onSuccess: (reply) => {
        report(reply)
        setCurrent('')
        setPassword('')
      },
    },
  )
  const signOut = useChange(() => request<Reply>('session/sign-out-others', { method: 'POST', body: {} }), {
    onSuccess: report,
  })
  return (
    <Setting
      id="password"
      title="Password"
      text="It is needed to open the app on any device. A new one signs out all other devices."
    >
      <form
        className="space-y-5"
        onSubmit={(event) => {
          event.preventDefault()
          change.mutate()
        }}
      >
        <Problem error={change.error} />
        <input className="hidden" name="username" autoComplete="username" value="inventory" readOnly />
        <div className="grid gap-5 sm:grid-cols-2">
          <LabeledField label="Current password">
            {(id) => (
              <Input
                id={id}
                type="password"
                autoComplete="current-password"
                required
                value={current}
                onChange={(event) => setCurrent(event.target.value)}
              />
            )}
          </LabeledField>
          <LabeledField label="New password">
            {(id) => (
              <Input
                id={id}
                type="password"
                autoComplete="new-password"
                required
                minLength={session.min_password}
                value={password}
                onChange={(event) => setPassword(event.target.value)}
              />
            )}
          </LabeledField>
        </div>
        <div className="flex flex-wrap gap-2">
          <BusyButton type="submit" busy={change.isPending}>
            Change password
          </BusyButton>
          <BusyButton variant="outline" busy={signOut.isPending} onClick={() => signOut.mutate()}>
            Sign out all other devices
          </BusyButton>
          <Button type="button" variant="outline" onClick={() => setIsTurningOff(true)}>
            Turn off the password
          </Button>
        </div>
      </form>
      {isTurningOff && <TurnPasswordOff session={session} onClose={() => setIsTurningOff(false)} />}
    </Setting>
  )
}

interface NewAgent extends Reply {
  name: string
  key: string
}

function Agents({ networkUrl }: { networkUrl?: string }) {
  const [name, setName] = useState('')
  const [added, setAdded] = useState<NewAgent>()
  const [removing, setRemoving] = useState<Agent>()
  const { data, error } = useQuery({
    queryKey: ['agents'],
    queryFn: () => request<{ agents: Agent[]; path: string; max_name: number }>('agents'),
  })
  const add = useChange(() => request<NewAgent>('agents', { method: 'POST', body: { name } }), {
    quiet: true,
    onSuccess: (reply) => {
      setAdded(reply)
      setName('')
    },
  })
  const allow = useChange(
    ({ id, can_change_stock }: Agent) =>
      request<Reply>(`agents/${id}`, { method: 'PATCH', body: { can_change_stock: !can_change_stock } }),
    { onSuccess: report },
  )
  const remove = useChange((id: number) => request<Reply>(`agents/${id}`, { method: 'DELETE' }), {
    onSuccess: (reply) => {
      report(reply)
      if (added?.name === removing?.name) setAdded(undefined)
      setRemoving(undefined)
    },
  })
  return (
    <Setting
      id="ai-agents"
      title="AI agents"
      text="Let an agent such as Claude Code look through your inventory, plan projects with the parts you own and fill the refill list."
    >
      <Problem error={error} />
      {!!data?.agents.length && (
        <ul className="divide-y rounded-lg border" aria-label="Agents">
          {data.agents.map((agent) => (
            <li key={agent.id} className="flex flex-wrap items-center gap-x-4 gap-y-3 p-3">
              <div className="min-w-0 flex-1 basis-40">
                <p className="font-medium wrap-anywhere">{agent.name}</p>
                <p className="text-xs text-muted-foreground">
                  {agent.used_at ? `Last used ${showTime(agent.used_at)}` : 'Not used yet'}
                </p>
              </div>
              <label className="flex items-center gap-2 text-muted-foreground">
                <Switch
                  aria-label={`${agent.name} may change the stock`}
                  checked={agent.can_change_stock}
                  disabled={allow.isPending}
                  onCheckedChange={() => allow.mutate(agent)}
                />
                May change the stock
              </label>
              <Button variant="outline" size="sm" aria-label={`Remove ${agent.name}`} onClick={() => setRemoving(agent)}>
                Remove
              </Button>
            </li>
          ))}
        </ul>
      )}
      {added && data && <NewKey agent={added} path={data.path} networkUrl={networkUrl} onClose={() => setAdded(undefined)} />}
      <form
        className="space-y-5"
        onSubmit={(event) => {
          event.preventDefault()
          add.mutate()
        }}
      >
        <Problem error={add.error} />
        <div className="flex flex-wrap items-end gap-3">
          <LabeledField label="Name of the agent" className="min-w-52 flex-1">
            {(id) => (
              <Input
                id={id}
                required
                autoComplete="off"
                placeholder="Claude Code"
                maxLength={data?.max_name}
                value={name}
                onChange={(event) => setName(event.target.value)}
              />
            )}
          </LabeledField>
          <BusyButton type="submit" busy={add.isPending}>
            Add agent
          </BusyButton>
        </div>
      </form>
      <Note>
        Each agent gets its own key. With it, the agent can read your parts, orders, datasheets and projects, and change projects
        and the refill list. It can also fill in the datasheet values and companion parts of a part, which are marked until you
        have checked them. It never sees your password or your supplier keys, and it cannot order anything. With “May change the
        stock”, its changes are in the part’s stock history with its name, and you can undo them. What an agent reads goes to the
        company that runs its AI model.
      </Note>
      <ConfirmDialog
        open={!!removing}
        title={`Remove ${removing?.name}?`}
        text="Its key stops working at once. What it added or changed stays."
        action="Remove"
        busy={remove.isPending}
        onConfirm={() => removing && remove.mutate(removing.id)}
        onClose={() => setRemoving(undefined)}
      />
    </Setting>
  )
}

function NewKey({
  agent,
  path,
  networkUrl,
  onClose,
}: {
  agent: NewAgent
  path: string
  networkUrl?: string
  onClose: () => void
}) {
  const address = location.origin + path
  const command = `claude mcp add --scope user --transport http inventory ${address} --header "Authorization: Bearer ${agent.key}"`
  return (
    <section aria-label={`Connect ${agent.name}`} className="space-y-4 rounded-lg border bg-muted/30 p-4">
      <p className="font-medium">
        Connect {agent.name} now. Its key is only shown this once.
      </p>
      <CopyText label="For Claude Code, run this in a terminal" text={command} />
      <CopyText label="For other agents, the address (MCP over HTTP)" text={address} />
      <CopyText label="and the header" text={`Authorization: Bearer ${agent.key}`} />
      {networkUrl && !address.startsWith(networkUrl) && (
        <Note>
          If the agent runs on another computer in your network, use the address{' '}
          <code className="font-mono wrap-anywhere">{networkUrl.replace(/\/$/, '') + path}</code> instead.
        </Note>
      )}
      <Button variant="outline" size="sm" onClick={onClose}>
        Done
      </Button>
    </section>
  )
}

function CopyText({ label, text }: { label: string; text: string }) {
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text)
      toast.success('Copied.')
    } catch {
      toast.error('The browser did not allow copying. Select the text instead.')
    }
  }
  return (
    <div className="space-y-1.5">
      <p className="text-muted-foreground">{label}:</p>
      <div className="flex items-start gap-2">
        <code className="min-w-0 flex-1 rounded border bg-background px-2 py-1.5 font-mono text-xs wrap-anywhere select-all">
          {text}
        </code>
        {/* Browsers only allow it on this computer or over HTTPS. */}
        {'clipboard' in navigator && (
          <Button variant="outline" size="sm" aria-label={`Copy: ${label}`} onClick={copy}>
            Copy
          </Button>
        )}
      </div>
    </div>
  )
}

const ANY = ''
const OTHER = 'other'

function Network({ network, hasPassword }: { network: Settings['network']; hasPassword: boolean }) {
  const { own, is_on: isOn } = network
  const [address, setAddress] = useState(network.address)
  // One of the computer's own ranges, any device, or a range typed by the user.
  const [range, setRange] = useState(
    !network.clients || own.some((one) => one.range === network.clients) ? network.clients : OTHER,
  )
  const [typed, setTyped] = useState(network.clients)
  const clients = range === OTHER ? typed : range
  const change = useChange(
    (is_open: boolean) => send('network', 'PUT', is_open ? { is_open, address, clients } : { is_open }),
    { quiet: true, onSuccess: report },
  )
  const ranges = own.filter(
    (one, index) =>
      (!address || one.address === address || one.range === range) &&
      own.findIndex(({ range: other }) => other === one.range) === index,
  )
  const isChanged = address !== network.address || clients !== network.clients
  return (
    <Setting
      id="network"
      title="Open on other devices"
      text={
        !isOn
          ? `Only this computer can open the app. Turn this on to use it on your phone, too.${hasPassword ? '' : ' Other devices then need no password.'}`
          : network.urls.length > 0
            ? `${network.clients ? `Devices in ${network.clients}` : 'Devices on your local network'} can open the app${hasPassword ? ' and sign in' : ' without a password'}. Enter this address there:`
            : 'Other devices cannot open the app at the moment.'
      }
      action={
        <Switch
          aria-label="Open on other devices"
          checked={change.isPending ? change.variables : isOn}
          disabled={change.isPending}
          onCheckedChange={(isOpen) => change.mutate(isOpen)}
        />
      }
    >
      {isOn && network.problem && <Problem error={[network.problem]} />}
      {isOn && !network.problem && (
        <>
          <ul className="space-y-1">
            {network.urls.map((url) => (
              <li key={url}>
                <code className="rounded bg-muted px-2 py-1 font-mono text-sm select-all">{url}</code>
              </li>
            ))}
            {!network.urls.length && <li>No network was found. Connect this computer to one and reload this page.</li>}
          </ul>
          {network.urls.length > 1 && (
            <p className="text-muted-foreground">
              This computer is on several networks. If the first address does not work, try the others.
            </p>
          )}
          <p className="text-muted-foreground">
            If Windows asks, allow access on <b>private networks</b>. The app only answers while it is running on this computer.
          </p>
        </>
      )}
      <form
        className="space-y-5"
        onSubmit={(event) => {
          event.preventDefault()
          change.mutate(true)
        }}
      >
        <Problem error={change.error} />
        <div className="grid gap-5 sm:grid-cols-2">
          <LabeledField label="Address of this computer">
            {(id) => (
              <NativeSelect
                id={id}
                value={address}
                onChange={(event) => {
                  const chosen = event.target.value
                  setAddress(chosen)
                  // Most likely, only the devices next to that address should get in.
                  if (range !== OTHER) setRange(own.find((one) => one.address === chosen)?.range ?? ANY)
                }}
              >
                <NativeSelectOption value="">All addresses</NativeSelectOption>
                {own.map((one) => (
                  <NativeSelectOption key={one.address} value={one.address}>
                    {one.address} ({one.name})
                  </NativeSelectOption>
                ))}
                {network.address && !own.some((one) => one.address === network.address) && (
                  <NativeSelectOption value={network.address}>{network.address} (not available now)</NativeSelectOption>
                )}
              </NativeSelect>
            )}
          </LabeledField>
          <LabeledField label="Devices that may connect">
            {(id) => (
              <NativeSelect id={id} value={range} onChange={(event) => setRange(event.target.value)}>
                <NativeSelectOption value={ANY}>Any on a local network</NativeSelectOption>
                {ranges.map((one) => (
                  <NativeSelectOption key={one.range} value={one.range}>
                    Only {one.range} ({one.name})
                  </NativeSelectOption>
                ))}
                <NativeSelectOption value={OTHER}>Another range</NativeSelectOption>
              </NativeSelect>
            )}
          </LabeledField>
          {range === OTHER && (
            <div className="space-y-2 sm:col-span-2">
              <LabeledField label="Range of devices">
                {(id) => (
                  <Input
                    id={id}
                    required
                    autoComplete="off"
                    placeholder="192.168.1.0/24"
                    value={typed}
                    onChange={(event) => setTyped(event.target.value)}
                  />
                )}
              </LabeledField>
              <Note>
                Enter a range as 192.168.1.0/24 or 192.168.1.0/255.255.255.0, which both mean 192.168.1.0 to 192.168.1.255, or
                the address of a single device. Separate several with commas.
              </Note>
            </div>
          )}
        </div>
        {isOn && (
          <BusyButton type="submit" busy={change.isPending} disabled={!isChanged && !network.problem}>
            {network.problem && !isChanged ? 'Try again' : 'Save'}
          </BusyButton>
        )}
      </form>
      <Note>
        This computer can always open the app, whatever you choose here.{' '}
        {hasPassword
          ? 'Other devices need your password.'
          : 'Other devices need no password, so choose above which ones may connect, or turn on the password.'}{' '}
        The connection is not encrypted, so someone who can record the traffic of your network could read
        {hasPassword && ' the password and'} your data. Use this only on a network you trust, such as
        your own at home.
      </Note>
    </Setting>
  )
}

function ServerNetwork({ hasPassword }: { hasPassword: boolean }) {
  return (
    <Setting
      id="network"
      title="Open on other devices"
      text={`The app runs as a server, so every device that can reach it on your network can open it${hasPassword ? ' and sign in' : ' without a password'}.`}
    >
      <p className="text-muted-foreground">
        With Docker, choose the address it listens on in <b>compose.yaml</b>. Put the address of the machine in front of the port,
        such as <code className="font-mono">"192.168.1.20:8765:8765"</code>, and start the container again.
      </p>
      <Note>
        A range of devices cannot be chosen here. In a container, all devices can seem to have the same address, so the app could
        not tell them apart. Use the firewall of your network for that.
      </Note>
    </Setting>
  )
}

type ProviderKey = 'digikey' | 'mouser' | 'lcsc' | 'kicad'

/** One tab for each supplier, with its mark and whether it is ready, so that its settings are not in a long page. */
function Providers({ data, wanted }: { data: Settings; wanted: string }) {
  const { digikey, mouser, lcsc } = data
  const navigate = useNavigate()
  const providers: { key: ProviderKey; logo: Provider; name: string; state: string; tone: 'on' | 'off' | 'half'; settings: string[] }[] = [
    {
      key: 'digikey',
      logo: 'digikey',
      name: 'DigiKey',
      state: !digikey.is_on ? 'Off' : digikey.client_id ? 'Connected' : 'Needs a key',
      tone: !digikey.is_on ? 'off' : digikey.client_id ? 'on' : 'half',
      settings: ['digikey', 'digikey-lists'],
    },
    {
      key: 'mouser',
      logo: 'mouser',
      name: 'Mouser',
      state: !mouser.is_on ? 'Off' : mouser.has_search_key ? 'Connected' : 'Needs a key',
      tone: !mouser.is_on ? 'off' : mouser.has_search_key ? 'on' : 'half',
      settings: ['mouser'],
    },
    { key: 'lcsc', logo: 'lcsc', name: 'LCSC', state: lcsc.is_on ? 'On' : 'Off', tone: lcsc.is_on ? 'on' : 'off', settings: ['lcsc'] },
    { key: 'kicad', logo: 'kicad', name: 'KiCad files', state: 'PartReel and EasyEDA', tone: 'on', settings: ['kicad-sources', 'kicad-files'] },
  ]
  const chosen = providers.find(({ settings }) => settings.includes(wanted)) ?? providers[0]
  const dots = { on: 'bg-success', half: 'bg-warning', off: 'bg-muted-foreground/40' }
  return (
    <Tabs
      value={chosen.key}
      onValueChange={(key) => navigate(`#${key === 'kicad' ? 'kicad-sources' : key}`, { replace: true })}
      orientation="vertical"
      className="flex-col gap-6 md:flex-row"
    >
      <TabsList
        aria-label="Suppliers"
        className="grid h-auto! w-full grid-cols-2 gap-1 bg-transparent p-0 md:flex md:w-56 md:shrink-0 md:flex-col md:items-stretch md:self-start"
      >
        {providers.map((provider) => (
          <TabsTrigger
            key={provider.key}
            value={provider.key}
            className="h-auto min-w-0 flex-none justify-start gap-3 rounded-lg border border-transparent px-3 py-2 text-left whitespace-normal data-[state=active]:border-border data-[state=active]:bg-card data-[state=active]:shadow-sm"
          >
            <ProviderLogo provider={provider.logo} />
            <span className="grid min-w-0 leading-tight">
              <span className="truncate font-medium">{provider.name}</span>
              <span className="flex min-w-0 items-center gap-1.5 text-xs font-normal text-muted-foreground">
                <span aria-hidden className={cn('size-1.5 shrink-0 rounded-full', dots[provider.tone])} />
                <span className="truncate">{provider.state}</span>
              </span>
            </span>
          </TabsTrigger>
        ))}
      </TabsList>
      <div className="min-w-0 flex-1">
        <TabsContent value="digikey" className="space-y-6">
          <Digikey digikey={digikey} />
        </TabsContent>
        <TabsContent value="mouser">
          <Mouser mouser={mouser} />
        </TabsContent>
        <TabsContent value="lcsc">
          <Lcsc lcsc={lcsc} />
        </TabsContent>
        <TabsContent value="kicad" className="space-y-6">
          <KicadSources />
          <KicadFiles />
        </TabsContent>
      </div>
    </Tabs>
  )
}

function KicadSources() {
  return (
    <Setting
      id="kicad-sources"
      title="PartReel and EasyEDA"
      text="Where the app looks for the symbol, footprint and 3D model of a part. Neither needs a key."
    >
      <div className="grid gap-3 sm:grid-cols-2">
        {(
          [
            ['partreel', 'PartReel', 'An open registry of KiCad files, for parts with a manufacturer part number.', 'https://partreel.com'],
            ['easyeda', 'EasyEDA', 'The files of LCSC parts, which the app turns into KiCad files.', 'https://easyeda.com'],
          ] as const
        ).map(([logo, name, text, url]) => (
          <div key={logo} className="flex items-start gap-3 rounded-lg border p-3">
            <ProviderLogo provider={logo} />
            <div className="min-w-0 space-y-1">
              <p className="font-medium">
                <OutLink href={url}>{name}</OutLink>
              </p>
              <p className="text-xs text-muted-foreground">{text}</p>
            </div>
          </div>
        ))}
      </div>
    </Setting>
  )
}

function SupplierSwitch({ supplier, name, isOn }: { supplier: string; name: string; isOn: boolean }) {
  const change = useChange((is_on: boolean) => send('suppliers', 'PUT', { supplier, is_on }), { onSuccess: report })
  return (
    <Switch
      aria-label={`Use ${name}`}
      checked={change.isPending ? change.variables : isOn}
      disabled={change.isPending}
      onCheckedChange={(checked) => change.mutate(checked)}
    />
  )
}

const Connected = ({ children = 'Connected' }: { children?: ReactNode }) => (
  <Badge variant="secondary" className="text-success">
    {children}
  </Badge>
)

function Digikey({ digikey }: { digikey: Settings['digikey'] }) {
  const isConnected = !!digikey.client_id
  const [clientId, setClientId] = useState(digikey.client_id)
  const [secret, setSecret] = useState('')
  const save = useChange(() => send('digikey', 'PUT', { client_id: clientId, client_secret: secret }), {
    quiet: true,
    onSuccess: (reply) => {
      report(reply)
      setSecret('')
    },
  })
  const disconnect = useChange(() => send('digikey', 'DELETE'), {
    onSuccess: (reply) => {
      report(reply)
      setClientId('')
    },
  })
  const setSite = useChange((site: string) => send('prices', 'PUT', { site }), { onSuccess: report })
  return (
    <Setting
      id="digikey"
      title="DigiKey"
      text={
        !digikey.is_on
          ? `Off. The app does not use DigiKey.${isConnected ? ' Your key is kept.' : ''}`
          : isConnected
            ? 'Order imports get their part details and datasheets from DigiKey.'
            : 'This lets the app get part details and datasheets from DigiKey. You need a Client ID and Client Secret from your own DigiKey developer account.'
      }
      action={<SupplierSwitch supplier="digikey" name="DigiKey" isOn={digikey.is_on} />}
    >
      {digikey.is_on && (
        <>
          {isConnected ? (
            <Connected />
          ) : (
            <Steps>
              <li>
                Sign in at <OutLink href="https://developer.digikey.com">developer.digikey.com</OutLink> and create an
                organization if it asks for one.
              </li>
              <li>
                Create a <b>production</b> app and select the <b>Product Information</b> and <b>Order Status</b> APIs for it. Add{' '}
                <b>MyLists</b> to create DigiKey lists from the refill list.
              </li>
              <li>Copy the app's Client ID and Client Secret here.</li>
            </Steps>
          )}
          <form
            className="space-y-5"
            onSubmit={(event) => {
              event.preventDefault()
              save.mutate()
            }}
          >
            <Problem error={save.error} />
            <div className="grid gap-5 sm:grid-cols-2">
              <LabeledField label="Client ID">
                {(id) => (
                  <Input id={id} autoComplete="off" value={clientId} onChange={(event) => setClientId(event.target.value)} />
                )}
              </LabeledField>
              <LabeledField label="Client Secret">
                {(id) => (
                  <Input
                    id={id}
                    type="password"
                    autoComplete="off"
                    placeholder={isConnected ? 'Saved. Leave blank to keep it.' : ''}
                    value={secret}
                    onChange={(event) => setSecret(event.target.value)}
                  />
                )}
              </LabeledField>
            </div>
            <div className="flex flex-wrap gap-2">
              <BusyButton type="submit" busy={save.isPending}>
                {save.isPending ? 'Testing your key…' : 'Test and save'}
              </BusyButton>
              {isConnected && (
                <BusyButton variant="outline" busy={disconnect.isPending} onClick={() => disconnect.mutate()}>
                  Disconnect
                </BusyButton>
              )}
            </div>
            <Note>The key is stored unencrypted in the inventory file.</Note>
          </form>
          <div className="border-t pt-5">
            <LabeledField label="Your country on DigiKey, for prices" className="sm:max-w-xs">
              {(id) => (
                <NativeSelect
                  id={id}
                  value={setSite.isPending ? setSite.variables : digikey.site}
                  onChange={(event) => setSite.mutate(event.target.value)}
                >
                  {digikey.sites.map((site) => (
                    <NativeSelectOption key={site.key} value={site.key}>
                      {site.name} ({site.currency})
                    </NativeSelectOption>
                  ))}
                </NativeSelect>
              )}
            </LabeledField>
          </div>
          <DigikeyLists digikey={digikey} />
        </>
      )}
    </Setting>
  )
}

function DigikeyLists({ digikey }: { digikey: Settings['digikey'] }) {
  const [callback, setCallback] = useState(digikey.callback)
  const [accountId, setAccountId] = useState(digikey.account_id)
  const [address, setAddress] = useState('')
  const start = useChange(
    async () => {
      // Opened before asking, because browsers block a tab that opens later than the click.
      const tab = window.open('about:blank', '_blank')
      try {
        const { url } = await request<{ url: string }>('settings/account', {
          method: 'POST',
          body: { callback, account_id: accountId },
        })
        if (tab) {
          tab.opener = null
          tab.location.replace(url)
        }
      } catch (error) {
        tab?.close()
        throw error
      }
    },
    { quiet: true },
  )
  const finish = useChange(() => send('account/finish', 'POST', { address }), { quiet: true, onSuccess: report })
  const signOut = useChange(() => send('account', 'DELETE'), { onSuccess: report })
  const developer = <OutLink href="https://developer.digikey.com">developer.digikey.com</OutLink>
  return (
    <div id="digikey-lists" className="scroll-mt-20 space-y-4 border-t pt-5">
      <h3 className="font-medium">DigiKey account</h3>
      {!digikey.client_id ? (
        <p className="text-muted-foreground">
          Connect to DigiKey above first. Then you can sign in to your account, to import orders by their number and create
          DigiKey lists from the refill list.
        </p>
      ) : digikey.is_signed_in ? (
        <>
          <Connected>Signed in</Connected>
          <p className="text-muted-foreground">
            The app reads your orders with this sign-in when you <Link to="/import">import an order</Link> by its number, and
            the <Link to="/refill">refill list</Link> can create lists in your DigiKey account. If DigiKey refuses, add the{' '}
            <b>Order Status</b> or <b>MyLists</b> API to your app on {developer}, then sign out and in again.
          </p>
          <BusyButton variant="outline" busy={signOut.isPending} onClick={() => signOut.mutate()}>
            Sign out of DigiKey
          </BusyButton>
        </>
      ) : (
        <>
          <p className="text-muted-foreground">
            Orders and lists belong to your DigiKey account, so DigiKey asks you to sign in once. Without it, the app asks with its
            own key, and DigiKey may not show it your orders. Their PDFs always work.
          </p>
          <Steps>
            <li>
              On {developer}, open your production app. Add the <b>Order Status</b> and <b>MyLists</b> APIs, and copy its{' '}
              <b>OAuth Callback</b> into the field below.
            </li>
            <li>
              Click <b>Sign in on DigiKey</b> and allow access.
            </li>
            <li>
              Your browser then goes to that callback address. It may say that the page cannot be reached, which is fine. Copy the
              whole address from the address bar.
            </li>
            <li>
              Paste it below <b>within one minute</b> and click <b>Finish</b>.
            </li>
          </Steps>
          <form
            className="space-y-4"
            onSubmit={(event) => {
              event.preventDefault()
              start.mutate()
            }}
          >
            <Problem error={start.error} />
            <div className="grid gap-5 sm:grid-cols-2">
              <LabeledField label="OAuth Callback">
                {(id) => (
                  <Input id={id} required autoComplete="off" value={callback} onChange={(event) => setCallback(event.target.value)} />
                )}
              </LabeledField>
              <LabeledField label="Account ID, only if you have several" optional>
                {(id) => (
                  <Input
                    id={id}
                    inputMode="numeric"
                    pattern="[0-9]*"
                    autoComplete="off"
                    value={accountId}
                    onChange={(event) => setAccountId(event.target.value)}
                  />
                )}
              </LabeledField>
            </div>
            <BusyButton type="submit" busy={start.isPending}>
              Sign in on DigiKey
            </BusyButton>
          </form>
          <form
            className="space-y-4"
            onSubmit={(event) => {
              event.preventDefault()
              finish.mutate()
            }}
          >
            <Problem error={finish.error} />
            <div className="flex flex-wrap items-end gap-3">
              <LabeledField label="Address you were sent to" className="min-w-60 flex-1">
                {(id) => (
                  <Input
                    id={id}
                    required
                    autoComplete="off"
                    placeholder={`${callback}?code=…`}
                    value={address}
                    onChange={(event) => setAddress(event.target.value)}
                  />
                )}
              </LabeledField>
              <BusyButton type="submit" busy={finish.isPending}>
                Finish
              </BusyButton>
            </div>
          </form>
        </>
      )}
    </div>
  )
}

function Lcsc({ lcsc }: { lcsc: Settings['lcsc'] }) {
  return (
    <Setting
      id="lcsc"
      title="LCSC"
      text={
        lcsc.is_on
          ? 'The app can fill in parts from their number, read the labels on LCSC bags and import order files. No key is needed.'
          : 'Off. Turn it on to fill in parts from LCSC numbers and to import LCSC orders. No key is needed.'
      }
      action={<SupplierSwitch supplier="lcsc" name="LCSC" isOn={lcsc.is_on} />}
    >
      {lcsc.is_on && (
        <Note>
          Part details come from <OutLink href="https://jlcsearch.tscircuit.com/">JLCSearch</OutLink> and EasyEDA, which are not
          LCSC's official service and do not know every part. They have no datasheets or LCSC prices, so LCSC is not in the refill
          list.
        </Note>
      )}
    </Setting>
  )
}

function Mouser({ mouser }: { mouser: Settings['mouser'] }) {
  const { has_search_key: hasSearch, has_order_key: hasOrder } = mouser
  const [searchKey, setSearchKey] = useState('')
  const [orderKey, setOrderKey] = useState('')
  const save = useChange(() => send('mouser', 'PUT', { search_key: searchKey, order_key: orderKey }), {
    quiet: true,
    onSuccess: (reply) => {
      report(reply)
      setSearchKey('')
      setOrderKey('')
    },
  })
  const disconnect = useChange(() => send('mouser', 'DELETE'), { onSuccess: report })
  const keyInput = (value: string, onChange: (value: string) => void, isSaved: boolean) => (id: string) => (
    <Input
      id={id}
      type="password"
      autoComplete="off"
      placeholder={isSaved ? 'Saved. Leave blank to keep it.' : ''}
      value={value}
      onChange={(event) => onChange(event.target.value)}
    />
  )
  return (
    <Setting
      id="mouser"
      title="Mouser"
      text={
        !mouser.is_on
          ? `Off. Turn it on to look up parts, compare prices and create carts at Mouser.${hasSearch ? ' Your keys are kept.' : ''}`
          : !hasSearch
            ? 'Mouser uses keys instead of a sign-in. There are two, and each works only for its own part.'
            : hasOrder
              ? 'The app can look up parts, import orders and create carts.'
              : 'The app can look up parts. To import orders and create carts, add the second key.'
      }
      action={<SupplierSwitch supplier="mouser" name="Mouser" isOn={mouser.is_on} />}
    >
      {mouser.is_on && (
        <>
          {hasSearch && <Connected />}
          {!(hasSearch && hasOrder) && (
            <Steps>
              <li>
                Sign in to My Mouser and open the <OutLink href="https://www.mouser.com/api-hub/">Mouser API hub</OutLink>.
              </li>
              <li>
                Under <b>Search API</b>, request a key. It is for part details and prices.
              </li>
              <li>
                Under <b>Manage APIs</b>, get the key for <b>Cart, Order and Order History</b>. It is for carts and for importing
                orders, and Mouser may take a while to approve it. The app never places an order.
              </li>
              <li>Paste the keys here. You can leave the second one out.</li>
            </Steps>
          )}
          <form
            className="space-y-5"
            onSubmit={(event) => {
              event.preventDefault()
              save.mutate()
            }}
          >
            <Problem error={save.error} />
            <div className="grid gap-5 sm:grid-cols-2">
              <LabeledField label="Search API key">{keyInput(searchKey, setSearchKey, hasSearch)}</LabeledField>
              <LabeledField label="Cart and order key" optional>
                {keyInput(orderKey, setOrderKey, hasOrder)}
              </LabeledField>
            </div>
            <div className="flex flex-wrap gap-2">
              <BusyButton type="submit" busy={save.isPending}>
                {save.isPending ? 'Testing your keys…' : 'Test and save'}
              </BusyButton>
              {(hasSearch || hasOrder) && (
                <BusyButton variant="outline" busy={disconnect.isPending} onClick={() => disconnect.mutate()}>
                  Disconnect
                </BusyButton>
              )}
            </div>
            <Note>
              Prices are in the currency of your Mouser account. The keys are stored unencrypted in the inventory file.
            </Note>
          </form>
        </>
      )}
    </Setting>
  )
}

function Lists() {
  return (
    <Setting
      id="lists"
      title="Dropdown lists"
      text="Add, find and remove categories, sizes, storage locations, custom fields and LED colors."
    >
      <Button asChild variant="outline">
        <Link to="/settings/lists">Edit lists</Link>
      </Button>
    </Setting>
  )
}

function Datasheets() {
  const { ready, shops, datasheet_job: job } = useApp()
  const { data } = useQuery({
    queryKey: ['datasheets', job.running],
    queryFn: () => request<{ missing: number; with_link: number }>('datasheets'),
    // A short download can end before the count from its start counts as old.
    staleTime: 0,
  })
  const start = useChange(
    (supplier: string) => request<Reply>('datasheets', { method: 'POST', body: { supplier } }),
    { onSuccess: report },
  )
  const choices =
    ready.length > 1
      ? ready.map(({ key, name }) => ({ key: key as string, label: `Download missing ones, using ${name}` }))
      : [{ key: '', label: 'Download missing datasheets' }]
  const canStart = !!data && (ready.length > 0 || data.with_link > 0) && !job.running
  return (
    <Setting
      id="datasheets"
      title="Datasheets"
      text={
        !data
          ? 'Counting…'
          : data.missing
            ? `${count(data.missing, 'part')} without a saved datasheet PDF.${
                ready.length
                  ? ''
                  : ` Until you connect to ${joinNames(shops.map(({ name }) => name), 'or') || 'DigiKey or Mouser'}, only parts with a datasheet link can be downloaded (${data.with_link} now).`
              }`
            : 'Every part has a saved datasheet PDF.'
      }
    >
      {!!data?.missing && (
        <div className="flex flex-wrap gap-2">
          {choices.map(({ key, label }) => (
            <BusyButton
              key={key}
              variant="outline"
              busy={start.isPending && start.variables === key}
              disabled={!canStart || start.isPending}
              onClick={() => start.mutate(key)}
            >
              {label}
            </BusyButton>
          ))}
        </div>
      )}
    </Setting>
  )
}

function KicadFiles() {
  const { cad_job: job } = useApp()
  const { data } = useQuery({
    queryKey: ['cad-files', job.running],
    queryFn: () => request<{ missing: number }>('cad-files'),
    staleTime: 0,
  })
  const start = useChange(() => request<Reply>('cad-files', { method: 'POST', body: {} }), { onSuccess: report })
  return (
    <Setting
      id="kicad-files"
      title="KiCad files"
      text={
        !data
          ? 'Counting…'
          : data.missing
            ? `${count(data.missing, 'part')} without a footprint. PartReel and EasyEDA are asked for exactly their part numbers.`
            : 'Every part has a footprint.'
      }
    >
      {!!data?.missing && (
        <BusyButton variant="outline" busy={start.isPending} disabled={job.running} onClick={() => start.mutate()}>
          Fetch missing KiCad files
        </BusyButton>
      )}
    </Setting>
  )
}

function Deleted() {
  const { data } = useQuery({
    queryKey: ['deleted'],
    queryFn: () => request<{ parts: DeletedPart[]; max_deleted: number }>('deleted'),
  })
  const restore = useRestore()
  return (
    <Setting
      id="deleted"
      title="Recently deleted parts"
      text={data && `${data.parts.length ? 'The' : 'None. The'} last ${data.max_deleted} deleted parts are kept here.`}
    >
      {!!data?.parts.length && (
        <ul className="divide-y rounded-lg border">
          {data.parts.map((part) => (
            <li key={part.id} className="flex items-center gap-4 p-3">
              <div className="min-w-0 flex-1">
                <p className="font-medium wrap-anywhere">{part.component_id}</p>
                <p className="text-muted-foreground wrap-anywhere">{part.description}</p>
                <p className="text-xs text-muted-foreground">{part.deleted_at.slice(0, 16).replace('T', ' ')}</p>
              </div>
              <Button
                variant="outline"
                size="sm"
                aria-label={`Restore ${part.component_id}`}
                disabled={restore.isPending}
                onClick={() => restore.mutate([part.id])}
              >
                Restore
              </Button>
            </li>
          ))}
        </ul>
      )}
    </Setting>
  )
}

const REASONS = {
  'before-upgrade': 'Before an upgrade',
  'before-restore': 'Before a backup was restored',
  'before-import': 'Before parts were added from a file',
}

/** Some or all parts in a file, which another inventory can add to its own parts. */
function PartsFile() {
  const [isSaving, setIsSaving] = useState(false)
  return (
    <Setting
      id="parts-file"
      title="Parts in a file"
      text="Unlike a backup, a file of parts is added to another inventory instead of replacing it, so that you can share parts or merge two inventories. To save only some parts, tick them in the parts list or filter it."
    >
      <div className="flex flex-wrap gap-2">
        <Button variant="outline" onClick={() => setIsSaving(true)}>
          Save all parts to a file…
        </Button>
        <Button asChild variant="outline">
          <Link to="/parts/from-file">Add parts from a file…</Link>
        </Button>
      </div>
      {isSaving && <ExportDialog scope="all" onClose={() => setIsSaving(false)} />}
    </Setting>
  )
}

function Backups() {
  const client = useQueryClient()
  const chooser = useRef<HTMLInputElement>(null)
  // A file the user chose, or a backup that the app made.
  const [wanted, setWanted] = useState<File | Backup>()
  const { data, error } = useQuery({
    queryKey: ['backups'],
    queryFn: () => request<{ backups: Backup[]; max_kept: number }>('settings/backups'),
  })
  const save = useChange(() => downloadFile('settings/backups/save', {}), {
    onSuccess: (name) => void toast.success(`Saved ${name}.`),
  })
  const restore = useChange(
    (source: File | Backup) =>
      source instanceof File
        ? send('backups/upload', 'POST', source)
        : send('backups/restore', 'POST', { name: source.name }),
    {
      quiet: true,
      onSuccess: (reply) => {
        report(reply)
        setWanted(undefined)
        // Previews and prices can belong to parts that are different now.
        return client.invalidateQueries()
      },
    },
  )
  const ask = (source: File | Backup) => {
    restore.reset()
    setWanted(source)
  }
  const when = ({ saved_at }: Backup) => new Date(saved_at).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' })
  return (
    <Setting
      id="backups"
      title="Backup and restore"
      text="A backup is one file with everything: parts, stock, KiCad files, datasheets, lists and settings. Use it to be safe, or to move to another computer."
    >
      <div className="flex flex-wrap gap-2">
        <BusyButton busy={save.isPending} onClick={() => save.mutate()}>
          Save a backup
        </BusyButton>
        <Button variant="outline" onClick={() => chooser.current?.click()}>
          Restore a backup…
        </Button>
        <input
          ref={chooser}
          type="file"
          hidden
          aria-label="Backup to restore"
          accept=".sqlite3"
          onChange={(event) => {
            const file = event.target.files?.[0]
            // So that the same file can be chosen again.
            event.target.value = ''
            if (file) ask(file)
          }}
        />
      </div>
      <Note>
        A backup holds your supplier keys, so keep it private. It does not hold your password or your DigiKey account sign-in.
      </Note>
      <Problem error={error} />
      {data && (
        <div className="space-y-3 border-t pt-5">
          <h3 className="font-medium">Automatic backups</h3>
          <p className="text-muted-foreground">
            The app makes one before a new version upgrades your inventory, before you restore a backup, and before you add the parts of a file. It keeps the last{' '}
            {data.max_kept} of each, in the folder below. {!data.backups.length && 'There are none yet.'}
          </p>
          {!!data.backups.length && (
            <ul className="divide-y rounded-lg border">
              {data.backups.map((backup) => (
                <li key={backup.name} className="flex items-center gap-4 p-3">
                  <div className="min-w-0 flex-1">
                    <p className="font-medium">{when(backup)}</p>
                    <p className="text-muted-foreground">
                      {REASONS[backup.reason]}, {fileSize(backup.size)}
                    </p>
                  </div>
                  <Button
                    variant="outline"
                    size="sm"
                    aria-label={`Restore the backup of ${when(backup)}`}
                    onClick={() => ask(backup)}
                  >
                    Restore
                  </Button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
      <ConfirmDialog
        open={!!wanted}
        title="Replace the whole inventory?"
        text={
          <>
            Everything you have now is replaced by{' '}
            {wanted instanceof File ? <b className="wrap-anywhere">{wanted.name}</b> : wanted && `the backup of ${when(wanted)}`}.
            The app first makes a backup of what you have now, so you can go back. Your password, the agents and the network
            access stay as they are.
            {restore.error ? (
              <span role="alert" className="mt-3 block text-destructive">
                {errorMessages(restore.error).join(' ')}
              </span>
            ) : null}
          </>
        }
        action="Replace and restore"
        busy={restore.isPending}
        onConfirm={() => wanted && restore.mutate(wanted)}
        onClose={() => !restore.isPending && setWanted(undefined)}
      />
    </Setting>
  )
}

function DataFolder({ folder, copiedFrom }: { folder: string; copiedFrom: string }) {
  const { is_server } = useApp()
  return (
    <Setting id="data" title="Your data" text={
        is_server
          ? 'The app keeps everything in this folder on the server. In a container, it is the folder you connected to it.'
          : 'The app keeps everything in this folder, with the backups it makes itself.'
      }>
      <p>
        <code className="rounded bg-muted px-2 py-1 font-mono text-sm wrap-anywhere">{folder}</code>
      </p>
      {copiedFrom && (
        <p className="text-muted-foreground">
          This inventory was copied from <code className="font-mono wrap-anywhere">{copiedFrom}</code>, which an older version
          uses. The two are separate: what you change in one does not appear in the other.
        </p>
      )}
    </Setting>
  )
}

function Reset({ word }: { word: string }) {
  const [typed, setTyped] = useState('')
  const [isAsking, setIsAsking] = useState(false)
  const reset = useChange(() => send('reset', 'POST', { confirm: typed }), {
    onSuccess: (reply) => {
      report(reply)
      setTyped('')
      setIsAsking(false)
    },
  })
  return (
    <Setting
      id="reset"
      title="Reset the inventory"
      text="Removes every part and project, including stock, files and recently deleted parts. Your settings and the values you added to the dropdown lists stay. This cannot be undone."
    >
      <form
        className="flex flex-wrap items-end gap-3"
        onSubmit={(event) => {
          event.preventDefault()
          setIsAsking(true)
        }}
      >
        <LabeledField label={`Type ${word} to confirm`} className="min-w-52 sm:max-w-xs">
          {(id) => <Input id={id} required autoComplete="off" value={typed} onChange={(event) => setTyped(event.target.value)} />}
        </LabeledField>
        <Button type="submit" variant="destructive" disabled={typed !== word}>
          Reset the inventory
        </Button>
      </form>
      <ConfirmDialog
        open={isAsking}
        title="Remove every part?"
        text="All parts, their stock and files, and all projects will be gone. This cannot be undone."
        action="Remove every part"
        busy={reset.isPending}
        onConfirm={() => reset.mutate()}
        onClose={() => setIsAsking(false)}
      />
    </Setting>
  )
}
