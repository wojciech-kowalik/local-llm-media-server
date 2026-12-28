import { AudioLines, Box, History, Image, Layers } from "lucide-react"
import { useStatus } from "@/context/status-context"
import { Row } from "./row"
import { StateBadge } from "./state-badge"
import { StatusCard } from "./status-card"

const shortName = (file: string) => file.replace(/\.(safetensors|gguf)$/, "")

export function ModelsCard() {
  const s = useStatus().status
  const loras = s?.comfyui.last_loras ?? []
  return (
    <StatusCard title="Models">
      <Row icon={AudioLines} label={<>Whisper <span className="opacity-70">{s ? `${s.whisper.model} (${s.whisper.device})` : ""}</span></>}>
        <StateBadge on={s?.whisper.loaded} onLabel="loaded" offLabel="unloaded" />
      </Row>
      <section aria-label="ComfyUI" className="mt-1 grid gap-0.5 rounded-md border bg-muted/30 px-2 py-1.5">
        <Row icon={Image} label={<>ComfyUI <span className="opacity-70">{s ? `:${s.comfyui.port}` : ""}</span></>}>
          <StateBadge on={s?.comfyui.running} onLabel="running" offLabel="stopped" />
        </Row>
        <Row icon={History} label="Last model">{s?.comfyui.last_model ? shortName(s.comfyui.last_model) : "-"}</Row>
        <Row icon={Box} label="Image models">{s?.image_models.join(", ") ?? "-"}</Row>
        <Row icon={Layers} label="LoRAs">
          {loras.length ? loras.map((l) => <div key={l.name} className="break-all">{shortName(l.name)} ({l.weight})</div>) : "-"}
        </Row>
      </section>
    </StatusCard>
  )
}
