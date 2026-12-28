import { Input } from "@/components/ui/input"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"

interface Props {
  info: string
  placeholder: string
  filter: string
  onFilter: (v: string) => void
  limit: number
  onLimit: (n: number) => void
  actions?: React.ReactNode
}

export function HistoryToolbar({ info, placeholder, filter, onFilter, limit, onLimit, actions }: Props) {
  return (
    <div className="mb-2 flex flex-wrap items-center gap-2">
      <span className="text-xs text-muted-foreground">{info}</span>
      <span className="flex-1" />
      {actions}
      <Input className="w-64" placeholder={placeholder} value={filter} onChange={(e) => onFilter(e.target.value)} />
      <Select value={String(limit)} onValueChange={(v) => v && onLimit(Number(v))}>
        <SelectTrigger className="w-20"><SelectValue /></SelectTrigger>
        <SelectContent>
          {[20, 50, 200].map((n) => <SelectItem key={n} value={String(n)}>{n}</SelectItem>)}
        </SelectContent>
      </Select>
    </div>
  )
}
