/** Importing an order from the barcodes on its bags. */
import { ScanLineIcon, XIcon } from 'lucide-react'
import { useRef, useState } from 'react'
import { useNavigate } from 'react-router'

import { BusyButton, Problem } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { request } from '@/lib/api'
import { scanPhoto } from '@/lib/barcodes'
import { useApp, useChange } from '@/lib/queries'
import { count, joinNames } from '@/lib/text'
import type { Label } from '@/lib/types'

interface Scanned extends Label {
  code: string
}

export function LabelScan() {
  const { enabled, shops } = useApp()
  const navigate = useNavigate()
  const picker = useRef<HTMLInputElement>(null)
  const [labels, setLabels] = useState<Scanned[]>([])
  const names = joinNames(enabled.map(({ name }) => name), 'or')

  // A photo changes nothing in the inventory, but this shows its progress and problems like other actions do.
  const scan = useChange(
    async (photos: File[]) => {
      const codes: string[] = []
      // One after the other, because each needs a lot of memory.
      for (const photo of photos) codes.push(...(await scanPhoto(photo)))
      if (!codes.length) {
        throw new Error('No barcode was found. Fill most of the photo with the label, keep it flat and sharp, and avoid reflections.')
      }
      const reply = await request<{ labels: (Label | null)[] }>('orders/labels', { method: 'POST', body: { codes } })
      const found = reply.labels.flatMap((label, index) => (label ? [{ ...label, code: codes[index] }] : []))
      if (!found.length) throw new Error('This barcode is not from a DigiKey, Mouser or LCSC label. Use the square one on the bag.')
      const usable = found.filter(({ supplier }) => enabled.some(({ key }) => key === supplier))
      if (!usable.length) throw new Error(`This label is from ${found[0].supplier_name}, which is turned off in Settings.`)
      const known = new Set(labels.map(({ code }) => code))
      const added = usable.filter(({ code }) => !known.has(code) && known.add(code))
      if (!added.length) throw new Error('You already scanned this label.')
      setLabels([...labels, ...added])
    },
    { quiet: true },
  )
  const start = useChange(
    ({ path, body }: { key: string; path: string; body: unknown }) =>
      request<{ token: string }>(path, { method: 'POST', body }),
    { quiet: true, onSuccess: ({ token }) => void navigate(`/import?review=${token}`) },
  )
  const startButton = (key: string, path: string, body: unknown, text: string, isMain: boolean) => (
    <BusyButton
      key={key}
      variant={isMain ? 'default' : 'outline'}
      busy={start.isPending && start.variables.key === key}
      disabled={start.isPending || scan.isPending}
      onClick={() => start.mutate({ key, path, body })}
    >
      {text}
    </BusyButton>
  )

  return (
    <Card role="region" aria-label="From a label">
      <CardHeader>
        <CardTitle>From the label on a bag</CardTitle>
        <CardDescription>
          On your phone, take a photo of the square barcode on a {names} bag.{' '}
          {shops.length > 0 &&
            `${enabled.length > shops.length ? `For ${joinNames(shops.map(({ name }) => name))}, one` : 'One'} bag is enough to find its whole order. `}
          The photo is read on this device and not saved.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <Problem error={scan.error ?? start.error} />
        <input
          ref={picker}
          type="file"
          accept="image/*"
          // Opens the camera on a phone. This also works without an encrypted connection, unlike a live picture.
          capture="environment"
          multiple
          hidden
          aria-label="Photo of a label"
          onChange={(event) => {
            const photos = [...(event.target.files ?? [])]
            // So that choosing the same file again counts as a change.
            event.target.value = ''
            start.reset()
            if (photos.length) scan.mutate(photos)
          }}
        />
        <BusyButton
          variant={labels.length ? 'outline' : 'default'}
          className="max-sm:w-full"
          busy={scan.isPending}
          disabled={start.isPending}
          onClick={() => picker.current?.click()}
        >
          {!scan.isPending && <ScanLineIcon />}
          {scan.isPending ? 'Reading the photo…' : labels.length ? 'Scan another label' : 'Scan a label'}
        </BusyButton>
        {enabled.map((supplier) => {
          const own = labels.filter((label) => label.supplier === supplier.key)
          if (!own.length) return null
          const orders = supplier.can_read_orders ? [...new Set(own.map((label) => label.order_number).filter(Boolean))] : []
          const bags = own.filter((label) => label.manufacturer_part_number)
          return (
            <section key={supplier.key} aria-label={`${supplier.name} labels`} className="space-y-3 rounded-lg border p-4">
              <ul className="divide-y text-sm">
                {own.map((label) => (
                  <li key={label.code} className="flex items-center gap-3 py-2 first:pt-0">
                    <div className="min-w-0 flex-1">
                      <p className="font-medium wrap-anywhere">{label.manufacturer_part_number || 'Label without a part'}</p>
                      <p className="text-muted-foreground wrap-anywhere">
                        {[
                          label.quantity > 0 && count(label.quantity, 'piece'),
                          `${supplier.name}${label.order_number && ` order ${label.order_number}`}`,
                        ]
                          .filter(Boolean)
                          .join(' · ')}
                      </p>
                    </div>
                    <Button
                      variant="ghost"
                      size="icon"
                      aria-label={`Remove the label of ${label.manufacturer_part_number || `order ${label.order_number}`}`}
                      onClick={() => setLabels(labels.filter(({ code }) => code !== label.code))}
                    >
                      <XIcon />
                    </Button>
                  </li>
                ))}
              </ul>
              {!orders.length && bags.length > 0 && (
                <p className="text-sm text-muted-foreground">
                  {supplier.can_read_orders
                    ? 'These labels have no order number that the app can use.'
                    : supplier.key === 'lcsc'
                      ? 'The app cannot open your LCSC orders.'
                      : `The app cannot open your ${supplier.name} orders yet.`}{' '}
                  Scan every bag to import the order{supplier.key === 'lcsc' && ', or choose its file below'}.
                </p>
              )}
              <div className="flex flex-wrap gap-2 max-sm:flex-col">
                {orders.map((number, index) =>
                  startButton(
                    `${supplier.key} ${number}`,
                    'orders/number',
                    { supplier: supplier.key, order_number: number },
                    `Get whole order ${number}`,
                    index === 0,
                  ),
                )}
                {bags.length > 0 &&
                  startButton(
                    supplier.key,
                    'orders/bags',
                    { codes: bags.map(({ code }) => code) },
                    `Import only ${bags.length === 1 ? 'this bag' : `these ${bags.length} bags`}`,
                    !orders.length,
                  )}
              </div>
            </section>
          )
        })}
      </CardContent>
    </Card>
  )
}
