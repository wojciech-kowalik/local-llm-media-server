# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

The project is also referred to by the short name **LLMS** (local-llm-media-server); the dashboard header shows `LLMS` at every screen size.

OpenAI-compatible API on one GPU machine: Whisper (speech-to-text, in-process `faster-whisper`) and ComfyUI (images, a managed subprocess), plus a React dashboard. `README.md` has the API reference and all `.env` settings; `INSTRUCTION.md` is the end-user guide.

## Commands

Backend (run from `backend/`; the project venv is `backend/.venv`, Python 3.12):

```bash
./run.sh                                              # start the server (loads .env, serves frontend/dist at /)
python -m unittest tests.test_units tests.test_api tests.test_comfy          # offline tests, no GPU/ComfyUI needed
python -m unittest tests.test_api.AuthTests.test_health_stays_open           # a single test
python tests/test_openai_client.py --skip-flux        # end-to-end, needs a running server + `openai` package; NOT part of CI
```

Frontend (run from `frontend/`, pnpm): `pnpm dev` (port 5173, proxies the API to `BACKEND_URL`), `pnpm build` (`tsc -b && vite build` -> `dist/`), `pnpm lint` (oxlint), `pnpm test` (vitest + Testing Library, jsdom; `pnpm test src/api/client.test.ts` for one file, `-t "name"` for one test), `pnpm test:coverage`. Tests live next to the code as `*.test.ts(x)`. The backend serves `frontend/dist`, so UI changes only show on port 8780 after `pnpm build`. `frontend/README.md` and `backend/README.md` hold the per-package setup and layout; keep them in step with this file.

**Previewing the UI without the backend** (no GPU, `.venv` or `.env` needed): `node frontend/scripts/mock-api.mjs` starts a mock of `/status`, `/logs/*` and `/health` on port 8780 (`PORT=` to change) that accepts any API key and also serves `frontend/dist`. Either `pnpm build` and open http://localhost:8780, or leave the mock running and start `pnpm dev` (its proxy points at 8780 by default) for hot reload at http://localhost:5173. Extend the fake data in that script when a new endpoint is added. Gotchas: use Node 24 (the default Node here may be 18 and breaks vite/vitest/oxlint; `pnpm install` under 18 also skips native optional deps, so reinstall under 24); a browser window cannot be shrunk below ~600px, so to see the phone layout (`<768px`) load the app in a narrow `<iframe>` (the breakpoint follows the iframe width) or use devtools device mode.

Two path-filtered GitHub workflows. `backend_tests.yml` installs `requirements.txt` without the `nvidia-*` wheels, runs the three test modules **listed explicitly** (a new `tests/test_*.py` must be added to the workflow), and fails under 70% coverage. `frontend_tests.yml` (Node 24, pnpm) runs lint, build and `pnpm test:coverage`. On pushes to `main` the backend workflow also commits `.github/badges/coverage.svg` back as a bot commit, so `git pull --rebase --autostash` before pushing.

## Architecture

- **Composition root:** `container.py` builds every service and `app.py` (`create_app`) wires the routers in `api/`. Routers are factories taking the `Container`; tests build the app with a temp-dir `Settings` and replace engine methods on `app.state.container`.
- **GPU arbitration (`core/gpu.py`):** `GpuCoordinator` holds one lock. `async with gpu.use(resource)` serializes work, makes every *other* `GpuResource` (`WhisperEngine`, `ComfyService`) free its VRAM, and raises `QueueFull` (503) beyond `MEDIA_MAX_QUEUE`. `IdleReaper` evicts resources idle past their timeout; `unload_in_s()` feeds the dashboard countdown. New GPU-bound features must go through `gpu.use`.
- **Events:** services publish `RequestFinished` on `EventBus`; `StatsCollector` and `HistoryStore` subscribe. History is persisted as lines in `logs/*.log` and rebuilt from them on startup, so changing a log line format breaks restore (see the codecs in `core/history.py`).
- **Errors:** services raise `ServiceError(status, detail, headers)` and `app.py` turns it into the HTTP response, so services stay free of FastAPI.
- **ComfyUI:** `comfy/process.py` starts/stops the subprocess, `client.py` is the HTTP client (queue prompt, poll history, fetch PNG), `workflows.py` builds graphs per model family (`workflows_flux.json` is the FLUX template; SDXL graphs are built in code). Unknown model names fall back to `flux`.
- **Frontend:** `src/api/` is a typed client with no React, `src/context/` holds auth/status/UI state, `src/hooks/` the polling hooks, `src/components/` the UI (`ui/` is shadcn).
  The dev server proxies only the paths listed in `apiPaths` in `vite.config.ts` (`/status /unload /logs /v1 /health`); add any new backend route prefix there. Coverage excludes `components/ui/`, `main.tsx` and test helpers.

## Conventions and gotchas

- Commit messages are checked by commitlint (Conventional Commits): `type(scope): short subject`, e.g. `feat(vram): show idle unload countdown`. Types: `feat fix docs style refactor perf test build ci chore revert`.
- Do not commit or push unless explicitly asked.
- `.env`, `backend/logs/`, `__pycache__/` and `*.pyc` are gitignored; only `.env.example` is tracked.
- `av` is pinned to 16.1.0 in `requirements.txt` (newer versions break faster-whisper).
- Tests must not touch a GPU or the network: `test_comfy.py` mocks `httpx`, `test_api.py` fakes the Whisper engine.
