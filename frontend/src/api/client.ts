import type { ImageEntry, LogName, PurgeKind, ServerStatus, TranscriptionEntry, UnloadTarget } from "./types"

export class ApiError extends Error {
  readonly status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

/** Thin typed wrapper over the local-llm-media-server HTTP API. Holds the API key, knows nothing about React. */
export class ApiClient {
  private readonly key: string
  private readonly onUnauthorized: () => void

  constructor(key: string, onUnauthorized: () => void = () => {}) {
    this.key = key
    this.onUnauthorized = onUnauthorized
  }

  private async raw(path: string, init: RequestInit = {}): Promise<Response> {
    const headers = new Headers(init.headers)
    if (this.key) headers.set("Authorization", `Bearer ${this.key}`)
    if (init.body) headers.set("Content-Type", "application/json")
    const res = await fetch(path, { ...init, headers })
    if (res.status === 401) {
      this.onUnauthorized()
      throw new ApiError(401, this.key ? "Invalid API key" : "API key required")
    }
    return res
  }

  private async json<T>(path: string, init?: RequestInit): Promise<T> {
    const res = await this.raw(path, init)
    const data = await res.json().catch(() => ({}))
    if (!res.ok) throw new ApiError(res.status, data.detail ?? res.statusText)
    return data as T
  }

  status = () => this.json<ServerStatus>("/status")
  transcriptions = (n: number) => this.json<{ entries: TranscriptionEntry[] }>(`/logs/whisper?n=${n}`).then((d) => d.entries)
  images = (n: number) => this.json<{ entries: ImageEntry[] }>(`/logs/images?n=${n}`).then((d) => d.entries)
  logTail = (name: LogName, n: number) => this.json<{ lines: string[] }>(`/logs/${name}/tail?n=${n}`).then((d) => d.lines)
  unload = (target: UnloadTarget) =>
    this.json<{ unloaded: string[] }>("/unload", { method: "POST", body: JSON.stringify({ target }) })

  deleteImage = async (name: string) => {
    const res = await this.raw(`/v1/images/files/${encodeURIComponent(name)}`, { method: "DELETE" })
    // 404: already gone, which is what the caller wanted
    if (!res.ok && res.status !== 404) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? res.statusText)
  }
  purgeImages = (kind: PurgeKind) =>
    this.json<{ deleted: number }>("/v1/images/purge", { method: "POST", body: JSON.stringify({ kind, confirm: true }) })

  /** Images need the Authorization header, so they are fetched as a blob and opened via an object URL. */
  async imageBlobUrl(name: string): Promise<string> {
    const res = await this.raw(`/v1/images/files/${encodeURIComponent(name)}`)
    if (!res.ok) throw new ApiError(res.status, "image missing")
    return URL.createObjectURL(await res.blob())
  }
}
