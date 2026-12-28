import http from "node:http"; import fs from "node:fs"; import path from "node:path"
// Mock backend for UI work without a GPU: fake /status, /logs/* and any API key is accepted.
// Serves frontend/dist (run `pnpm build` first) on PORT (default 8780): `node scripts/mock-api.mjs`
const dist = path.resolve(process.argv[2] ?? new URL("../dist", import.meta.url).pathname)
const port = Number(process.env.PORT ?? 8780)
const gpu = { index: 0, name: "RTX 4090", mem_used_mb: 8000, mem_total_mb: 24000, util_percent: 30, temp_c: 55 }
const status = { address: "127.0.0.1:8780", uptime_s: 1234, busy: false, stats: { transcriptions: 40, images: 12, errors: 1 },
  whisper: { model: "large-v3", loaded: true, device: "cuda", compute: "float16", unload_in_s: 120, idle_timeout_s: 300 },
  comfyui: { running: true, port: 8188, last_model: "flux", last_loras: [{ name: "add-detail-xl.safetensors", weight: 0.8 }], unload_in_s: 200, idle_timeout_s: 600 },
  image_models: ["flux", "sdxl", "qwen-edit"], gpu, gpus: [gpu], system: { cpu: { name: "CPU", threads: 16, util_percent: 10, load_1m: 1 }, ram: { used_mb: 8000, total_mb: 32000 } } }
const now = Date.now() / 1000
const tr = Array.from({ length: 60 }, (_, i) => ({ ts: now - i * 60, client: "127.0.0.1", file: `a${i}.wav`, ok: true, language: "en", audio_s: 12, took_s: 1.2, queued_s: 0, text: "hello world ".repeat(10) }))
const im = Array.from({ length: 60 }, (_, i) => ({ ts: now - i * 60, client: "127.0.0.1", ok: true, model: "flux", prompt: "a cat " + i, size: "512x512", n: 1, seed: i, took_s: 9, files: [] }))
http.createServer((req, res) => {
  const u = new URL(req.url, "http://x"); const j = (o) => { res.setHeader("content-type", "application/json"); res.end(JSON.stringify(o)) }
  if (u.pathname === "/status") return j(status)
  if (u.pathname === "/logs/whisper") return j({ entries: tr })
  if (u.pathname === "/logs/images") return j({ entries: im })
  const m = u.pathname.match(/^\/logs\/(\w+)\/tail$/)
  if (m) return j({ lines: Array.from({ length: 300 }, (_, i) => `2026-12-17 10:00:${String(i % 60).padStart(2, "0")} INFO ${m[1]} line ${i} some log text here`) })
  if (u.pathname === "/health") return j({ ok: true })
  let f = path.join(dist, u.pathname === "/" ? "index.html" : u.pathname)
  if (!fs.existsSync(f)) f = path.join(dist, "index.html")
  const t = { ".js": "text/javascript", ".css": "text/css", ".html": "text/html", ".woff2": "font/woff2", ".svg": "image/svg+xml" }[path.extname(f)] ?? "application/octet-stream"
  res.setHeader("content-type", t); res.end(fs.readFileSync(f))
}).listen(port, () => console.log(`mock API + dist on http://localhost:${port}`))
