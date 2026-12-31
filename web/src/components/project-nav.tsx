/** The pages of a project, as tabs under its name, so that each is one click away. */
import {
  BoxIcon,
  CableIcon,
  CalculatorIcon,
  ClipboardListIcon,
  CpuIcon,
  LucideIcon,
  PuzzleIcon,
  WorkflowIcon,
  ZapIcon,
  type LucideIcon,
} from 'lucide-react'
import { useLocation } from 'react-router'

import { TabNav } from '@/components/tab-nav'

const TABS: { path: string; label: string; icon: LucideIcon }[] = [
  { path: '', label: 'Parts', icon: ClipboardListIcon },
  { path: '/diagram', label: 'Diagram', icon: WorkflowIcon },
  { path: '/power', label: 'Power', icon: ZapIcon },
  { path: '/connections', label: 'Connections', icon: CableIcon },
  { path: '/companions', label: 'Companions', icon: PuzzleIcon },
  { path: '/pins', label: 'Pins', icon: CpuIcon },
  { path: '/tray', label: '3D tray', icon: BoxIcon },
  { path: '/calculators', label: 'Calculators', icon: CalculatorIcon },
]

export function ProjectNav({ project, counts }: { project: number | string; counts?: Partial<Record<string, number>> }) {
  const { pathname } = useLocation()
  return (
    <TabNav
      label="Project"
      tabs={TABS.map(({ path, label, icon }) => {
        const to = `/projects/${project}${path}`
        return { to, label, icon, isActive: pathname === to, count: counts?.[label], isUrgent: true }
      })}
    />
  )
}
