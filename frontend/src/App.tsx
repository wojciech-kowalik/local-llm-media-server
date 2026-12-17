import { AppHeader } from "@/components/layout/app-header"
import { AppShell } from "@/components/layout/app-shell"
import { LoginScreen } from "@/components/layout/login-screen"
import { MainTabs } from "@/components/layout/main-tabs"
import { StatusCards } from "@/components/status/status-cards"
import { FreeVramCard } from "@/components/vram/free-vram-card"
import { HistoryPanel } from "@/components/history/history-panel"
import { LogPanel } from "@/components/logs/log-panel"
import { Card, CardContent } from "@/components/ui/card"
import { Toaster } from "@/components/ui/sonner"
import { AuthProvider, useAuth } from "@/context/auth-context"
import { StatusProvider } from "@/context/status-context"
import { effectiveTab, UiProvider, useUi } from "@/context/ui-context"
import { useIsMobile } from "@/hooks/use-is-mobile"

function Dashboard() {
  const mobile = useIsMobile()
  const tab = effectiveTab(useUi().mainTab, mobile)
  // phones: the status cards and VRAM buttons are the "status" tab; wider screens keep them pinned above the tabs
  const showStatus = tab === "status" || !mobile
  return (
    <AppShell header={<AppHeader />} summary={showStatus ? <StatusCards /> : null} actions={showStatus ? <FreeVramCard /> : null} menu={<MainTabs />}>
      {tab !== "status" && <Card size="sm" className="overflow-clip"><CardContent>{tab === "history" ? <HistoryPanel /> : <LogPanel />}</CardContent></Card>}
    </AppShell>
  )
}

function Gate() {
  const { phase } = useAuth()
  if (phase === "checking") return null
  if (phase === "login") return <LoginScreen />
  return (
    <StatusProvider>
      <UiProvider>
        <Dashboard />
      </UiProvider>
    </StatusProvider>
  )
}

export default function App() {
  return (
    <AuthProvider>
      <Gate />
      <Toaster />
    </AuthProvider>
  )
}
