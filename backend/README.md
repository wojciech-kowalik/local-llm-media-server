# Backend

Part of **LLMS** (short name for local-llm-media-server).

FastAPI server exposing an OpenAI-compatible API: Whisper (speech-to-text, in-process `faster-whisper`) and ComfyUI
(image generation, a managed subprocess). It also serves the built dashboard from `../frontend/dist` at `/`.

The API reference is in [docs/api.md](../docs/api.md), every `.env` setting in [docs/configuration.md](../docs/configuration.md); this file covers working on the backend.

## Setup

Python 3.12.

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env        # then edit
./run.sh                    # loads .env and starts the server (default http://0.0.0.0:8780)
```

`av` is pinned to 16.1.0 because newer versions break faster-whisper. Image generation needs ComfyUI installed in
`COMFY_DIR` (default `~/ComfyUI`) with the models.

## Layout

```
server.py             entry point (used by run.sh and the systemd unit)
run.sh                loads .env, runs server.py with .venv
src/media_server/
  container.py        composition root: builds every service
  app.py              create_app: wires routers, turns ServiceError into HTTP responses
  config.py           Settings from environment variables
  api/                routers (audio, images, admin), each a factory taking the Container
  core/               GPU arbitration, event bus, stats, history, logs, auth, errors
  whisper/            WhisperEngine, transcription service, output formats
  comfy/              ComfyUI process manager, HTTP client, workflows, image service
tests/                offline unit/API tests plus an end-to-end script
logs/, output/        runtime data (gitignored)
```

## Design notes

- **One GPU:** `GpuCoordinator` holds a single lock. `async with gpu.use(resource)` serializes work, makes the other
  resource free its VRAM, and raises `QueueFull` (503) beyond `MEDIA_MAX_QUEUE`. `IdleReaper` unloads idle resources.
  New GPU-bound features must go through `gpu.use`.
- **Events:** services publish `RequestFinished` on the `EventBus`; `StatsCollector` and `HistoryStore` subscribe.
  History is stored as lines in `logs/*.log` and rebuilt from them on startup, so changing a log line format breaks
  restore (see the codecs in `core/history.py`).
- **Errors:** services raise `ServiceError(status, detail, headers)`, keeping them free of FastAPI.
- **ComfyUI:** unknown model names fall back to `flux`; `/v1/images/edits` (reference photos) always uses `qwen-edit`.
  Model descriptions and capabilities shown by `/v1/models` are `MODEL_INFO` in `comfy/workflows.py`.

## Running without a GPU

`.venv/bin/python dev_server.py` starts the real app with fake Whisper/ComfyUI engines and seeded sample data in `.devdata/` (setup in the root README, "Try the dashboard without a GPU").

## Tests

Run from `backend/` with the venv active. No GPU, ComfyUI or network is needed: `test_comfy.py` mocks `httpx`
and `test_api.py` fakes the Whisper engine.

```bash
python -m unittest tests.test_units tests.test_api tests.test_comfy
python -m unittest tests.test_api.AuthTests.test_health_stays_open     # a single test
python tests/test_openai_client.py --skip-flux                          # end-to-end; needs a running server and the `openai` package
```

CI (`backend_tests.yml`) lists the three test modules explicitly, so add any new `tests/test_*.py` to the workflow.
It fails under 70% coverage.
