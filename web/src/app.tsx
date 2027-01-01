import { useQueryClient } from '@tanstack/react-query'
import { SearchXIcon } from 'lucide-react'
import { lazy, Suspense, useEffect } from 'react'
import { Link, Route, Routes, useLocation } from 'react-router'

import { Empty, Loading, Page, Problem } from '@/components/common'
import { Shell } from '@/components/shell'
import { Button } from '@/components/ui/button'
import { Toaster } from '@/components/ui/sonner'
import { onSignedOut } from '@/lib/api'
import { useOverview, useSession } from '@/lib/queries'
import type { Session } from '@/lib/types'
import { BuildPage } from '@/pages/build'
import { CalculatorsPage } from '@/pages/calculators'
import { CatalogPage } from '@/pages/catalog'
import { ConnectionsPage } from '@/pages/connections'
import { DiagramPage } from '@/pages/diagram'
import { HomePage } from '@/pages/home'
import { ChoicesPage } from '@/pages/choices'
import { ImportPage } from '@/pages/import'
import { ImportPartsPage } from '@/pages/import-parts'
import { LabelsPage } from '@/pages/labels'
import { LibraryPage } from '@/pages/library'
import { LocationsPage } from '@/pages/locations'
import { MatrixPage } from '@/pages/matrix'
import { EditPartPage, NewPartPage } from '@/pages/part-form'
import { PartPage } from '@/pages/part'
import { PartsPage } from '@/pages/parts'
import { PlanPage } from '@/pages/plan'
import { ProjectComparePage } from '@/pages/project-compare'
import { PowerPage } from '@/pages/power'
import { PartProfilePage, ProjectProfilePage } from '@/pages/profile'
import { ProjectCalculatorsPage } from '@/pages/project-calculators'
import { ProjectCompanionsPage } from '@/pages/project-companions'
import { ProjectPage } from '@/pages/project'
import { ProjectsPage } from '@/pages/projects'
import { RefillPage } from '@/pages/refill'
import { SettingsPage } from '@/pages/settings'
import { StatisticsPage } from '@/pages/statistics'
import { SetupPage, SignInPage } from '@/pages/sign-in'
import { SupplyDesignerPage } from '@/pages/supply-designer'

// With the previews, which no other page needs at once.
const AdjustModelPage = lazy(() => import('@/pages/adjust-model'))
const SymbolPinsPage = lazy(() => import('@/pages/symbol-pins'))
const PinTablePage = lazy(() => import('@/pages/pin-table'))
const PinsPage = lazy(() => import('@/pages/pins'))
const ProjectTrayPage = lazy(() => import('@/pages/project-tray'))
const ComparePage = lazy(() => import('@/pages/compare'))

export function App() {
  return (
    <>
      <Gate />
      <Toaster position="bottom-right" closeButton />
    </>
  )
}

/** Shows the app only to who is signed in. The API checks every request too: this only decides what to show. */
function Gate() {
  const client = useQueryClient()
  const session = useSession()
  useEffect(
    () =>
      onSignedOut(() => {
        client.setQueryData<Session>(['session'], (old) => old && { ...old, state: 'signed-out' })
        // Nothing of the inventory stays behind in the page.
        client.removeQueries({ predicate: (query) => query.queryKey[0] !== 'session' })
      }),
    [client],
  )
  if (session.data?.state === 'signed-in') return <SignedIn />
  if (session.data?.state === 'setup') return <SetupPage session={session.data} />
  if (session.data) return <SignInPage session={session.data} />
  return <Starting error={session.error} onRetry={() => session.refetch()} />
}

function Starting({ error, onRetry }: { error: unknown; onRetry: () => void }) {
  return (
    <div className="mx-auto flex min-h-svh max-w-md flex-col items-center justify-center gap-4 p-6">
      {error ? (
        <>
          <Problem error={error} />
          <Button onClick={onRetry}>Try again</Button>
        </>
      ) : (
        <Loading>Opening your inventory…</Loading>
      )}
    </div>
  )
}

function SignedIn() {
  const overview = useOverview()
  if (!overview.data) return <Starting error={overview.error} onRetry={() => overview.refetch()} />
  return (
    <Shell>
      <Routes>
        <Route path="/" element={<HomePage />} />
        <Route path="/parts" element={<PartsPage />} />
        <Route path="/parts/details" element={<PartPage />} />
        <Route path="/parts/new" element={<NewPartPage />} />
        <Route
          path="/parts/compare"
          element={
            <Suspense>
              <ComparePage />
            </Suspense>
          }
        />
        <Route path="/parts/edit" element={<EditPartPage />} />
        <Route path="/parts/profile" element={<PartProfilePage />} />
        <Route
          path="/parts/model"
          element={
            <Suspense>
              <AdjustModelPage />
            </Suspense>
          }
        />
        <Route
          path="/parts/pins"
          element={
            <Suspense>
              <SymbolPinsPage />
            </Suspense>
          }
        />
        <Route
          path="/parts/pin-table"
          element={
            <Suspense>
              <PinTablePage />
            </Suspense>
          }
        />
        <Route path="/locations" element={<LocationsPage />} />
        <Route path="/matrix" element={<MatrixPage />} />
        <Route path="/projects" element={<ProjectsPage />} />
        <Route path="/projects/plan" element={<PlanPage />} />
        <Route path="/projects/compare" element={<ProjectComparePage />} />
        <Route path="/projects/supply-designer" element={<SupplyDesignerPage />} />
        <Route path="/projects/:id" element={<ProjectPage />} />
        <Route path="/projects/:id/build" element={<BuildPage />} />
        <Route path="/projects/:id/diagram" element={<DiagramPage />} />
        <Route path="/projects/:id/power" element={<PowerPage />} />
        <Route path="/projects/:id/connections" element={<ConnectionsPage />} />
        <Route
          path="/projects/:id/pins"
          element={
            <Suspense>
              <PinsPage />
            </Suspense>
          }
        />
        <Route path="/projects/:id/supply-designer" element={<SupplyDesignerPage />} />
        <Route path="/projects/:id/companions" element={<ProjectCompanionsPage />} />
        <Route
          path="/projects/:id/tray"
          element={
            <Suspense>
              <ProjectTrayPage />
            </Suspense>
          }
        />
        <Route path="/projects/:id/calculators" element={<ProjectCalculatorsPage />} />
        <Route path="/projects/:id/profile" element={<ProjectProfilePage />} />
        <Route path="/calculators" element={<CalculatorsPage />} />
        <Route path="/refill" element={<RefillPage />} />
        <Route path="/library" element={<LibraryPage />} />
        <Route path="/statistics" element={<StatisticsPage />} />
        <Route path="/labels" element={<LabelsPage />} />
        <Route path="/import" element={<ImportPage />} />
        <Route path="/parts/from-file" element={<ImportPartsPage />} />
        <Route path="/supplier-search" element={<CatalogPage />} />
        <Route path="/settings" element={<SettingsPage />} />
        <Route path="/settings/lists" element={<ChoicesPage />} />
        <Route path="*" element={<NotFound />} />
      </Routes>
      <ScrollToTop />
    </Shell>
  )
}

function ScrollToTop() {
  const { pathname } = useLocation()
  useEffect(() => {
    // In braces, because newer browsers return a promise here, which React would take for a cleanup function.
    window.scrollTo(0, 0)
  }, [pathname])
  return null
}

function NotFound() {
  return (
    <Page>
      <Empty icon={SearchXIcon} title="There is no such page">
        <Link to="/parts">Go to your parts</Link>
      </Empty>
    </Page>
  )
}
