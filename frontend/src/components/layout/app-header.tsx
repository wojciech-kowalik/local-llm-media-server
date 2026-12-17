import { Badge } from "@/components/ui/badge"
import { useStatus } from "@/context/status-context"
import { formatUptime } from "@/lib/format"
import { AddressLink } from "./address-link"

export function AppHeader() {
  const { status } = useStatus()
  return (
    <header className="flex items-center gap-2 py-2 sm:gap-3">
      <div className="flex min-w-0 flex-1 items-baseline gap-2">
      <h1 aria-label="local-llm-media-server" className="flex items-baseline gap-2 text-base font-semibold">
        <img src="/logo.svg" alt="" className="size-6 self-center" />
        {/* short alias at every width; the full name stays in the accessible label and the page title */}
        <span aria-hidden>LLMS</span>
      </h1>
      <span className="shrink-0 font-mono text-xs text-muted-foreground" title={`version ${__APP_VERSION__}`}>v{__APP_VERSION__.split("+")[0]}</span>
      </div>
      <Badge variant={status?.busy ? "secondary" : "outline"} className={`shrink-0 ${status?.busy ? "text-amber-600" : "text-green-600"}`}>
        {status?.busy ? "busy" : "idle"}
      </Badge>
      {status && <span className="hidden min-w-0 sm:block"><AddressLink address={status.address} /></span>}
      <span className="shrink-0 whitespace-nowrap text-sm text-muted-foreground">{status ? formatUptime(status.uptime_s) : ""}</span>
    </header>
  )
}
