/** The pages of a project, as tabs under its name, so that its power, companions and calculators are one click away. */
import { cn } from 'cn'
import { CalculatorIcon, ClipboardListIcon, PuzzleIcon, ZapIcon, type LucideIcon } from 'lucide-react'
import { NavLink } from 'react-router'

const TABS: { path: string; label: string; icon: LucideIcon }[] = [
  { path: '', label: 'Parts', icon: ClipboardListIcon },
  { path: '/power', label: 'Power', icon: ZapIcon },
  { path: '/companions', label: 'Companions', icon: PuzzleIcon },
  { path: '/calculators', label: 'Calculators', icon: CalculatorIcon },
]

export function ProjectNav({ project, counts }: { project: number | string; counts?: Partial<Record<string, number>> }) {
  return (
    <nav aria-label="Project" className="-mx-4 overflow-x-auto border-b px-4 md:mx-0 md:px-0">
      <ul className="flex gap-1">
        {TABS.map(({ path, label, icon: Icon }) => (
          <li key={label}>
            <NavLink
              end
              to={`/projects/${project}${path}`}
              className={({ isActive }) =>
                cn(
                  'relative flex h-10 items-center gap-2 px-3 text-sm font-medium whitespace-nowrap text-muted-foreground outline-none hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50 pointer-coarse:h-12',
                  isActive && 'text-foreground after:absolute after:inset-x-2 after:-bottom-px after:h-0.5 after:rounded-full after:bg-primary',
                )
              }
            >
              <Icon className="size-4" aria-hidden /> {label}
              {!!counts?.[label] && (
                <span className="rounded-full bg-warning/16 px-1.5 text-xs leading-5 text-warning tabular-nums">{counts[label]}</span>
              )}
            </NavLink>
          </li>
        ))}
      </ul>
    </nav>
  )
}
