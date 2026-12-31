/** Tabs that are links, so that each one has an address of its own. */
import { cn } from 'cn'
import type { LucideIcon } from 'lucide-react'
import { useLayoutEffect, useRef } from 'react'
import { Link } from 'react-router'

export interface TabItem {
  to: string
  label: string
  icon: LucideIcon
  isActive: boolean
  count?: number
  /** Its number asks for something to be done. */
  isUrgent?: boolean
}

/** replace: Back then leaves the page, instead of going through the tabs. */
export function TabNav({ label, tabs, replace }: { label: string; tabs: TabItem[]; replace?: boolean }) {
  const nav = useRef<HTMLElement>(null)
  const active = tabs.find(({ isActive }) => isActive)?.label
  // On a phone the open tab can be outside of the row. Only the row scrolls, not the page.
  useLayoutEffect(() => {
    const row = nav.current
    const tab = row?.querySelector('[aria-current=page]')
    if (!row || !tab) return
    const center = () => {
      const [around, inside] = [row.getBoundingClientRect(), tab.getBoundingClientRect()]
      row.scrollLeft += inside.left + inside.width / 2 - (around.left + around.width / 2)
    }
    center()
    // The tabs get wider when the font has loaded, or when one of them gets a number.
    const observer = new ResizeObserver(center)
    observer.observe(row.firstElementChild!)
    for (const item of row.querySelectorAll('li')) observer.observe(item)
    return () => observer.disconnect()
  }, [active])
  return (
    <nav ref={nav} aria-label={label} className="-mx-4 overflow-x-auto border-b px-4 md:mx-0 md:px-0">
      <ul className="flex gap-1">
        {tabs.map(({ to, label: text, icon: Icon, isActive, count, isUrgent }) => (
          <li key={text}>
            <Link
              to={to}
              replace={replace}
              preventScrollReset
              aria-current={isActive ? 'page' : undefined}
              className={cn(
                'relative flex h-10 items-center gap-2 px-3 text-sm font-medium whitespace-nowrap text-muted-foreground outline-none hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50 pointer-coarse:h-12',
                isActive && 'text-foreground after:absolute after:inset-x-2 after:-bottom-px after:h-0.5 after:rounded-full after:bg-primary',
              )}
            >
              <Icon className="size-4" aria-hidden /> {text}
              {!!count && (
                <span
                  className={cn(
                    'rounded-full px-1.5 text-xs leading-5 tabular-nums',
                    isUrgent ? 'bg-warning/16 text-warning' : 'bg-muted text-muted-foreground',
                  )}
                >
                  {count}
                </span>
              )}
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  )
}
