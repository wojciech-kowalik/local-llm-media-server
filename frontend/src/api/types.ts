export interface GpuInfo {
  index: number
  name: string
  mem_used_mb: number
  mem_total_mb: number
  util_percent: number
  temp_c: number
}

export interface SystemInfo {
  cpu: { name: string; threads: number; util_percent: number; load_1m: number }
  ram: { used_mb: number; total_mb: number }
}

export interface ServerStatus {
  address: string
  uptime_s: number
  busy: boolean
  stats: { transcriptions: number; images: number; errors: number }
  whisper: { model: string; loaded: boolean; device: string; compute: string; unload_in_s: number | null; idle_timeout_s: number }
  comfyui: { running: boolean; port: number; last_model: string | null; last_loras?: { name: string; weight: number }[]; unload_in_s: number | null; idle_timeout_s: number }
  image_models: string[]
  gpu: GpuInfo | null
  gpus: GpuInfo[]
  system: SystemInfo | null
}

export interface TranscriptionEntry {
  ts: number
  client: string
  file: string | null
  ok: boolean
  language?: string
  audio_s?: number
  took_s?: number
  queued_s?: number
  text?: string | null
  error?: string
}

export interface ImageEntry {
  ts: number
  client: string
  ok: boolean
  model: string
  prompt: string
  size: string
  refs?: number   // edit requests: number of reference images
  n: number
  seed: number
  took_s?: number
  files?: string[]
  deleted?: string[]   // files that no longer exist on the server
  steps?: number
  cfg?: number
  loras?: { name: string; weight: number }[]
  error?: string
}

export type PurgeKind = "generated" | "uploads" | "all"

export type LogName = "whisper" | "server" | "comfyui"
export type UnloadTarget = "all" | "whisper" | "comfyui" | "comfyui_stop"
