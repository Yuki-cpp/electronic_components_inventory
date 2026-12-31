/** Saving parts to a file that another inventory can add, with or without their files and stock history. */
import { FileJsonIcon } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'

import { BusyButton } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { downloadFile } from '@/lib/api'
import { showProblem } from '@/lib/queries'
import { count } from '@/lib/text'

/** Which parts: the ticked ones, those that the filters find, or all. */
export type ExportScope = { ids: string[] } | { filters: Record<string, string> } | 'all'

export function ExportDialog({ scope, total, onClose }: { scope: ExportScope; total?: number; onClose: () => void }) {
  const [withFiles, setWithFiles] = useState(false)
  const [withHistory, setWithHistory] = useState(false)
  const [isBusy, setIsBusy] = useState(false)
  const which =
    scope === 'all'
      ? 'every part of the inventory'
      : 'ids' in scope
        ? count(scope.ids.length, 'selected part')
        : total === undefined
          ? 'the parts shown'
          : `the ${count(total, 'part')} shown`
  const save = async () => {
    setIsBusy(true)
    try {
      const name = await downloadFile('exchange/export', { ...(scope === 'all' ? {} : scope), files: withFiles, history: withHistory })
      toast.success(`Saved to ${name}.`)
      onClose()
    } catch (error) {
      showProblem(error)
    } finally {
      setIsBusy(false)
    }
  }
  return (
    <Dialog open onOpenChange={(isOpen) => !isOpen && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Save parts to a file</DialogTitle>
          <DialogDescription>
            Saves {which} with their details, custom fields, datasheet values, companions and power profiles. Another inventory can add them with{' '}
            <b className="font-medium">Parts from a file</b>, and choose what happens to parts it has already.
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-3 text-sm">
          <label className="flex items-start gap-2">
            <Checkbox className="mt-0.5" checked={withFiles} onCheckedChange={(checked) => setWithFiles(checked === true)} />
            <span>
              With their datasheets and KiCad files
              <span className="block text-muted-foreground">The file can get large.</span>
            </span>
          </label>
          <label className="flex items-start gap-2">
            <Checkbox className="mt-0.5" checked={withHistory} onCheckedChange={(checked) => setWithHistory(checked === true)} />
            <span>
              With their stock history
              <span className="block text-muted-foreground">It shows in the other inventory, but cannot be undone there.</span>
            </span>
          </label>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>
            Cancel
          </Button>
          <BusyButton busy={isBusy} onClick={save}>
            <FileJsonIcon /> Save the file
          </BusyButton>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
