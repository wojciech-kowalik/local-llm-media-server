<p align="center">
  <img src="frontend/public/logo.svg" alt="local-llm-media-server logo" width="120">
</p>

# LLMS (local-llm-media-server)

**LLMS** is the short name; the dashboard header shows it.

[![Backend tests](https://raw.githubusercontent.com/wojciech-kowalik/local-llm-media-server/badges/backend.svg)](https://github.com/wojciech-kowalik/local-llm-media-server/actions/workflows/backend_tests.yml)
[![Backend coverage](https://raw.githubusercontent.com/wojciech-kowalik/local-llm-media-server/badges/coverage.svg)](https://github.com/wojciech-kowalik/local-llm-media-server/actions/workflows/backend_tests.yml)
[![Frontend tests](https://raw.githubusercontent.com/wojciech-kowalik/local-llm-media-server/badges/frontend.svg)](https://github.com/wojciech-kowalik/local-llm-media-server/actions/workflows/frontend_tests.yml)
[![Frontend coverage](https://raw.githubusercontent.com/wojciech-kowalik/local-llm-media-server/badges/frontend-coverage.svg)](https://github.com/wojciech-kowalik/local-llm-media-server/actions/workflows/frontend_tests.yml)

OpenAI-compatible REST API on one machine: Whisper (speech-to-text) + ComfyUI (images: generation and editing from reference photos), with a web dashboard.
Point any OpenAI client (e.g. the Hermes agent, see `INSTRUCTION.md`) at `http://<machine-ip>:8780/v1`.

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

## Dev mode (no GPU needed)

`backend/dev_server.py` runs the real app (API, auth, history, logs, dashboard) with only the Whisper and ComfyUI engines faked, so the dashboard
can be developed on any machine. Transcription and image requests work and return canned results; sample history and logs are created on the first start in `backend/.devdata/`.

**Fast path:** `make setup` once, then `make dev` (backend on :8780, Vite with hot reload on :5173, Ctrl+C stops both; `make help` lists the rest).
You need Node 24, `uv` (or Python 3.12 with `venv`) and `pnpm`. Step by step, without make:

1. Go to the backend and create a Python 3.12 virtualenv (once):
   ```bash
   cd backend
   uv venv --python 3.12 .venv          # or: python3.12 -m venv .venv
   ```
2. Install the dependencies without the Linux-only `nvidia-*` wheels (once):
   ```bash
   grep -v '^nvidia-' requirements.txt > /tmp/requirements-dev.txt
   uv pip install --python .venv/bin/python -r /tmp/requirements-dev.txt     # or: .venv/bin/pip install -r /tmp/requirements-dev.txt
   ```
3. Install the frontend dependencies (once):
   ```bash
   cd ../frontend && pnpm install
   ```
4. Build the dashboard; the dev backend serves `frontend/dist`:
   ```bash
   pnpm build
   ```
5. Start the dev backend:
   ```bash
   cd ../backend && .venv/bin/python dev_server.py
   ```
6. Open http://localhost:8780. No login unless you start it with `MEDIA_API_KEY=secret` (`PORT=` changes the port).
7. Optional, for hot reload: keep step 5 running and, in a second terminal, start Vite and open http://localhost:5173 (it proxies the API to :8780):
   ```bash
   cd frontend && pnpm dev
   ```
8. Stop with Ctrl+C. Delete `backend/.devdata/` to re-seed the sample data.

Notes: on Apple Silicon use an arm64 Python (`onnxruntime` has no x86_64 macOS wheel). The phone layout starts below 768 px, so use browser devtools device mode.

How it works: one GPU, so requests are queued and run one at a time. Whisper loads on the first recording and unloads after
`WHISPER_IDLE_UNLOAD` s (600). ComfyUI starts on the first image request and stops after `COMFY_IDLE_STOP` s (600).
When the task type changes, the other side frees its VRAM. Requires ComfyUI in `COMFY_DIR` (default `~/ComfyUI`) with the models; `./comfyui/setup.sh` installs it with pinned versions, and the pipelines live in `comfyui/workflows/` (see `comfyui/README.md`).

## Configuration (`backend/.env`)

| Variable | Default | Meaning |
|---|---|---|
| `MEDIA_HOST`, `MEDIA_PORT` | 0.0.0.0, 8780 | bind address |
| `MEDIA_API_KEY` | empty | empty = no auth; otherwise `Authorization: Bearer <key>` is required (except `/health` and the UI page) |
| `WHISPER_MODEL` | large-v3 | Whisper model |
| `WHISPER_DEVICE`, `WHISPER_DEVICE_INDEX`, `WHISPER_COMPUTE` | auto, 0, auto | auto = CUDA GPU + float16 if present, else CPU + int8 |
| `WHISPER_IDLE_UNLOAD`, `COMFY_IDLE_STOP` | 600, 600 | idle seconds before freeing |
| `COMFY_DIR`, `COMFY_PORT`, `COMFY_ARGS` | ~/ComfyUI, 8189, empty | ComfyUI location, port, extra args (e.g. `--cpu`) |
| `IMAGE_TIMEOUT` | 600 | max seconds per image |
| `FLUX_STEPS`, `FLUX_GUIDANCE` | 20, 3.5 | FLUX steps and guidance used when a request sends no `steps` / `cfg` |
| `MEDIA_MAX_UPLOAD_MB` | 50 | audio upload size limit; larger files get `413` (0 = unlimited) |
| `MEDIA_MAX_QUEUE` | 5 | requests allowed to wait for the GPU; more get `503` with `Retry-After: 30` (0 = unlimited) |
| `WHISPER_LOG_TEXT` | 1 | 0 = keep recording text out of the logs |
| `LOG_MAX_BYTES`, `LOG_BACKUPS` | 2000000, 0 | a log file is emptied at 2 MB (0 copies); set `LOG_BACKUPS=N` to keep N rotated copies instead |

## API

| Method | Path | Description |
|---|---|---|
| POST | `/v1/audio/transcriptions` | transcription (multipart) |
| POST | `/v1/images/generations` | image generation (JSON) |
| POST | `/v1/images/edits` | new image from 1-3 reference images (multipart) |
| POST | `/v1/images/uploads` | store a reference image (multipart `file`) for 24 h, returns `{"url", "expires_in_s"}`; at most 100 are kept |
| GET | `/v1/images/files/{name}` | download an image made with `response_format=url` |
| GET | `/v1/models` | `whisper-1`, `large-v3`, `flux`, `juggernaut`, `realvis`, `qwen-edit`, each with `description` and `capabilities` |
| GET | `/status` | uptime, busy, counters, Whisper/ComfyUI state, `gpu` and `gpus`, `system` (CPU name, threads, load; RAM; read from `/proc`) |
| GET | `/logs/whisper?n=50`, `/logs/images?n=50` | recent requests (newest first, max 200 and 20 KB per response, restored from the log files after a restart) |
| GET | `/logs/{whisper,server,comfyui}/tail?n=200` | log tail |
| POST | `/unload` | `{"target": "all\|whisper\|comfyui\|comfyui_stop"}`; `409` while busy |
| GET | `/health` | `{"status":"ok"}`, no key needed |

With auth on, only `Authorization: Bearer <key>` is accepted (the scheme is case-insensitive; a bare key or `Basic ...` is rejected). A missing or wrong key gives `401 {"detail": "invalid or missing API key"}` with `WWW-Authenticate: Bearer`. After 10 failed attempts within 60 s a client IP gets `429` with `Retry-After` (even with the right key) until the window passes; each failure is logged as a warning.

**Transcriptions** fields: `file` (required), `language` (auto by default), `prompt`, `temperature` (0),
`response_format` = `json` (default) | `text` | `srt` | `vtt` | `verbose_json`; `model` is ignored. Bad audio gives `400`, a file over the upload limit `413`.

```bash
curl -s http://localhost:8780/v1/audio/transcriptions -H "Authorization: Bearer $KEY" -F file=@recording.wav -F language=pl
```

**Images** fields: `prompt` (required), `model` (`flux` default | `juggernaut` | `realvis`; unknown names fall back to `flux`), `n` 1-4,
`size` `WxH` (256-2048, default 1024x1024), `response_format` `b64_json` (default) | `url`. Extensions (pass via `extra_body` in the `openai` library):
`seed`, `steps` (1-150; 20 flux / 28 SDXL), `cfg` (above 0, max 30; 3.5 / 5.0), `negative_prompt` (SDXL only). Response: `{"created", "model", "data": [{"b64_json" | "url", "seed"}]}`.
The history (`/logs/images`) records the `steps` and `cfg` that really ran.
Errors: `400` bad parameters, `422` missing prompt, `502` ComfyUI crashed, `503` queue full, `504` timeout. On an RTX 3060 SDXL takes about 20 s and FLUX and `qwen-edit` about 60 s per image (+15 s if ComfyUI must start).

**Edits** (keep a face, character or object from reference photos) use Qwen-Image-Edit 2511 (`qwen-edit`; any other `model` name maps to it). Multipart fields: `image` (1-3 files, PNG/JPEG/WEBP, repeat the field or send `image[]`), `prompt` (what to change; with several images call them "image 1", "image 2"), `size` (`auto` default = aspect ratio of the first image at about 1 MP, or `WxH`), `n`, `response_format`, `seed`, `steps` (4), `cfg` (1.0). `mask` is not supported. Uploaded images are deleted from ComfyUI after the request; results are kept like other generated images.

```bash
curl -s http://localhost:8780/v1/images/edits -H "Authorization: Bearer $KEY" \
  -F image=@me.jpg -F image=@jacket.jpg -F response_format=url \
  -F prompt="The person from image 1 wearing the jacket from image 2, walking in Paris. Keep the face unchanged."
```

It needs the ComfyUI-GGUF custom node and these files in `COMFY_DIR/models` (about 23 GB):

| Folder | File | From (huggingface.co) |
|---|---|---|
| `unet/` | `qwen-image-edit-2511-Q4_K_M.gguf` | `unsloth/Qwen-Image-Edit-2511-GGUF` |
| `text_encoders/` | `qwen_2.5_vl_7b_fp8_scaled.safetensors` | `Comfy-Org/Qwen-Image_ComfyUI`, `split_files/text_encoders/` |
| `vae/` | `qwen_image_vae.safetensors` | `Comfy-Org/Qwen-Image_ComfyUI`, `split_files/vae/` |
| `loras/` | `Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors` | `lightx2v/Qwen-Image-Edit-2511-Lightning` |

```python
from openai import OpenAI
c = OpenAI(base_url="http://localhost:8780/v1", api_key="none")   # any non-empty text while auth is off
c.audio.transcriptions.create(model="whisper-1", file=open("recording.wav", "rb"), language="pl")
c.images.generate(model="flux", prompt="red fox in snow", extra_body={"seed": 42, "steps": 25})
c.images.edit(model="qwen-edit", image=[open("me.jpg", "rb")], prompt="same person as an astronaut")
```

## MCP server for agents

`mcp_server/` is an MCP server (transcribe, generate and edit images, status, unload) for agents such as Hermes; see `mcp_server/README.md` for the Hermes config.

## Dashboard

Open `http://<machine-ip>:8780/` (asks for the API key only if auth is on). It shows GPU memory, load and temperature, model state, CPU and RAM,
VRAM buttons (same targets as `/unload`, with an idle-unload countdown), transcription and image history (search, Copy, Open image) and a log viewer.
The header, cards and History / Logs menu stay pinned, and so do the sub-tabs. On a phone (below 768 px) the cards move to a **Status** tab.

### Install on a phone (PWA)

Installable web app shown as **LLMS** on the home screen. Android (Chrome): menu > *Install app* (a real install needs HTTPS or `localhost`, plain HTTP only adds a shortcut).
iOS (Safari): Share > *Add to Home Screen*. The service worker caches only the app shell and never API calls; it is registered only in the production build.
Code layout: see `frontend/README.md` and `backend/README.md`.

## Security

With auth off and `MEDIA_HOST=0.0.0.0` (the default) anyone on the network can transcribe, generate images, read the logs
(they contain recording text) and unload models. Set `MEDIA_API_KEY` or `MEDIA_HOST=127.0.0.1` to restrict it.

There is no TLS, so the key travels in clear text. If the server is reachable beyond a trusted LAN, put a reverse proxy with TLS in front and bind the server to `MEDIA_HOST=127.0.0.1`. Caddy (automatic certificates for a public name, or `tls internal` for a LAN):

```
llms.example.com {
    reverse_proxy 127.0.0.1:8780
}
```

nginx (certificate paths are yours; `client_max_body_size` must be at least `MEDIA_MAX_UPLOAD_MB`, default 50):

```
server {
    listen 443 ssl;
    server_name llms.example.com;
    ssl_certificate     /etc/ssl/llms.crt;
    ssl_certificate_key /etc/ssl/llms.key;
    client_max_body_size 50m;
    location / {
        proxy_pass http://127.0.0.1:8780;
        proxy_set_header Host $host;
    }
}
```

Behind a proxy every request comes from the proxy's address, so the failed-attempt throttle counts all clients together there.

## Logs and tests

Logs are in `backend/logs/` (`whisper.log`, `images.log`, `comfyui.log`, `server.log`), capped at 2 MB each; `whisper.log` and `images.log` are chmod 600.
`backend/output/` holds images from `response_format=url`. `av` is pinned to 16.1.0 (newer versions break faster-whisper).

```bash
cd backend && .venv/bin/python -m unittest discover tests -p test_units.py     # offline unit tests
python backend/tests/test_openai_client.py [--skip-flux]                       # needs a running server and `pip install openai`; MEDIA_URL sets the address
```
