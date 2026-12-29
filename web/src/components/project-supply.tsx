/** What a project gives, so that other projects can use it like a regulator or a battery. */
import { PencilIcon, PlugZapIcon } from 'lucide-react'
import { useState } from 'react'

import { Button } from '@/components/ui/button'
import { ValuesForm } from '@/components/values-form'
import { useProjectValues } from '@/lib/queries'
import { joinNames } from '@/lib/text'

export function ProjectSupply({ project, name }: { project: number; name: string }) {
  const { data } = useProjectValues(String(project))
  const [isEditing, setIsEditing] = useState(false)
  if (!data) return null
  const { values, missing, used_in } = data
  return (
    <section aria-label="Use in other projects" className="space-y-2 text-sm">
      <h2 className="font-semibold">Use in other projects</h2>
      {values.length ? (
        <>
          <dl className="grid gap-y-1">
            {values.map((value) => (
              <div key={value.name} className="flex justify-between gap-3">
                <dt className="text-muted-foreground">{value.label}</dt>
                <dd className="text-right">{value.text}</dd>
              </div>
            ))}
          </dl>
          {missing.length > 0 && <p className="text-warning">To make a rail by itself, it also needs: {joinNames(missing).toLowerCase()}.</p>}
        </>
      ) : (
        <p className="text-muted-foreground">
          Does it give power, like a buck converter does? Enter what it gives, and it makes a supply rail in the projects you add it to.
        </p>
      )}
      {used_in.length > 0 && <p className="wrap-anywhere">Used in {joinNames(used_in)}.</p>}
      <Button variant="outline" size="sm" className="pointer-coarse:h-11" onClick={() => setIsEditing(true)}>
        {values.length ? (
          <>
            <PencilIcon /> Edit what it gives
          </>
        ) : (
          <>
            <PlugZapIcon /> Make it a power source
          </>
        )}
      </Button>
      {isEditing && (
        <ValuesForm
          title={`What ${name} gives`}
          text="Leave empty what you do not know. Give the unit, such as 2 A."
          hint="These values are from its power budget. Check them before you save."
          path={`projects/${project}/values`}
          kind={data.kind || 'regulator'}
          kinds={data.kinds}
          none={values.length ? 'No power source' : undefined}
          saved={values}
          suggested={data.suggested}
          onClose={() => setIsEditing(false)}
        />
      )}
    </section>
  )
}
