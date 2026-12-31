/** The help of a feature: how it works, what it needs, and what of that is still missing here. */
import { ArrowRightIcon, CircleCheckIcon, CircleDashedIcon, CircleHelpIcon, CircleMinusIcon, ListChecksIcon, PencilIcon, TriangleAlertIcon } from 'lucide-react'
import { cn } from 'cn'
import { useState } from 'react'
import { Link, useLocation } from 'react-router'

import { LoadingRows, Problem } from '@/components/common'
import { PartValuesForm } from '@/components/values-form'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { isLacking, placeUrl, useFeatureGuide, type FeatureGuide, type FeatureKey, type FeatureNeed, type LackingPart } from '@/lib/feature-guide'
import { usePart, usePartData } from '@/lib/queries'
import { count } from '@/lib/text'

const SHOWN_PARTS = 6

interface Props {
  feature: FeatureKey
  project?: string | number | null
}

/** Opens the help. It is a button and not a tooltip, since a phone has nothing to hover with. */
export function HelpButton({ feature, project, className }: Props & { className?: string }) {
  const [isOpen, setIsOpen] = useState(false)
  const [filling, setFilling] = useState('')
  return (
    <>
      <Button variant="outline" className={cn('pointer-coarse:h-11', className)} onClick={() => setIsOpen(true)}>
        <CircleHelpIcon /> How it works
      </Button>
      {isOpen && (
        <GuideDialog
          feature={feature}
          project={project}
          onClose={() => setIsOpen(false)}
          onFill={(id) => {
            setIsOpen(false)
            setFilling(id)
          }}
        />
      )}
      {filling && <FillIn id={filling} onClose={() => setFilling('')} />}
    </>
  )
}

function GuideDialog({ feature, project, onClose, onFill }: Props & { onClose: () => void; onFill: (id: string) => void }) {
  const { data, error } = useFeatureGuide(feature, project)
  return (
    <Dialog open onOpenChange={(isOpen) => !isOpen && onClose()}>
      <DialogContent className="max-h-[90svh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader className="pr-6 text-left">
          <DialogTitle>{data ? `How it works: ${data.title}` : 'How it works'}</DialogTitle>
          <DialogDescription>{data?.purpose ?? 'What it does, and what it needs.'}</DialogDescription>
        </DialogHeader>
        <Problem error={error} />
        {data ? <Explanation guide={data} project={project} onClose={onClose} onFill={onFill} /> : !error && <LoadingRows rows={4} label="Loading the help" />}
      </DialogContent>
    </Dialog>
  )
}

function Explanation({ guide, project, onClose, onFill }: { guide: FeatureGuide; project: Props['project']; onClose: () => void; onFill: (id: string) => void }) {
  return (
    <div className="min-w-0 space-y-6 text-sm">
      <section aria-label="Steps" className="space-y-2">
        <h3 className="font-semibold">Step by step</h3>
        <ol className="list-decimal space-y-1.5 pl-5">
          {guide.steps.map((step) => (
            <li key={step}>{step}</li>
          ))}
        </ol>
      </section>
      <section aria-label="What it needs" className="space-y-2">
        <h3 className="font-semibold">What it needs{project ? ', and what this project has' : ''}</h3>
        <ul className="divide-y rounded-lg border">
          {guide.needs.map((need) => (
            <li key={need.key} className="flex gap-3 p-3">
              <Mark need={need} />
              <div className="min-w-0 flex-1 space-y-1">
                <p className="font-medium">
                  {need.label}
                  {!need.is_required && <span className="font-normal text-muted-foreground"> · optional</span>}
                </p>
                <p className="text-muted-foreground">{need.text}</p>
                <Lack need={need} project={project} onLeave={onClose} onFill={onFill} />
              </div>
            </li>
          ))}
        </ul>
      </section>
      {guide.values.length > 0 && (
        <section aria-label="Datasheet values" className="space-y-2">
          <h3 className="font-semibold">Datasheet values it uses</h3>
          <p className="text-muted-foreground">Fill them in on the page of a part, under Specifications. Each is explained there.</p>
          <dl className="space-y-2">
            {guide.values.map(({ kind, label, values }) => (
              <div key={kind}>
                <dt className="font-medium">{label}</dt>
                <dd className="text-muted-foreground">
                  {values.map(({ name, label: value, is_required }, index) => (
                    <span key={name}>
                      {index > 0 && ', '}
                      <span className={cn(is_required && 'font-medium text-foreground')}>
                        {value}
                        {is_required && ' (needed)'}
                      </span>
                    </span>
                  ))}
                </dd>
              </div>
            ))}
          </dl>
        </section>
      )}
    </div>
  )
}

function Mark({ need: { state, is_required } }: { need: FeatureNeed }) {
  const className = 'mt-0.5 size-4 shrink-0'
  if (state?.status === 'ready') return <CircleCheckIcon role="img" aria-label="Ready" className={cn(className, 'text-success')} />
  if (state?.status === 'missing' && is_required) return <TriangleAlertIcon role="img" aria-label="Missing" className={cn(className, 'text-warning')} />
  if (state?.status === 'missing') return <CircleDashedIcon role="img" aria-label="Not filled in" className={cn(className, 'text-muted-foreground')} />
  if (state?.status === 'not_needed') return <CircleMinusIcon role="img" aria-label="Not needed here" className={cn(className, 'text-muted-foreground')} />
  return <ListChecksIcon aria-hidden className={cn(className, 'text-muted-foreground')} />
}

/** What is missing for one need, with a way to put it right. */
function Lack({ need: { state }, project, onLeave, onFill }: { need: FeatureNeed; project: Props['project']; onLeave?: () => void; onFill: (id: string) => void }) {
  const { pathname } = useLocation()
  const [isWhole, setIsWhole] = useState(false)
  if (!state?.text && !state?.parts.length) return null
  const page = project && state.go !== null ? `/projects/${project}${state.go}` : ''
  const shown = isWhole ? state.parts : state.parts.slice(0, SHOWN_PARTS)
  return (
    <div className="space-y-1.5">
      <p>
        {state.text}{' '}
        {page && page !== pathname && state.status !== 'ready' && (
          <Link to={page} onClick={onLeave} className="inline-flex items-center gap-1 whitespace-nowrap underline underline-offset-4 pointer-coarse:py-1.5">
            Go there <ArrowRightIcon className="size-3.5" aria-hidden />
          </Link>
        )}
      </p>
      {shown.length > 0 && (
        <ul className="flex flex-wrap gap-1.5">
          {shown.map((part) => (
            <li key={`${part.name} ${part.text}`} className="max-w-full">
              <PartToFix part={part} project={project} onLeave={onLeave} onFill={onFill} />
            </li>
          ))}
          {shown.length < state.parts.length && (
            <li>
              <Button variant="ghost" size="sm" className="pointer-coarse:h-10" onClick={() => setIsWhole(true)}>
                {state.parts.length - shown.length} more
              </Button>
            </li>
          )}
        </ul>
      )}
    </div>
  )
}

function PartToFix({ part, project, onLeave, onFill }: { part: LackingPart; project: Props['project']; onLeave?: () => void; onFill: (id: string) => void }) {
  const { component_id: id, go, name, text } = part
  const label = (
    <span className="min-w-0 truncate">
      {name}
      {text && <span className="font-normal text-muted-foreground">: {text}</span>}
    </span>
  )
  const url = placeUrl(part, project)
  if (id && go === 'values') {
    return (
      <Button variant="outline" size="sm" className="max-w-full pointer-coarse:h-10" onClick={() => onFill(id)} aria-label={`Fill in the values of ${name}`}>
        <PencilIcon /> {label}
      </Button>
    )
  }
  // Without a place of its own, the page of the need is where it is put right.
  if (!url || !go) return <span className="inline-flex h-8 max-w-full items-center rounded-md border px-3 font-medium pointer-coarse:h-10">{label}</span>
  return (
    <Button asChild variant="outline" size="sm" className="max-w-full pointer-coarse:h-10">
      <Link to={url} onClick={onLeave}>
        {label} <ArrowRightIcon />
      </Link>
    </Button>
  )
}

/** Tells on the page what is still missing, and disappears once everything is there. */
export function MissingNotice({ feature, project, onFilled }: Props & { onFilled?: () => void }) {
  const { data } = useFeatureGuide(feature, project)
  const [filling, setFilling] = useState('')
  const lacking = data?.needs.filter(isLacking) ?? []
  return (
    <>
      {lacking.length > 0 && (
        <section aria-label="Still missing" className="space-y-4 rounded-lg border border-warning/40 bg-warning/8 p-4 text-sm">
          <h2 className="flex items-center gap-2 font-semibold">
            <ListChecksIcon className="size-4 shrink-0 text-warning" aria-hidden />
            {count(lacking.length, 'thing')} still missing for this to work
          </h2>
          <ul className="space-y-3">
            {lacking.map((need) => (
              <li key={need.key} className="space-y-0.5">
                <h3 className="font-medium">{need.label}</h3>
                <Lack need={need} project={project} onFill={setFilling} />
              </li>
            ))}
          </ul>
        </section>
      )}
      {filling && (
        <FillIn
          id={filling}
          onClose={() => {
            setFilling('')
            onFilled?.()
          }}
        />
      )}
    </>
  )
}

/** The form for the datasheet values of a part, without leaving the page. */
function FillIn({ id, onClose }: { id: string; onClose: () => void }) {
  const part = usePart(id).data?.part
  const { data } = usePartData(id)
  return part && data ? <PartValuesForm part={part} data={data} onClose={onClose} /> : null
}
