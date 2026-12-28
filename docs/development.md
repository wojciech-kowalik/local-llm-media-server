# Development

[Back to README](../README.md)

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

## Logs and tests

Logs are in `backend/logs/` (`whisper.log`, `images.log`, `comfyui.log`, `server.log`), capped at 2 MB each; `whisper.log` and `images.log` are chmod 600.
`backend/output/` holds images from `response_format=url`. `av` is pinned to 16.1.0 (newer versions break faster-whisper).

```bash
cd backend && .venv/bin/python -m unittest discover tests -p test_units.py     # offline unit tests
python backend/tests/test_openai_client.py [--skip-flux]                       # needs a running server and `pip install openai`; MEDIA_URL sets the address
```
