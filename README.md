<p align="center">
  <img src="frontend/public/logo.svg" alt="local-llm-media-server logo" width="120">
</p>

# LLMS (local-llm-media-server)

[![Backend tests](https://raw.githubusercontent.com/wojciech-kowalik/local-llm-media-server/badges/backend.svg)](https://github.com/wojciech-kowalik/local-llm-media-server/actions/workflows/backend_tests.yml)
[![Backend coverage](https://raw.githubusercontent.com/wojciech-kowalik/local-llm-media-server/badges/coverage.svg)](https://github.com/wojciech-kowalik/local-llm-media-server/actions/workflows/backend_tests.yml)
[![Frontend tests](https://raw.githubusercontent.com/wojciech-kowalik/local-llm-media-server/badges/frontend.svg)](https://github.com/wojciech-kowalik/local-llm-media-server/actions/workflows/frontend_tests.yml)
[![Frontend coverage](https://raw.githubusercontent.com/wojciech-kowalik/local-llm-media-server/badges/frontend-coverage.svg)](https://github.com/wojciech-kowalik/local-llm-media-server/actions/workflows/frontend_tests.yml)

> Short name: **LLMS** (local-llm-media-server). The dashboard header shows `LLMS`.

OpenAI-compatible REST API on one machine: Whisper (speech-to-text) + ComfyUI (images), with a web dashboard.
Point any OpenAI client (e.g. the Hermes agent) at `http://<machine-ip>:8780/v1`.

```
backend/    FastAPI server: src/media_server/, server.py, run.sh, .env, logs/, output/, tests/, .venv/
frontend/   dashboard: Vite + React 19 + TypeScript + Tailwind + shadcn/ui (pnpm)
```

## Run

```bash
cd backend && ./run.sh                      # settings in backend/.env (template: .env.example)
cd frontend && pnpm install && pnpm build   # dashboard -> frontend/dist, served by the backend at /
```

Service: `~/.config/systemd/user/local-llm-media-server.service` (`systemctl --user status|restart|stop local-llm-media-server`).
Dev UI: `pnpm dev` (port 5173, API proxied to `BACKEND_URL`, default `http://127.0.0.1:8780`).

### Try the dashboard without a GPU

`backend/dev_server.py` runs the real app (API, auth, history, logs, dashboard) with the Whisper and ComfyUI engines replaced by fakes,
so the dashboard can be shown and developed on any machine. `/v1/audio/transcriptions` and `/v1/images/generations` work and return canned results.
Sample history and log lines are created on first start in `backend/.devdata/` (gitignored; delete it to re-seed).

Shortcut: `make setup` once, then `make dev` starts the dev backend (http://localhost:8780) and the Vite dev server with hot reload
(http://localhost:5173) together; Ctrl+C stops both. Other targets: `make backend`, `make frontend`, `make build`, `make stop` (run `make help`).
Use Node 24 (the Makefile starts Vite through `node_modules/.bin`, so it takes the first `node` on your `PATH`). Without make:

```bash
# once: a venv without the Linux-only nvidia-* wheels
cd backend
uv venv --python 3.12 .venv        # or: python3.12 -m venv .venv
grep -v '^nvidia-' requirements.txt > /tmp/requirements-dev.txt
uv pip install --python .venv/bin/python -r /tmp/requirements-dev.txt      # or: .venv/bin/pip install -r /tmp/requirements-dev.txt

# every time
cd ../frontend && pnpm install && pnpm build         # Node 24; dashboard -> frontend/dist
cd ../backend && .venv/bin/python dev_server.py      # open http://localhost:8780
```

`PORT=` and `MEDIA_API_KEY=` change the port and turn the login screen on. For hot reload leave `dev_server.py` running and start `pnpm dev` in `frontend/`
(http://localhost:5173, proxied to port 8780). On Apple Silicon use an arm64 Python (`onnxruntime` has no x86_64 macOS wheel).
The phone layout starts below 768 px; in a desktop browser use devtools device mode.

How it works: one GPU, so requests are queued and run one at a time. Whisper loads on the first recording and unloads after
`WHISPER_IDLE_UNLOAD` s (600). ComfyUI starts on the first image request and stops after `COMFY_IDLE_STOP` s (600).
When the task type changes, the other side frees its VRAM. Requires ComfyUI in `COMFY_DIR` (default `~/ComfyUI`) with the models.

## Configuration (`backend/.env`)

| Variable | Default | Meaning |
|---|---|---|
| `MEDIA_HOST`, `MEDIA_PORT` | 0.0.0.0, 8780 | bind address |
| `MEDIA_API_KEY` | empty | `Authorization: Bearer <key>` is required (except `/health` and the UI page). Empty = no auth, allowed only on a loopback `MEDIA_HOST` or with `MEDIA_ALLOW_NO_AUTH=1`; otherwise the server refuses to start |
| `MEDIA_ALLOW_NO_AUTH` | 0 | 1 = start without a key on a non-loopback host (open to the network) |
| `WHISPER_MODEL` | large-v3 | Whisper model |
| `WHISPER_DEVICE`, `WHISPER_DEVICE_INDEX`, `WHISPER_COMPUTE` | auto, 0, auto | auto = CUDA GPU + float16 if present, else CPU + int8 |
| `WHISPER_IDLE_UNLOAD`, `COMFY_IDLE_STOP` | 600, 600 | idle seconds before freeing |
| `COMFY_DIR`, `COMFY_PORT`, `COMFY_ARGS` | ~/ComfyUI, 8189, empty | ComfyUI location, port, extra args (e.g. `--cpu`) |
| `IMAGE_TIMEOUT` | 600 | max seconds per image |
| `MEDIA_MAX_UPLOAD_MB` | 50 | audio upload size limit; larger files get `413` (0 = unlimited) |
| `MEDIA_MAX_QUEUE` | 5 | requests allowed to wait for the GPU; more get `503` with `Retry-After: 30` (0 = unlimited) |
| `WHISPER_LOG_TEXT` | 1 | 0 = keep recording text out of the logs |
| `LOG_MAX_BYTES`, `LOG_BACKUPS` | 2000000, 0 | a log file is emptied at 2 MB (0 copies); set `LOG_BACKUPS=N` to keep N rotated copies instead |

## API

| Method | Path | Description |
|---|---|---|
| POST | `/v1/audio/transcriptions` | transcription (multipart) |
| POST | `/v1/images/generations` | image generation (JSON) |
| GET | `/v1/images/files/{name}` | download an image made with `response_format=url` |
| GET | `/v1/models` | `whisper-1`, `large-v3`, `flux`, `juggernaut`, `realvis` |
| GET | `/status` | uptime, busy, counters, Whisper/ComfyUI state, `gpu` and `gpus`, `system` (CPU name, threads, load; RAM; read from `/proc`) |
| GET | `/logs/whisper?n=50`, `/logs/images?n=50` | recent requests (newest first, max 200 and 20 KB per response, restored from the log files after a restart) |
| GET | `/logs/{whisper,server,comfyui}/tail?n=200` | log tail |
| POST | `/unload` | `{"target": "all\|whisper\|comfyui\|comfyui_stop"}`; `409` while busy |
| GET | `/health` | `{"status":"ok"}`, no key needed |

With auth on, a missing or wrong key gives `401 {"detail": "invalid or missing API key"}`.

**Transcriptions** fields: `file` (required), `language` (auto by default), `prompt`, `temperature` (0),
`response_format` = `json` (default) | `text` | `srt` | `vtt` | `verbose_json`; `model` is ignored. Bad audio gives `400`, a file over the upload limit `413`.

```bash
curl -s http://localhost:8780/v1/audio/transcriptions -H "Authorization: Bearer $KEY" -F file=@recording.wav -F language=pl
```

**Images** fields: `prompt` (required), `model` (`flux` default | `juggernaut` | `realvis`; unknown names fall back to `flux`),
`n` 1-4, `size` `WxH` (256-2048 each, default 1024x1024), `response_format` `b64_json` (default) | `url`.
Extensions: `seed`, `steps` (20 flux / 28 SDXL), `cfg` (3.5 / 5.0), `negative_prompt` (SDXL only); with the `openai` library pass them via `extra_body`.
Response: `{"created", "model", "data": [{"b64_json" | "url", "seed"}]}`.
Errors: `400` bad parameters, `422` missing prompt, `502` ComfyUI crashed, `503` queue full (both endpoints), `504` startup or generation timeout.
Timings on an RTX 3060: SDXL about 20 s, FLUX about 60 s per image, plus about 15 s if ComfyUI has to start.

```python
from openai import OpenAI
c = OpenAI(base_url="http://localhost:8780/v1", api_key="none")   # any non-empty text while auth is off
c.audio.transcriptions.create(model="whisper-1", file=open("recording.wav", "rb"), language="pl")
c.images.generate(model="flux", prompt="red fox in snow", extra_body={"seed": 42, "steps": 25})
```

## Dashboard

Open `http://<machine-ip>:8780/`. It asks for the API key only if auth is on (kept in the tab's `sessionStorage`).
The header, System / GPU / Models cards and the History / Logs menu stay pinned while the content scrolls.
On a phone (below 768 px) the cards and VRAM buttons move to their own **Status** tab next to History and Logs, and only the tab bar stays pinned.
It shows GPU memory, load and temperature, model state, CPU and RAM, VRAM buttons (same targets as `/unload`, with a countdown to the automatic idle unload on the Whisper and ComfyUI ones),
transcription and image history (search, Copy, Open image) and a log viewer. Status refreshes every 3 s, history every 5 s, logs every 3 s.

### Install on a phone (PWA)

The dashboard is an installable web app (`frontend/public/manifest.webmanifest`, `sw.js`, `icons/`), shown as **LLMS** on the home screen.
- **Android (Chrome):** menu > *Install app*. Chrome only offers a real install on **HTTPS** (or `localhost`); over plain `http://<machine-ip>:8780` it adds a shortcut instead.
- **iOS (Safari):** Share > *Add to Home Screen* (works over HTTP).
- The service worker caches only the app shell (network first, so a rebuilt dashboard shows immediately). API calls (`/status`, `/logs`, `/v1`, ...) are never cached.
- It is registered only in the production build (`pnpm build`), not in `pnpm dev`.

Frontend code: `src/api/` (typed client, no React), `src/context/` (auth, status, UI state), `src/hooks/` (polling, history, log tail),
`src/components/` (`layout`, `status`, `vram`, `history`, `logs`, `ui` = shadcn).
Backend code: `config`, `bootstrap`, `app`, `container`, `core/` (auth, events, history, gpu, logs), `whisper/`, `comfy/`, `api/`.

## Hermes agent (not tested with Hermes itself; check after deployment)

`~/.hermes/.env`:

```bash
STT_OPENAI_BASE_URL=http://192.168.5.73:8780/v1
VOICE_TOOLS_OPENAI_KEY=none      # the real MEDIA_API_KEY if auth is on
MEDIA_API_KEY=none
```

`~/.hermes/config.yaml`:

```yaml
stt:
  enabled: true
  provider: "openai"             # not "local"
  language: "pl"
  openai: {model: "whisper-1", timeout: 120, max_retries: 1}
image_gen:
  provider: "openai"
  openai:
    base_url: "http://192.168.5.73:8780/v1"
    key_env: "MEDIA_API_KEY"
    model: "flux"                # flux | juggernaut | realvis
```

Notes: prefer `flux` (Hermes asks for 1536x1024 by default; SDXL models are trained near 1024x1024). Hermes cannot pass
`seed`/`steps`/`cfg`/`negative_prompt`. A FLUX image takes 60-80 s, so tool timeouts must allow for that.
The first recording after a pause is slower because Whisper reloads.

## Security

The server refuses to start without `MEDIA_API_KEY` on a non-loopback `MEDIA_HOST` (the default is `0.0.0.0`) unless `MEDIA_ALLOW_NO_AUTH=1`. With that override anyone on the network can transcribe, generate images, read the logs
(they contain recording text) and unload models. Set `MEDIA_API_KEY` or `MEDIA_HOST=127.0.0.1` to restrict it. There is no TLS.

## Logs and tests

Logs are in `backend/logs/` (`whisper.log`, `images.log`, `comfyui.log`, `server.log`), capped at 2 MB each (reset when full), and `whisper.log` / `images.log` are chmod 600.
`backend/output/` holds images from `response_format=url`. `av` is pinned to 16.1.0 (newer versions break faster-whisper).

```bash
cd backend && .venv/bin/python -m unittest discover tests -p test_units.py     # offline unit tests
python backend/tests/test_openai_client.py [--skip-flux]                       # needs a running server and `pip install openai` (separate venv)
```

Client test output goes to `backend/tests/out/`; `MEDIA_URL` changes the address.
