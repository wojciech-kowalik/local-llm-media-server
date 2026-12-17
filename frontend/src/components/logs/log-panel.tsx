import { useLayoutEffect, useRef, useState } from "react"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Switch } from "@/components/ui/switch"
import { Button } from "@/components/ui/button"
import { ArrowDown, AudioLines, Image, Server } from "lucide-react"
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs"
import type { LogName } from "@/api/types"
import { useUi } from "@/context/ui-context"
import { useLogTail } from "@/hooks/use-log-tail"
import { LogLine } from "./log-line"

export function LogPanel() {
  const { logName, setLogName, autoRefresh, setAutoRefresh } = useUi()
  const [filter, setFilter] = useState("")
  const [lines, setLines] = useState(200)
  const { data = [], refresh } = useLogTail(lines)
  const box = useRef<HTMLPreElement>(null)
  const stick = useRef(true)

  const f = filter.toLowerCase()
  const shown = f ? data.filter((l) => l.toLowerCase().includes(f)) : data

  // follow the tail unless the user scrolled up
  useLayoutEffect(() => {
    const el = box.current
    if (el && stick.current) el.scrollTop = el.scrollHeight
  }, [shown, logName])

  return (
    <div className="max-md:flex max-md:flex-col max-md:gap-2">
      {/* phones: the row is dissolved (`contents`) so the tab bar can stick to the page instead of to the row */}
      <div className="mb-2 flex flex-wrap items-center gap-2 max-md:contents md:sticky md:top-(--pinned-h) md:z-20 md:-mx-3 md:bg-muted/95 md:px-3 md:py-1 md:backdrop-blur">
        <Tabs
          className="max-md:sticky max-md:top-[49px] max-md:z-20 max-md:-mx-3 max-md:bg-muted/95 max-md:px-3 max-md:py-1 max-md:backdrop-blur"
          value={logName}
          onValueChange={(v) => { stick.current = true; setLogName(v as LogName) }}
        >
          <TabsList>
            {(["whisper", "server", "comfyui"] as const).map((n) => {
              const Icon = { whisper: AudioLines, server: Server, comfyui: Image }[n]
              return <TabsTrigger key={n} value={n}><Icon aria-hidden />{n}</TabsTrigger>
            })}
          </TabsList>
        </Tabs>
        <span className="flex-1 max-md:hidden" />
        <Input className="w-full md:w-56" placeholder="filter" value={filter} onChange={(e) => setFilter(e.target.value)} />
        <Select value={String(lines)} onValueChange={(v) => v && setLines(Number(v))}>
          <SelectTrigger className="w-24"><SelectValue /></SelectTrigger>
          <SelectContent>
            {[100, 200, 500, 1000].map((n) => <SelectItem key={n} value={String(n)}>{n}</SelectItem>)}
          </SelectContent>
        </Select>
        <Label className="gap-2"><Switch checked={autoRefresh} onCheckedChange={setAutoRefresh} /> auto-refresh</Label>
        <Button variant="outline" onClick={() => void refresh()}>Refresh</Button>
        {/* phones: the log grows with the page instead of scrolling inside itself, so offer a jump to the newest lines */}
        <Button variant="outline" className="md:hidden" onClick={() => box.current?.scrollIntoView({ block: "end", behavior: "smooth" })}>
          <ArrowDown aria-hidden />Latest
        </Button>
      </div>
      <pre
        ref={box}
        onScroll={(e) => { const el = e.currentTarget; stick.current = el.scrollTop + el.clientHeight >= el.scrollHeight - 30 }}
        className="m-0 rounded-md bg-zinc-950 p-3 font-mono text-xs leading-relaxed whitespace-pre-wrap break-words text-zinc-300 md:h-[max(420px,calc(100vh-460px))] md:overflow-auto md:break-all"
      >
        {shown.length ? shown.map((l, i) => <LogLine key={i} line={l} />) : "(no log lines)"}
      </pre>
    </div>
  )
}
