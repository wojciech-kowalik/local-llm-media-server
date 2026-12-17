# Frontend

Part of **LLMS** (short name for local-llm-media-server). The header shows `LLMS` at every width; the full name is kept in its accessible label and the page title.

Dashboard for local-llm-media-server: status, GPU/VRAM and idle-unload countdowns, request history and log tails.
Vite + React 19 + TypeScript + Tailwind 4 + shadcn/ui, managed with pnpm.

## Commands

```bash
pnpm install
pnpm dev               # dev server on :5173, API proxied to BACKEND_URL (default http://127.0.0.1:8780)
pnpm build             # tsc -b && vite build -> dist/
pnpm lint              # oxlint
pnpm test              # vitest (jsdom + Testing Library)
pnpm test:coverage
pnpm test src/api/client.test.ts      # one file
pnpm test -t "name"                   # one test
```

The backend serves `dist/` at `/` (port 8780), so UI changes only show there after `pnpm build`.
In dev, the proxy covers `/status`, `/unload`, `/logs`, `/v1` and `/health`, so there is no CORS to configure.
If the backend has `MEDIA_API_KEY` set, the dashboard shows a login screen and asks for the key.

```bash
BACKEND_URL=http://192.168.1.50:8780 pnpm dev      # point the dev server at another machine
```

No GPU machine at hand? Run `backend/dev_server.py` (real API with fake engines and sample data, see "Try the dashboard without a GPU" in the root README); `pnpm dev` then works against it unchanged.

## Layout

```
src/
  api/          typed API client and response types (no React)
  context/      auth, status and UI state
  hooks/        polling, countdown, history and log-tail hooks
  components/   history/, layout/, logs/, status/, vram/; ui/ is shadcn
  lib/          formatting and class-name helpers
  App.tsx, main.tsx
public/         logo.svg, PWA manifest.webmanifest, sw.js (app-shell service worker) and icons/
```

The PWA service worker is registered only in production builds and never caches API paths; icons are rendered from `public/logo.svg`.

Tests live next to the code as `*.test.ts(x)`. Coverage excludes `components/ui/` (shadcn), `main.tsx` and test helpers.
CI (`frontend_tests.yml`, Node 24) runs lint, build and `pnpm test:coverage`.

See the [root README](../README.md) for the API the dashboard talks to.
