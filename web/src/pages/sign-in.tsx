import { useQueryClient } from '@tanstack/react-query'
import { LockKeyholeIcon } from 'lucide-react'
import { useState, type FormEvent, type ReactNode } from 'react'

import { BusyButton, ConfirmDialog, Problem } from '@/components/common'
import { Logo } from '@/components/logo'
import { LabeledField } from '@/components/part-fields'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { request } from '@/lib/api'
import { useTitle } from '@/lib/hooks'
import { openTo } from '@/lib/text'
import type { Session } from '@/lib/types'

function Frame({ title, text, children }: { title: string; text: ReactNode; children?: ReactNode }) {
  useTitle(title)
  return (
    <main className="flex min-h-svh flex-col items-center justify-center gap-6 bg-muted/40 p-4">
      <div className="flex items-center gap-2 font-semibold">
        <Logo className="size-7" /> Component Inventory
      </div>
      <Card className="w-full max-w-sm">
        <CardHeader>
          <CardTitle>
            <h1 className="text-xl">{title}</h1>
          </CardTitle>
          <CardDescription>{text}</CardDescription>
        </CardHeader>
        {children && <CardContent>{children}</CardContent>}
      </Card>
    </main>
  )
}

function usePasswordForm(path: string) {
  const client = useQueryClient()
  const [error, setError] = useState<unknown>(null)
  const [isBusy, setIsBusy] = useState(false)
  const send = async (body: { password?: string; no_password?: boolean; code?: string }) => {
    setIsBusy(true)
    setError(null)
    try {
      await request(path, { method: 'POST', body })
      await client.refetchQueries({ queryKey: ['session'] })
    } catch (problem) {
      setError(problem)
    }
    setIsBusy(false)
  }
  return { error, setError, isBusy, send }
}

// Password managers want a name next to a password.
const AccountName = () => <input className="hidden" name="username" autoComplete="username" value="inventory" readOnly />

export function SignInPage({ session }: { session: Session }) {
  const [password, setPassword] = useState('')
  const { error, isBusy, send } = usePasswordForm('session')
  const submit = (event: FormEvent) => {
    event.preventDefault()
    void send({ password })
  }
  return (
    <Frame title="Sign in" text="Enter your password to open your inventory.">
      <form onSubmit={submit} className="space-y-4">
        <Problem error={error} />
        <AccountName />
        <LabeledField label="Password">
          {(id) => (
            <Input
              id={id}
              type="password"
              autoComplete="current-password"
              autoFocus
              required
              value={password}
              onChange={(event) => setPassword(event.target.value)}
            />
          )}
        </LabeledField>
        <BusyButton type="submit" busy={isBusy} className="w-full">
          Sign in
        </BusyButton>
        <p className="text-xs text-muted-foreground">
          {!session.can_manage
            ? 'It is the password you chose on the computer that runs the app.'
            : session.is_server
              ? 'Forgot it? Reset it on the server, as the README explains. Your parts stay.'
              : 'Forgot it? Close the app and start it once with --reset-password. Your parts stay.'}
        </p>
      </form>
    </Frame>
  )
}

export function SetupPage({ session }: { session: Session }) {
  const [password, setPassword] = useState('')
  const [repeated, setRepeated] = useState('')
  const [code, setCode] = useState('')
  const [isAsking, setIsAsking] = useState(false)
  const { error, setError, isBusy, send } = usePasswordForm('session/setup')
  const sentCode = session.is_server ? { code } : {}
  if (!session.can_manage) {
    return (
      <Frame
        title="Choose a password first"
        text="Open the app on the computer that runs it and choose a password there. Then you can sign in here."
      />
    )
  }
  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (password === repeated) void send({ password, ...sentCode })
    else setError(['The two passwords are not the same.'])
  }
  return (
    <Frame
      title="Choose a password"
      text={
        session.was_copied
          ? 'Your inventory was copied to this version, and the old file was left as it was. Choose the password that will protect it.'
          : session.is_server
            ? 'It protects your inventory. You will need it on every device you open the app on.'
            : 'It protects your inventory. You will need it on this computer, and on your phone if you open the app there.'
      }
    >
      <form onSubmit={submit} className="space-y-4">
        <Problem error={error} />
        <AccountName />
        {session.is_server && (
          <div className="space-y-2">
            <LabeledField label="Setup code">
              {(id) => (
                <Input id={id} autoComplete="off" autoFocus required value={code} onChange={(event) => setCode(event.target.value)} />
              )}
            </LabeledField>
            <p className="text-xs text-muted-foreground">
              It shows that the server is yours. Find it in the server's log, such as with <code>docker compose logs</code>.
            </p>
          </div>
        )}
        <LabeledField label="Password">
          {(id) => (
            <Input
              id={id}
              type="password"
              autoComplete="new-password"
              autoFocus={!session.is_server}
              required
              minLength={session.min_password}
              value={password}
              onChange={(event) => setPassword(event.target.value)}
            />
          )}
        </LabeledField>
        <LabeledField label="Password again">
          {(id) => (
            <Input
              id={id}
              type="password"
              autoComplete="new-password"
              required
              value={repeated}
              onChange={(event) => setRepeated(event.target.value)}
            />
          )}
        </LabeledField>
        <p className="flex gap-2 text-xs text-muted-foreground">
          <LockKeyholeIcon className="size-4 shrink-0" /> Use at least {session.min_password} characters.
        </p>
        <BusyButton type="submit" busy={isBusy} className="w-full">
          Save and open the inventory
        </BusyButton>
        <Button
          type="button"
          variant="ghost"
          className="w-full text-muted-foreground"
          disabled={isBusy || (session.is_server && !code.trim())}
          onClick={() => setIsAsking(true)}
        >
          Continue without a password
        </Button>
      </form>
      <ConfirmDialog
        open={isAsking}
        title="Continue without a password?"
        text={`${openTo(session)} You can choose a password later in Settings.`}
        action="Continue without a password"
        onConfirm={() => {
          setIsAsking(false)
          void send({ no_password: true, ...sentCode })
        }}
        onClose={() => setIsAsking(false)}
      />
    </Frame>
  )
}
