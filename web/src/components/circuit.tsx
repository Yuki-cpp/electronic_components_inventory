/** Drawings of the calculators' circuits, with the chosen values in them. */
import { cn } from 'cn'
import type { ReactNode } from 'react'

import type { Branch, CalculatorKind } from '@/lib/types'

/** The colors LEDs can have, and the forward voltage that is typical for each. */
export const LED_COLORS: Record<string, { voltage: string; light: string }> = {
  Red: { voltage: '2', light: '#ef4444' },
  Orange: { voltage: '2', light: '#f97316' },
  Amber: { voltage: '2', light: '#f59e0b' },
  Yellow: { voltage: '2.1', light: '#eab308' },
  Green: { voltage: '2.1', light: '#22c55e' },
  Blue: { voltage: '3.2', light: '#3b82f6' },
  White: { voltage: '3.2', light: '#e2e8f0' },
  'Warm White': { voltage: '3.2', light: '#fde68a' },
  Infrared: { voltage: '1.2', light: '#7f1d1d' },
}

interface CircuitProps {
  kind: CalculatorKind
  fields: Record<string, string>
  /** What is drawn before there is a result has names but no values. */
  branches: Branch[]
  output: string
}

export function Circuit({ kind, fields, branches, output }: CircuitProps) {
  const [first, second] = branches
  const text = [...branches.map((branch) => `${branch.name} ${branch.text}`), `Output ${output}`].join(', ')
  return (
    <svg
      viewBox="0 0 320 224"
      role="img"
      aria-label={`Circuit: ${text}`}
      className="mx-auto w-full max-w-md fill-none stroke-foreground stroke-[1.75]"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      {kind === 'divider' && (
        <>
          <Terminal x={110} y={20} />
          <Label x={98} y={25} anchor="end">Input</Label>
          <Resistor x={110} y={24} branch={first} />
          <Resistor x={110} y={104} branch={second} />
          <path d="M110 104H246" />
          <Node x={110} y={104} />
          <Terminal x={250} y={104} />
          <Label x={250} y={90} anchor="middle" isValue>{output}</Label>
          <Ground x={110} y={184} />
        </>
      )}
      {kind === 'led' && (
        <>
          <Terminal x={110} y={20} />
          <Label x={98} y={25} anchor="end">Supply</Label>
          <Resistor x={110} y={24} branch={first} />
          <Led x={110} y={104} light={LED_COLORS[fields.color]?.light ?? 'none'} />
          <Label x={148} y={149}>{Number(fields.count) > 1 ? `${fields.count} LEDs in a row` : 'LED'}</Label>
          <path d="M66 126v34m-5 -7l5 7l5 -7" className="stroke-primary" />
          <Label x={56} y={148} anchor="end" isValue>{output}</Label>
          <Ground x={110} y={184} />
        </>
      )}
      {kind === 'filter' && (
        <>
          <Terminal x={36} y={80} />
          <Label x={36} y={104} anchor="middle">Input</Label>
          <path d="M40 80H60M140 80H266" />
          {fields.pass === 'high' ? (
            <>
              <Capacitor x={60} y={80} branch={second} isLevel />
              <Resistor x={180} y={80} branch={first} />
            </>
          ) : (
            <>
              <Resistor x={60} y={80} branch={first} isLevel />
              <Capacitor x={180} y={80} branch={second} />
            </>
          )}
          <Node x={180} y={80} />
          <Terminal x={270} y={80} />
          <Label x={270} y={66} anchor="middle">Output</Label>
          <Ground x={180} y={160} />
        </>
      )}
      {kind === 'crystal' && (
        <>
          <Terminal x={90} y={36} />
          <Terminal x={210} y={36} />
          <Label x={150} y={22} anchor="middle">To the pins of the chip</Label>
          <path d="M90 40V80H134M166 80H210V40" />
          <path d="M134 66v28M166 66v28M140 62h20v36h-20z" />
          <Label x={150} y={54} anchor="middle" isValue>{output}</Label>
          <Capacitor x={90} y={80} branch={first} />
          <Capacitor x={210} y={80} branch={second} />
          <Node x={90} y={80} />
          <Node x={210} y={80} />
          <Ground x={90} y={160} />
          <Ground x={210} y={160} />
        </>
      )}
      {kind === 'feedback' && (
        <>
          <rect x={16} y={22} width={92} height={104} rx={6} className="fill-muted" />
          <Label x={62} y={70} anchor="middle">Regulator</Label>
          <Label x={102} y={38} anchor="end" isSmall>OUT</Label>
          <Label x={102} y={116} anchor="end" isSmall>{fields.reference === 'output' ? 'ADJ' : 'FB'}</Label>
          <path d="M108 32H276M108 112H176" />
          <Resistor x={176} y={32} branch={first} />
          <Resistor x={176} y={112} branch={second} />
          <Node x={176} y={32} />
          <Node x={176} y={112} />
          <Terminal x={280} y={32} />
          <Label x={300} y={18} anchor="end" isValue>{output}</Label>
          <Ground x={176} y={192} />
        </>
      )}
    </svg>
  )
}

function Label({ x, y, anchor = 'start', isValue, isSmall, children }: {
  x: number
  y: number
  anchor?: 'start' | 'middle' | 'end'
  isValue?: boolean
  isSmall?: boolean
  children: ReactNode
}) {
  return (
    <text
      x={x}
      y={y}
      textAnchor={anchor}
      className={cn('fill-muted-foreground stroke-none', isSmall ? 'text-[10px]' : 'text-[13px]', isValue && 'fill-primary font-semibold')}
    >
      {children}
    </text>
  )
}

const Terminal = ({ x, y }: { x: number; y: number }) => <circle cx={x} cy={y} r={4} />
const Node = ({ x, y }: { x: number; y: number }) => <circle cx={x} cy={y} r={3} className="fill-foreground" />
const Ground = ({ x, y }: { x: number; y: number }) => <path d={`M${x} ${y}v8m-14 0h28m-23 6h18m-13 6h8`} />

interface PlaceProps {
  x: number
  y: number
  branch: Branch
  /** From left to right instead of from top to bottom. */
  isLevel?: boolean
}

/** The name and value of a part: beside it, or above it if it lies flat. */
function Place({ x, y, branch, isLevel, children }: PlaceProps & { children: ReactNode }) {
  const anchor = isLevel ? 'middle' : 'start'
  const left = isLevel ? x + 40 : x + 28
  return (
    <>
      <g transform={`translate(${x} ${y})${isLevel ? ' rotate(-90)' : ''}`}>{children}</g>
      <Label x={left} y={isLevel ? y - 40 : y + 36} anchor={anchor}>{branch.name}</Label>
      <Label x={left} y={isLevel ? y - 24 : y + 52} anchor={anchor} isValue>{branch.text}</Label>
    </>
  )
}

function Resistor(props: PlaceProps) {
  const { join } = props.branch
  return (
    <Place {...props}>
      {join === 'series' ? (
        <path d="M0 0V8M-8 8h16v28h-16zM0 36v8M-8 44h16v28h-16zM0 72v8" />
      ) : join === 'parallel' ? (
        <path d="M0 0V10M-12 20V10H12V20M-18 20h12v40h-12zM6 20h12v40h-12zM-12 60v10H12V60M0 70v10" />
      ) : (
        <path d="M0 0V18M-8 18h16v44h-16zM0 62v18" />
      )}
    </Place>
  )
}

function Capacitor(props: PlaceProps) {
  return (
    <Place {...props}>
      <path d="M0 0V36M-14 36h28M-14 44h28M0 44v36" />
    </Place>
  )
}

function Led({ x, y, light }: { x: number; y: number; light: string }) {
  return (
    <g transform={`translate(${x} ${y})`}>
      <path d="M0 0V28M0 48V80M-12 48h24" />
      <path d="M-12 28h24L0 48z" style={{ fill: light }} />
      <path d="M17 34l9 -7m-5 0h5v5M19 43l9 -7m-5 0h5v5" />
    </g>
  )
}
