# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

The project is also referred to by the short name **LLMS** (local-llm-media-server); the dashboard header shows `LLMS` at every screen size.

OpenAI-compatible API on one GPU machine: Whisper (speech-to-text, in-process `faster-whisper`) and ComfyUI (image generation and reference-image editing, a managed subprocess), plus a React dashboard. `docs/api.md` has the API reference, `docs/configuration.md` all `.env` settings, `README.md` is the short overview; `INSTRUCTION.md` is the end-user guide.

## Commands

Backend (run from `backend/`; the project venv is `backend/.venv`, Python 3.12):

```bash
./run.sh                                              # start the server (loads .env, serves frontend/dist at /)
python -m unittest tests.test_units tests.test_api tests.test_comfy          # offline tests, no GPU/ComfyUI needed
python -m unittest tests.test_api.AuthTests.test_health_stays_open           # a single test
python tests/test_openai_client.py --skip-flux        # end-to-end, needs a running server + `openai` package; NOT part of CI
```

Frontend (run from `frontend/`, pnpm): `pnpm dev` (port 5173, proxies the API to `BACKEND_URL`), `pnpm build` (`tsc -b && vite build` -> `dist/`), `pnpm lint` (oxlint), `pnpm test` (vitest + Testing Library, jsdom; `pnpm test src/api/client.test.ts` for one file, `-t "name"` for one test), `pnpm test:coverage`. Tests live next to the code as `*.test.ts(x)`. The backend serves `frontend/dist`, so UI changes only show on port 8780 after `pnpm build`. `frontend/README.md` and `backend/README.md` hold the per-package setup and layout; keep them in step with this file.

**Running the real backend without a GPU:** `backend/dev_server.py` builds the production app (`create_app`: routes, auth, history, logs, stats, dashboard) and replaces only the two GPU engines with fakes; `/v1/audio/transcriptions` and `/v1/images/generations` really work and return canned results. Data goes to `backend/.devdata/` (gitignored) and is seeded once with sample history and log lines through the real event bus. One-time setup: `uv venv --python 3.12 backend/.venv && grep -v '^nvidia-' backend/requirements.txt > /tmp/req.txt && uv pip install --python backend/.venv/bin/python -r /tmp/req.txt` (the `nvidia-*` wheels are Linux-only). `make setup` does the setup and `make dev` runs backend + Vite together (Ctrl+C stops both; `make help` lists the rest). Or by hand: `backend/.venv/bin/python backend/dev_server.py` (`PORT=`, `MEDIA_API_KEY=` to change) serves the API and `frontend/dist` on http://localhost:8780; for hot reload run `pnpm dev` (port 5173, proxies to 8780). Delete `backend/.devdata/` to re-seed. Gotchas: on Apple Silicon with an x86_64 `uv`/Node toolchain make sure the venv Python is arm64 (`uv python install cpython-3.12-macos-aarch64-none`, then `uv venv --python <that path>`), because `onnxruntime` has no x86_64 macOS wheel; use Node 24 for the frontend (the default Node may be 18 and breaks vite/vitest/oxlint, and `pnpm install` under 18 skips native optional deps, so reinstall under 24); a browser window cannot be shrunk below ~600px, so to see the phone layout (`<768px`) load the app in a narrow `<iframe>` (the breakpoint follows the iframe width) or use devtools device mode.

**Frontend only, no Python:** `node frontend/scripts/mock-api.mjs` is a small stand-in for `/status`, `/logs/*` and `/health` on port 8780 that accepts any API key and serves `frontend/dist`. It does not implement the rest of the API, so prefer `dev_server.py`.

Two path-filtered GitHub workflows. `backend_tests.yml` installs `requirements.txt` without the `nvidia-*` wheels, runs the three test modules **listed explicitly** (a new `tests/test_*.py` must be added to the workflow), and fails under 70% coverage. `frontend_tests.yml` (Node 24, pnpm) runs lint, build and `pnpm test:coverage`. On pushes to `main` the backend workflow also commits `.github/badges/coverage.svg` back as a bot commit, so `git pull --rebase --autostash` before pushing.

## Architecture

- **MCP server (`mcp_server/`):** `llms_mcp.py` is a standalone MCP server (`mcp<2`, FastMCP; stdio by default, `--transport streamable-http` for a URL) that wraps the HTTP API for agents like Hermes. It does not import the backend, has its own venv/requirements and tests (`mcp_server/.venv/bin/python -m unittest discover -s mcp_server/tests`) and workflow `mcp_tests.yml`. `run.sh` and the `llms-mcp.service` unit start it next to the backend (config in `.env`: `MEDIA_MCP*`). A new API route that agents should use needs a tool there.

- **Composition root:** `container.py` builds every service and `app.py` (`create_app`) wires the routers in `api/`. Routers are factories taking the `Container`; tests build the app with a temp-dir `Settings` and replace engine methods on `app.state.container`.
- **GPU arbitration (`core/gpu.py`):** `GpuCoordinator` holds one lock. `async with gpu.use(resource)` serializes work, makes every *other* `GpuResource` (`WhisperEngine`, `ComfyService`) free its VRAM, and raises `QueueFull` (503) beyond `MEDIA_MAX_QUEUE`. `IdleReaper` evicts resources idle past their timeout; `unload_in_s()` feeds the dashboard countdown. New GPU-bound features must go through `gpu.use`.
- **Events:** services publish `RequestFinished` on `EventBus`; `StatsCollector` and `HistoryStore` subscribe. History is persisted as lines in `logs/*.log` and rebuilt from them on startup, so changing a log line format breaks restore (see the codecs in `core/history.py`).
- **Errors:** services raise `ServiceError(status, detail, headers)` and `app.py` turns it into the HTTP response, so services stay free of FastAPI.
- **ComfyUI:** `comfy/process.py` starts/stops the subprocess, `client.py` is the HTTP client (queue prompt, poll history, fetch PNG), `workflows.py` fills request values into the pipelines in `comfyui/workflows/*.json` (fixed node ids, see `comfyui/README.md`). `comfyui/` also pins the ComfyUI and custom node commits (`versions.env`), lists the models and holds `setup.sh`; a new model or node goes there too. Unknown model names fall back to `flux`. `/v1/images/edits` always uses `qwen-edit` (`QwenEditWorkflow`): reference images are uploaded into ComfyUI's `input/llms/` and deleted after the request. `/v1/images/uploads` (`comfy/uploads.py`) keeps a client's reference image in `output/` for 24 h so agents can pass it by url. `comfy/loras.py` lists and validates LoRA files from `COMFY_DIR/models/loras/{sdxl,flux,qwen}` (SDXL graphs chain `LoraLoader` nodes 10-12, `qwen-edit` chains `LoraLoaderModelOnly` nodes 80-82 after the built-in Lightning LoRA, `flux` chains `LoraLoader` nodes 80-82). `comfy/files.py` deletes/purges images in `output/` and flags deleted files in `/logs/images` entries (`annotate`, at read time, so the log files are never rewritten).
- **Version:** `vite.config.ts` computes `__APP_VERSION__` at build time as semver from the Conventional Commits history plus the short sha (`0.9.0+abc1234`): a breaking change (`!` or `BREAKING CHANGE:`) bumps major, `feat` minor, every other type (`fix`, `docs`, `test`, `ci`, `chore`, ...) patch. So commit types decide the version. The header shows `vX.Y.Z` next to the LLMS name (tooltip has the sha).
- **Frontend:** `src/api/` is a typed client with no React, `src/context/` holds auth/status/UI state, `src/hooks/` the polling hooks, `src/components/` the UI (`ui/` is shadcn).
  The dev server proxies only the paths listed in `apiPaths` in `vite.config.ts` (`/status /unload /logs /v1 /health`); add any new backend route prefix there. Coverage excludes `components/ui/`, `main.tsx` and test helpers.

## Conventions and gotchas

- Commit messages are checked by commitlint (Conventional Commits): `type(scope): short subject`, e.g. `feat(vram): show idle unload countdown`. Types: `feat fix docs style refactor perf test build ci chore revert`.
- Do not commit or push unless explicitly asked.
- `main` rejects direct pushes (repository rules): for every change, create a new branch (`git checkout -b <type>/<short-name>`, e.g. `feat/app-version`), push it with `-u` and open a PR against `main` with `gh pr create`. Do not push to `main`.
- `.env`, `backend/logs/`, `__pycache__/` and `*.pyc` are gitignored; only `.env.example` is tracked.
- `av` is pinned to 16.1.0 in `requirements.txt` (newer versions break faster-whisper).
- Tests must not touch a GPU or the network: `test_comfy.py` mocks `httpx`, `test_api.py` fakes the Whisper engine.
