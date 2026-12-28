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

No GPU? `make setup` once, then `make dev` (see [docs/development.md](docs/development.md)).

How it works: one GPU, so requests are queued and run one at a time. Whisper loads on the first recording and unloads after
`WHISPER_IDLE_UNLOAD` s (600). ComfyUI starts on the first image request and stops after `COMFY_IDLE_STOP` s (600).
When the task type changes, the other side frees its VRAM. Requires ComfyUI in `COMFY_DIR` (default `~/ComfyUI`) with the models; `./comfyui/setup.sh` installs it with pinned versions, and the pipelines live in `comfyui/workflows/` (see `comfyui/README.md`).

## Documentation

| File | Contents |
|---|---|
| [docs/api.md](docs/api.md) | endpoints, request fields, errors, examples, `qwen-edit` model files |
| [docs/loras.md](docs/loras.md) | installing and using LoRAs |
| [docs/configuration.md](docs/configuration.md) | every `backend/.env` setting |
| [docs/development.md](docs/development.md) | dev mode without a GPU, logs, tests |
| [INSTRUCTION.md](INSTRUCTION.md) | user guide (start and stop, models, Hermes, troubleshooting) |
| [mcp_server/README.md](mcp_server/README.md) | MCP server for agents (transcribe, generate and edit images, status, unload) |
| [backend/README.md](backend/README.md), [frontend/README.md](frontend/README.md) | code layout |
| [comfyui/README.md](comfyui/README.md) | ComfyUI setup and pipelines |

## Dashboard

Open `http://<machine-ip>:8780/` (asks for the API key only if auth is on). It shows GPU memory, load and temperature, model state, CPU and RAM,
VRAM buttons (same targets as `/unload`, with an idle-unload countdown), transcription and image history (search, Copy, Open image) and a log viewer.
The header, cards and History / Logs menu stay pinned, and so do the sub-tabs. On a phone (below 768 px) the cards move to a **Status** tab.

### Install on a phone (PWA)

Installable web app shown as **LLMS** on the home screen. Android (Chrome): menu > *Install app* (a real install needs HTTPS or `localhost`, plain HTTP only adds a shortcut).
iOS (Safari): Share > *Add to Home Screen*. The service worker caches only the app shell and never API calls; it is registered only in the production build.

## Security

With auth off and `MEDIA_HOST=0.0.0.0` (the default) anyone on the network can transcribe, generate images, read the logs
(they contain recording text) and unload models. Set `MEDIA_API_KEY` or `MEDIA_HOST=127.0.0.1` to restrict it. There is no TLS.
