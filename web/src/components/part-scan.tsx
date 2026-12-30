/** Finding a part from a photo of a label: one that the app printed, or the label of a supplier on its bag. */
import { ScanLineIcon } from 'lucide-react'
import { useRef } from 'react'
import { useNavigate } from 'react-router'

import { BusyButton } from '@/components/common'
import { request } from '@/lib/api'
import { scanPhoto } from '@/lib/barcodes'
import { readOwnCode } from '@/lib/labels'
import { useChange } from '@/lib/queries'
import type { Label } from '@/lib/types'

export function PartScan() {
  const navigate = useNavigate()
  const picker = useRef<HTMLInputElement>(null)
  const scan = useChange(async (photo: File) => {
    const codes = await scanPhoto(photo)
    if (!codes.length) throw new Error('No code was found. Fill most of the photo with the label, and keep it sharp.')
    const own = codes.map(readOwnCode).find(Boolean)
    if (own?.kind === 'part') return void navigate(`/parts?${new URLSearchParams({ selected: own.value })}`)
    if (own?.kind === 'place') return void navigate(`/parts?${new URLSearchParams({ location: own.value })}`)
    const { labels } = await request<{ labels: (Label | null)[] }>('orders/labels', { method: 'POST', body: { codes } })
    const number = labels.find((label) => label?.manufacturer_part_number || label?.supplier_part_number)
    if (!number) throw new Error('This code is not from a label of the app, DigiKey, Mouser or LCSC.')
    navigate(`/parts?${new URLSearchParams({ q: number.manufacturer_part_number || number.supplier_part_number })}`)
  })
  return (
    <>
      <BusyButton variant="outline" size="sm" className="pointer-coarse:h-10" busy={scan.isPending} onClick={() => picker.current?.click()} title="Open a part or a location from a photo of its label">
        <ScanLineIcon /> Scan a label
      </BusyButton>
      <input
        ref={picker}
        type="file"
        accept="image/*"
        capture="environment"
        hidden
        aria-label="Photo of a label"
        onChange={(event) => {
          const photo = event.target.files?.[0]
          event.target.value = ''
          if (photo) scan.mutate(photo)
        }}
      />
    </>
  )
}
