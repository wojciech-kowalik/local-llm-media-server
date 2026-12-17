# Dev helpers: `make dev` runs the GPU-less backend and the Vite dev server together (Ctrl+C stops both).
# Node 24 is needed for the frontend tooling. Vite is started through node_modules/.bin (not `pnpm dev`) so it uses the first `node`
# on PATH; package-manager shims such as Volta can pin an older Node that breaks vite. Put a newer Node first on PATH if needed.
VITE ?= node_modules/.bin/vite
PY      ?= backend/.venv/bin/python
PYTHON  ?= python3.12

.PHONY: help setup dev backend frontend build stop

help:
	@echo "make setup     one-time: backend venv (no nvidia wheels) + frontend deps"
	@echo "make dev       backend (fake GPU engines, sample data) on :8780 + Vite on :5173, hot reload"
	@echo "make backend   only the dev backend (also serves frontend/dist on :8780)"
	@echo "make frontend  only the Vite dev server (proxies to :8780)"
	@echo "make build     build the dashboard into frontend/dist"
	@echo "make stop      stop anything left listening on :8780 / :5173"

setup:
	cd backend && (uv venv --python 3.12 .venv 2>/dev/null || $(PYTHON) -m venv .venv)
	grep -v '^nvidia-' backend/requirements.txt > backend/.venv/requirements-dev.txt
	cd backend && (uv pip install --python .venv/bin/python -r .venv/requirements-dev.txt || .venv/bin/pip install -r .venv/requirements-dev.txt)
	cd frontend && pnpm install

$(PY):
	@echo "backend/.venv is missing, run 'make setup' first" && exit 1

backend: $(PY)
	cd backend && .venv/bin/python dev_server.py

frontend:
	cd frontend && $(VITE)

# both processes in one shell: the trap stops the backend when Vite exits or on Ctrl+C
dev: $(PY)
	@trap 'kill 0' INT TERM EXIT; \
	(cd backend && .venv/bin/python dev_server.py) & \
	(cd frontend && $(VITE)) & \
	wait

build:
	cd frontend && node_modules/.bin/tsc -b && $(VITE) build

stop:
	-lsof -ti tcp:8780 -sTCP:LISTEN | xargs kill
	-lsof -ti tcp:5173 -sTCP:LISTEN | xargs kill
