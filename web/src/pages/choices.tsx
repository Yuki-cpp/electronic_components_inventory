import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { cn } from 'cn'
import { ChevronRightIcon, PlusIcon, XIcon } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useSearchParams } from 'react-router'
import { toast } from 'sonner'

import { BusyButton, ConfirmDialog, LoadingRows, Page, PageHeader, Problem, Segmented } from '@/components/common'
import { CategoryInput, LabeledField } from '@/components/part-fields'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { ApiError, request } from '@/lib/api'
import { showProblem, useChange } from '@/lib/queries'
import { count } from '@/lib/text'
import type { ChoiceList, ChoiceNode, ListName } from '@/lib/types'

interface Confirm {
  title: string
  effects: string
  confirmed: string
}

const shownName = (value: string) => value.replaceAll(' - ', ' › ')

export function ChoicesPage() {
  const [parameters, setParameters] = useSearchParams()
  const name = (parameters.get('list') ?? 'categories') as ListName
  const { data, error } = useQuery({
    queryKey: ['choices', name],
    queryFn: () => request<ChoiceList>(`choices/${encodeURIComponent(name)}`),
    placeholderData: keepPreviousData,
  })
  return (
    <Page>
      <PageHeader
        title="Dropdown lists"
        text="The values offered when you add, edit or import a part. New values you type for a part appear here too."
      />
      <Problem error={error} />
      {data ? (
        <>
          <Segmented
            label="Lists"
            value={name}
            options={data.lists.map((list) => ({
              value: list.name,
              label: (
                <>
                  {list.title} <span className="text-xs text-muted-foreground tabular-nums">{list.count}</span>
                </>
              ),
            }))}
            onChange={(list) => setParameters({ list })}
          />
          <List key={data.name} list={data} />
        </>
      ) : (
        !error && <LoadingRows label="Loading the lists" />
      )}
    </Page>
  )
}

function List({ list }: { list: ChoiceList }) {
  const isTree = list.name === 'categories'
  const [value, setValue] = useState('')
  const [filter, setFilter] = useState('')
  const [isUnusedOnly, setIsUnusedOnly] = useState(false)
  const [confirm, setConfirm] = useState<(Confirm & { value: string }) | null>(null)
  const form = useRef<HTMLFormElement>(null)

  const add = useChange(
    () => request<{ message: string }>(`choices/${list.name}`, { method: 'POST', body: { value } }),
    {
      onSuccess: ({ message }) => {
        toast.success(message)
        setValue('')
      },
    },
  )
  const remove = useChange(
    (choice: { value: string; confirmed?: string }) =>
      request<{ message: string }>(`choices/${list.name}`, { method: 'DELETE', query: choice }),
    {
      quiet: true,
      onSuccess: ({ message }) => {
        toast.success(message)
        setConfirm(null)
      },
    },
  )
  const removeValue = (choice: string, confirmed?: string) =>
    remove.mutate(
      { value: choice, confirmed },
      {
        onError: (error) => {
          const wanted = error instanceof ApiError ? (error.details.confirm as Confirm | undefined) : undefined
          if (wanted) setConfirm({ ...wanted, value: choice })
          else {
            setConfirm(null)
            showProblem(error)
          }
        },
      },
    )
  const fits = (text: string, parts: number) =>
    shownName(text).toLowerCase().includes(filter.trim().toLowerCase()) && !(isUnusedOnly && parts)
  const actions = { onRemove: removeValue, isBusy: remove.isPending }
  const groups = list.groups
    .map((group) => ({ ...group, choices: group.choices.filter((choice) => fits(choice.value, choice.parts)) }))
    .filter((group) => group.choices.length)
  const isFiltered = !!filter.trim() || isUnusedOnly

  return (
    <Card>
      <CardContent className="space-y-5">
        <form
          ref={form}
          className="flex flex-wrap items-end gap-3"
          onSubmit={(event) => {
            event.preventDefault()
            add.mutate()
          }}
        >
          <LabeledField label={`New ${list.noun}`} className="min-w-60 flex-1 sm:max-w-md">
            {(id) =>
              isTree ? (
                <CategoryInput id={id} value={value} onChange={setValue} />
              ) : (
                <Input
                  id={id}
                  required
                  maxLength={list.max_length}
                  autoComplete="off"
                  value={value}
                  onChange={(event) => setValue(event.target.value)}
                />
              )
            }
          </LabeledField>
          <BusyButton type="submit" busy={add.isPending}>
            Add
          </BusyButton>
        </form>
        <p className="text-sm text-muted-foreground">
          {list.required
            ? `Parts need a ${list.noun}, so one that is in use cannot be removed.`
            : isTree
              ? 'Write “ > ” between the levels. Removing a subcategory moves its parts up one level.'
              : 'Removing one also clears it from the parts that use it.'}
        </p>
        <div className="flex flex-wrap items-center gap-4 border-t pt-5">
          <Input
            type="search"
            className="w-full sm:w-64"
            placeholder={`Find a ${list.noun}…`}
            aria-label={`Find a ${list.noun}`}
            value={filter}
            onChange={(event) => setFilter(event.target.value)}
          />
          <label className="flex items-center gap-2 text-sm">
            <Checkbox checked={isUnusedOnly} onCheckedChange={(checked) => setIsUnusedOnly(checked === true)} /> Only unused
          </label>
        </div>
        {isTree ? (
          <Tree
            nodes={list.tree}
            fits={fits}
            isFiltered={isFiltered}
            {...actions}
            onAddBelow={(category) => {
              setValue(`${shownName(category)} › `)
              form.current?.querySelector('input')?.focus()
            }}
          />
        ) : groups.length ? (
          groups.map((group) => (
            <section key={group.title} className="space-y-2">
              {group.title && <h2 className="text-sm font-medium">{group.title}</h2>}
              <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                {group.choices.map((choice) => (
                  <li key={choice.value} className="flex min-h-10 items-center gap-2 rounded-lg border py-1 pr-1 pl-3 text-sm">
                    <Row label={choice.value} value={choice.value} parts={choice.parts} {...actions} />
                  </li>
                ))}
              </ul>
            </section>
          ))
        ) : (
          <p className="text-sm text-muted-foreground">{isFiltered ? 'Nothing matches.' : 'None yet.'}</p>
        )}
      </CardContent>
      <ConfirmDialog
        open={!!confirm}
        title={confirm?.title ?? ''}
        text={confirm?.effects}
        action="Remove it"
        busy={remove.isPending}
        onConfirm={() => confirm && removeValue(confirm.value, confirm.confirmed)}
        onClose={() => setConfirm(null)}
      />
    </Card>
  )
}

interface Actions {
  onRemove: (value: string) => void
  isBusy: boolean
}

function Row({
  label,
  value,
  parts,
  onRemove,
  isBusy,
  onAddBelow,
}: Actions & { label: string; value: string; parts: number; onAddBelow?: (value: string) => void }) {
  return (
    <>
      <span className="min-w-0 flex-1 wrap-anywhere">{label}</span>
      {parts ? (
        <Badge variant="secondary" className="tabular-nums" title={count(parts, 'part')}>
          {parts}
          <span className="sr-only"> parts</span>
        </Badge>
      ) : (
        <span className="text-xs text-muted-foreground">unused</span>
      )}
      {onAddBelow && (
        <Button
          type="button"
          variant="ghost"
          size="icon"
          className="size-8"
          title="Add a subcategory"
          aria-label={`Add a subcategory to ${label}`}
          onClick={() => onAddBelow(value)}
        >
          <PlusIcon />
        </Button>
      )}
      <Button
        type="button"
        variant="ghost"
        size="icon"
        className="size-8"
        title="Remove"
        aria-label={`Remove ${shownName(value)}`}
        disabled={isBusy}
        onClick={() => onRemove(value)}
      >
        <XIcon />
      </Button>
    </>
  )
}

const everyNode = (nodes: ChoiceNode[]): ChoiceNode[] => nodes.flatMap((node) => [node, ...everyNode(node.children)])

function Tree({
  nodes,
  fits,
  isFiltered,
  onAddBelow,
  ...actions
}: Actions & {
  nodes: ChoiceNode[]
  fits: (value: string, parts: number) => boolean
  isFiltered: boolean
  onAddBelow: (value: string) => void
}) {
  const all = everyNode(nodes)
  const [closed, setClosed] = useState<Set<string>>(
    () => new Set(all.length > 40 ? all.filter((node) => node.children.length).map((node) => node.value) : []),
  )
  // A filter shows what fits together with the levels above it, so everything has to be open.
  useEffect(() => {
    if (isFiltered) setClosed(new Set())
  }, [isFiltered])
  const keep = (list: ChoiceNode[]): ChoiceNode[] =>
    list
      .map((node) => ({ ...node, children: keep(node.children) }))
      .filter((node) => node.children.length || fits(node.value, node.parts))
  const shown = isFiltered ? keep(nodes) : nodes
  if (!shown.length) return <p className="text-sm text-muted-foreground">{isFiltered ? 'Nothing matches.' : 'None yet.'}</p>

  const toggle = (value: string) => {
    const next = new Set(closed)
    if (!next.delete(value)) next.add(value)
    setClosed(next)
  }
  const branch = (list: ChoiceNode[], depth: number) => (
    <ul className={cn(depth > 0 && 'ml-4 border-l pl-2')}>
      {list.map((node) => (
        <li key={node.value}>
          <div className="flex min-h-10 items-center gap-2 rounded-md pr-1 text-sm hover:bg-muted/50">
            {node.children.length ? (
              <button
                type="button"
                className="grid size-8 place-items-center rounded outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
                aria-expanded={!closed.has(node.value)}
                aria-label={`${closed.has(node.value) ? 'Open' : 'Close'} ${node.label}`}
                onClick={() => toggle(node.value)}
              >
                <ChevronRightIcon className={cn('size-4 transition-transform', !closed.has(node.value) && 'rotate-90')} />
              </button>
            ) : (
              <span className="w-8" />
            )}
            <Row label={node.label} value={node.value} parts={node.parts} onAddBelow={onAddBelow} {...actions} />
          </div>
          {!closed.has(node.value) && node.children.length > 0 && branch(node.children, depth + 1)}
        </li>
      ))}
    </ul>
  )
  return (
    <div className="space-y-2">
      <div className="flex gap-2">
        <Button type="button" variant="outline" size="sm" onClick={() => setClosed(new Set())}>
          Open all
        </Button>
        <Button
          type="button"
          variant="outline"
          size="sm"
          onClick={() => setClosed(new Set(all.filter((node) => node.children.length).map((node) => node.value)))}
        >
          Close all
        </Button>
      </div>
      {branch(shown, 0)}
    </div>
  )
}
