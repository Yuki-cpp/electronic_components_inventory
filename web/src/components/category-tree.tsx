import { cn } from 'cn'
import { ChevronRightIcon } from 'lucide-react'
import { useState } from 'react'

import type { CategoryNode } from '@/lib/types'

interface Props {
  nodes: CategoryNode[]
  total: number
  group: string
  onChoose: (group: string) => void
}

/** The groups of parts with how many each one has. */
export function CategoryTree({ nodes, total, group, onChoose }: Props) {
  // What was opened or closed by hand. The app says which groups lead to the chosen one.
  const [opened, setOpened] = useState<Record<string, boolean>>({})

  const row = (label: string, value: string, count: number, isSelected: boolean) => (
    <button
      type="button"
      aria-current={isSelected ? 'true' : undefined}
      onClick={() => onChoose(value)}
      className="flex min-w-0 flex-1 items-center justify-between gap-2 rounded-md px-2 py-1.5 text-left text-sm outline-none hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50 aria-[current]:bg-accent aria-[current]:font-medium pointer-coarse:py-2.5"
    >
      <span className="min-w-0 wrap-anywhere">{label}</span>
      <span className="text-xs text-muted-foreground tabular-nums">{count}</span>
    </button>
  )

  const branch = (list: CategoryNode[], depth: number) => (
    <ul className={cn(depth > 0 && 'ml-3 border-l pl-1')}>
      {list.map((node) => {
        const isOpen = opened[node.group] ?? node.is_open
        return (
          <li key={node.group}>
            <div className="flex items-center">
              {node.children.length ? (
                <button
                  type="button"
                  aria-expanded={isOpen}
                  aria-label={`${isOpen ? 'Close' : 'Open'} ${node.label}`}
                  onClick={() => setOpened({ ...opened, [node.group]: !isOpen })}
                  className="grid size-6 shrink-0 place-items-center rounded outline-none hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50 pointer-coarse:size-9"
                >
                  <ChevronRightIcon className={cn('size-3.5 transition-transform', isOpen && 'rotate-90')} />
                </button>
              ) : (
                <span className="w-6 shrink-0 pointer-coarse:w-9" />
              )}
              {row(node.label, node.group, node.count, node.is_selected)}
            </div>
            {isOpen && node.children.length > 0 && branch(node.children, depth + 1)}
          </li>
        )
      })}
    </ul>
  )

  return (
    <nav aria-label="Part groups" className="space-y-1">
      <div className="flex">{row('All parts', '', total, !group)}</div>
      {branch(nodes, 0)}
    </nav>
  )
}
