import { useState } from "react"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import type { ImageEntry } from "@/api/types"
import { useImages } from "@/hooks/use-history"
import { formatTime } from "@/lib/format"
import { CopyButton } from "./copy-button"
import { DeleteAllImages } from "./delete-all-images"
import { DeleteImageButton } from "./delete-image-button"
import { HistoryToolbar } from "./history-toolbar"
import { OpenImageButton } from "./open-image-button"

// below md every row becomes a stacked card instead of a seven-column table
const CELL = "max-md:block max-md:px-0 max-md:py-0.5 max-md:whitespace-pre-wrap"
const META = `max-md:inline-block max-md:mr-3 max-md:py-0.5 max-md:px-0 ${"max-md:before:content-[attr(data-label)] max-md:before:text-muted-foreground"}`

/** "\nsteps 20, cfg 3.5" once the entry has them (older log lines do not) */
const params = (e: ImageEntry) => (e.steps != null || e.cfg != null ? `\nsteps ${e.steps ?? "-"}, cfg ${e.cfg ?? "-"}` : "")

export function ImagesTable() {
  const [limit, setLimit] = useState(50)
  const [filter, setFilter] = useState("")
  const { data = [], loading, refresh } = useImages(limit)

  const f = filter.toLowerCase()
  const rows = data.filter((e) => !f || (e.prompt || "").toLowerCase().includes(f) || (e.model || "").toLowerCase().includes(f))

  return (
    <>
      <HistoryToolbar info={`${rows.length} of ${data.length} shown`} placeholder="search prompt or model"
                      filter={filter} onFilter={setFilter} limit={limit} onLimit={setLimit}
                      actions={<DeleteAllImages onDeleted={refresh} />} />
      <Table className="max-md:block md:table-fixed">
        <TableHeader className="max-md:hidden">
          <TableRow>
            {[["Time", "w-40"], ["Client", "w-32"], ["Model", "w-28"], ["Size", "w-32"], ["Took", "w-20"], ["Prompt", ""], ["", "w-36"]].map(([h, w], i) => <TableHead key={i} className={w}>{h}</TableHead>)}
          </TableRow>
        </TableHeader>
        <TableBody className="max-md:block">
          {rows.length === 0 && (
            <TableRow><TableCell colSpan={7} className="text-muted-foreground">{loading ? "Loading..." : "No image requests yet."}</TableCell></TableRow>
          )}
          {rows.map((e) => (
            <TableRow key={`${e.ts}-${e.seed}-${e.client}`} className="align-top max-md:block max-md:border-b max-md:py-2">
              <TableCell className={`whitespace-normal max-md:font-medium ${CELL}`}>{formatTime(e.ts)}</TableCell>
              <TableCell data-label="Client: " className={`text-xs ${META}`}>{e.client || "-"}</TableCell>
              <TableCell data-label="Model: " className={META}>{e.model || "-"}</TableCell>
              <TableCell data-label="Size: " className={`text-xs whitespace-pre-wrap ${META}`}>{`${e.size || "-"}${e.n > 1 ? ` x${e.n}` : ""}${e.refs ? `, ${e.refs} ref` : ""}\nseed ${e.seed}${params(e)}`}</TableCell>
              <TableCell data-label="Took: " className={META}>{e.took_s != null ? `${e.took_s} s` : "-"}</TableCell>
              <TableCell className={`whitespace-pre-wrap break-words ${CELL} ${e.ok ? "" : "text-destructive"}`}>
                {e.ok ? e.prompt : `${e.prompt}\nError: ${e.error}`}
                {e.loras?.length ? `\nLoRA: ${e.loras.map((l) => `${l.name} x${l.weight}`).join(", ")}` : ""}
              </TableCell>
              <TableCell className="max-md:block max-md:px-0 max-md:py-0.5">
                <div className="flex flex-wrap gap-1">
                  <CopyButton text={e.prompt} />
                  {(e.files ?? []).map((name) => (
                    <span key={name} className="inline-flex gap-1">
                      <OpenImageButton name={name} />
                      <DeleteImageButton name={name} onDeleted={refresh} />
                    </span>
                  ))}
                  {e.deleted?.length ? <span className="self-center text-xs text-muted-foreground">{e.deleted.length} deleted</span> : null}
                </div>
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </>
  )
}
