import {
  ArchiveIcon,
  BoxesIcon,
  CalculatorIcon,
  CircuitBoardIcon,
  FileDownIcon,
  FolderKanbanIcon,
  Grid3x3Icon,
  LogOutIcon,
  MonitorIcon,
  MoonIcon,
  PlusIcon,
  SettingsIcon,
  ShoppingCartIcon,
  SunIcon,
  TagsIcon,
  TriangleAlertIcon,
  type LucideIcon,
} from 'lucide-react'
import { useEffect, type ReactNode } from 'react'
import { Link, useLocation, useNavigate } from 'react-router'

import { JobStatus } from '@/components/job-status'
import { Logo } from '@/components/logo'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupContent,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarInset,
  SidebarMenu,
  SidebarMenuBadge,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarProvider,
  SidebarRail,
  SidebarTrigger,
  useSidebar,
} from '@/components/ui/sidebar'
import { request } from '@/lib/api'
import { useStored } from '@/lib/hooks'
import { showProblem, useApp, useSession } from '@/lib/queries'
import { isPlainKey, SEARCH_ID } from '@/lib/keys'
import { THEMES, useTheme, type Theme } from '@/lib/theme'

interface Item {
  to: string
  label: string
  icon: LucideIcon
  badge?: number
}

/** "/" goes to the search from any page. */
function useSearchKey() {
  const navigate = useNavigate()
  useEffect(() => {
    const listen = (event: KeyboardEvent) => {
      if (event.key !== '/' || !isPlainKey(event)) return
      event.preventDefault()
      const field = document.getElementById(SEARCH_ID) as HTMLInputElement | null
      if (!field) void navigate('/parts', { state: { isSearching: true } })
      field?.focus()
      field?.select()
    }
    window.addEventListener('keydown', listen)
    return () => window.removeEventListener('keydown', listen)
  }, [navigate])
}

export function Shell({ children }: { children: ReactNode }) {
  useSearchKey()
  const [isOpen, setIsOpen] = useStored('sidebar', true)
  return (
    <SidebarProvider open={isOpen} onOpenChange={setIsOpen}>
      <Navigation />
      <SidebarInset className="min-w-0">
        <header className="sticky top-0 z-20 flex h-14 shrink-0 items-center gap-2 border-b bg-background px-3 md:hidden">
          <SidebarTrigger className="size-10" aria-label="Open the menu" />
          <Link to="/parts" className="flex items-center gap-2 font-semibold">
            <Logo className="size-6" /> Component Inventory
          </Link>
          <Button asChild size="icon" variant="ghost" className="ml-auto size-10">
            <Link to="/parts/new" aria-label="Add a part">
              <PlusIcon />
            </Link>
          </Button>
        </header>
        <JobStatus />
        {children}
      </SidebarInset>
    </SidebarProvider>
  )
}

function Navigation() {
  const { counts, version } = useApp()
  const { data: session } = useSession()
  const groups: { label: string; items: Item[] }[] = [
    {
      label: 'Inventory',
      items: [
        { to: '/parts', label: 'All parts', icon: BoxesIcon, badge: counts.parts },
        { to: '/parts?stock=low', label: 'Running low', icon: TriangleAlertIcon, badge: counts.low },
        { to: '/locations', label: 'Storage locations', icon: ArchiveIcon },
        { to: '/matrix', label: 'Stock matrix', icon: Grid3x3Icon },
      ],
    },
    {
      label: 'Add parts',
      items: [
        { to: '/parts/new', label: 'Add one part', icon: PlusIcon },
        { to: '/import', label: 'Import an order', icon: FileDownIcon },
      ],
    },
    {
      label: 'Use parts',
      items: [
        { to: '/projects', label: 'Projects', icon: FolderKanbanIcon, badge: counts.projects },
        { to: '/calculators', label: 'Calculators', icon: CalculatorIcon },
        { to: '/refill', label: 'Refill list', icon: ShoppingCartIcon, badge: counts.refill },
        { to: '/library', label: 'KiCad library', icon: CircuitBoardIcon, badge: counts.library },
      ],
    },
  ]
  return (
    <Sidebar collapsible="icon">
      <SidebarHeader>
        <SidebarMenu>
          <SidebarMenuItem>
            <SidebarMenuButton size="lg" asChild tooltip="Component Inventory">
              <Link to="/parts">
                <Logo className="size-8" />
                <span className="grid leading-tight">
                  <span className="font-semibold">Component Inventory</span>
                  <span className="text-xs text-muted-foreground">Version {version}</span>
                </span>
              </Link>
            </SidebarMenuButton>
          </SidebarMenuItem>
        </SidebarMenu>
      </SidebarHeader>
      <SidebarContent>
        <nav aria-label="Main">
          {groups.map((group) => (
            <SidebarGroup key={group.label}>
              <SidebarGroupLabel>{group.label}</SidebarGroupLabel>
              <SidebarGroupContent>
                <SidebarMenu>
                  {group.items.map((item) => (
                    <NavigationItem key={item.to} {...item} />
                  ))}
                </SidebarMenu>
              </SidebarGroupContent>
            </SidebarGroup>
          ))}
        </nav>
      </SidebarContent>
      <SidebarFooter>
        <SidebarMenu>
          <NavigationItem to="/settings/lists" label="Dropdown lists" icon={TagsIcon} />
          <NavigationItem to="/settings" label="Settings" icon={SettingsIcon} />
          <SidebarMenuItem>
            <ThemeMenu />
          </SidebarMenuItem>
          {session?.has_password && (
            <SidebarMenuItem>
              <SidebarMenuButton tooltip="Sign out" onClick={signOut}>
                <LogOutIcon /> <span>Sign out</span>
              </SidebarMenuButton>
            </SidebarMenuItem>
          )}
        </SidebarMenu>
      </SidebarFooter>
      <SidebarRail />
    </Sidebar>
  )
}

async function signOut() {
  try {
    await request('session', { method: 'DELETE' })
    // A fresh page, so that nothing of the inventory stays in memory.
    window.location.assign('/')
  } catch (error) {
    showProblem(error)
  }
}

function NavigationItem({ to, label, icon: Icon, badge }: Item) {
  const { pathname, search } = useLocation()
  const { setOpenMobile } = useSidebar()
  // The page of a part belongs to the list it was opened from.
  const place = pathname === '/parts/details' ? '/parts' : pathname
  const isLow = place === '/parts' && new URLSearchParams(search).get('stock') === 'low'
  const path = to.split('?')[0]
  // A project has a page of its own, below the list.
  const isBelow = path === '/projects' && pathname.startsWith('/projects/')
  const isCurrent = isBelow || (place === path && (path !== '/parts' || isLow === to.includes('stock=low')))
  return (
    <SidebarMenuItem>
      <SidebarMenuButton asChild isActive={isCurrent} tooltip={label}>
        <Link to={to} aria-current={isCurrent ? 'page' : undefined} onClick={() => setOpenMobile(false)}>
          <Icon /> <span>{label}</span>
        </Link>
      </SidebarMenuButton>
      {badge !== undefined && badge > 0 && <SidebarMenuBadge>{badge.toLocaleString('en-US')}</SidebarMenuBadge>}
    </SidebarMenuItem>
  )
}

const THEME_ICONS: Record<Theme, LucideIcon> = { system: MonitorIcon, light: SunIcon, dark: MoonIcon }

function ThemeMenu() {
  const { theme, setTheme } = useTheme()
  const Icon = THEME_ICONS[theme]
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <SidebarMenuButton tooltip="Appearance">
          <Icon /> <span>Appearance</span>
        </SidebarMenuButton>
      </DropdownMenuTrigger>
      <DropdownMenuContent side="top" align="start">
        <DropdownMenuRadioGroup value={theme} onValueChange={(value) => setTheme(value as Theme)}>
          {THEMES.map((option) => (
            <DropdownMenuRadioItem key={option.value} value={option.value}>
              {option.label}
            </DropdownMenuRadioItem>
          ))}
        </DropdownMenuRadioGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
