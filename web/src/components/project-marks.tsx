import { cn } from 'cn'

import { Badge } from '@/components/ui/badge'
import { STATUSES } from '@/lib/projects'
import type { ProjectStatus } from '@/lib/types'

const COLORS: Record<ProjectStatus, string> = {
  idea: 'bg-muted text-muted-foreground',
  building: 'bg-warning/16 text-warning',
  done: 'bg-success/15 text-success',
}

export function StatusBadge({ status, className }: { status: ProjectStatus; className?: string }) {
  return (
    <Badge variant="secondary" className={cn(COLORS[status], className)}>
      {STATUSES[status]}
    </Badge>
  )
}
