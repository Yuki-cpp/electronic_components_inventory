/**
 * The mark of a supplier or a source of KiCad files.
 *
 * These are plain badges in the colors of each company, not their logos: the logos are trademarks, and their owners
 * decide where they may be shown. Put an SVG file of a mark in MARKS to show it instead.
 */
import { cn } from 'cn'

export type Provider = 'digikey' | 'mouser' | 'lcsc' | 'partreel' | 'easyeda' | 'kicad'

const BADGES: Record<Provider, { letters: string; name: string; color: string; text?: string }> = {
  digikey: { letters: 'DK', name: 'DigiKey', color: '#cc0000' },
  mouser: { letters: 'M', name: 'Mouser', color: '#0b4f9c' },
  lcsc: { letters: 'LC', name: 'LCSC', color: '#1f6fd6' },
  partreel: { letters: 'PR', name: 'PartReel', color: '#6d3fc9' },
  easyeda: { letters: 'EE', name: 'EasyEDA', color: '#2b8a3e' },
  kicad: { letters: 'Ki', name: 'KiCad', color: '#314cb0' },
}

/** Addresses of mark images, by provider, for those that may be shown. None are bundled. */
const MARKS: Partial<Record<Provider, string>> = {}

export function ProviderLogo({ provider, className }: { provider: Provider; className?: string }) {
  const badge = BADGES[provider]
  const mark = MARKS[provider]
  if (mark) return <img src={mark} alt="" className={cn('size-8 shrink-0 rounded-md object-contain', className)} />
  return (
    <span
      aria-hidden
      className={cn(
        'grid size-8 shrink-0 place-items-center rounded-md text-[0.7rem] font-bold tracking-tight text-white shadow-sm',
        className,
      )}
      style={{ background: badge.color }}
    >
      {badge.letters}
    </span>
  )
}

export const providerName = (provider: Provider) => BADGES[provider].name
