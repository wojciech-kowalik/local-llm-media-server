import { execSync } from 'node:child_process'
import path from 'node:path'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

const backend = process.env.BACKEND_URL ?? 'http://127.0.0.1:8780'
const apiPaths = ['/status', '/unload', '/logs', '/v1', '/health']

// Semantic version derived from Conventional Commits history at build time: breaking (`!` or BREAKING CHANGE) -> major,
// feat -> minor, fix/perf/refactor -> patch; docs/test/ci/chore/style/build do not bump. The short sha makes every commit unique.
export function bump(v: [number, number, number], subject: string, body: string): [number, number, number] {
  const m = /^(\w+)(?:\([^)]*\))?(!)?:/.exec(subject)
  if (!m) return v
  const [, type, bang] = m
  if (bang || /^BREAKING[ -]CHANGE:/m.test(body)) return [v[0] + 1, 0, 0]
  if (type === 'feat') return [v[0], v[1] + 1, 0]
  if (type === 'fix' || type === 'perf' || type === 'refactor') return [v[0], v[1], v[2] + 1]
  return v
}

function appVersion(): string {
  try {
    const git = (a: string) => execSync(`git ${a}`, { stdio: ['ignore', 'pipe', 'ignore'], maxBuffer: 64 << 20 }).toString()
    let v: [number, number, number] = [0, 0, 0]
    for (const c of git('log --reverse --format=%s%x1f%b%x1e').split('\x1e')) {
      const [subject, body = ''] = c.trim().split('\x1f')
      if (subject) v = bump(v, subject, body)
    }
    return `${v.join('.')}+${git('rev-parse --short HEAD').trim()}`
  } catch {
    return '0.0.0'   // no git (e.g. source tarball)
  }
}

// https://vite.dev/config/
export default defineConfig({
  define: { __APP_VERSION__: JSON.stringify(appVersion()) },
  plugins: [react(), tailwindcss()],
  resolve: { alias: { '@': path.resolve(__dirname, 'src') } },
  test: {
    environment: 'jsdom',
    globals: true,
    include: ['src/**/*.test.{ts,tsx}'],
    setupFiles: ['src/setup-tests.ts'],
    coverage: { provider: 'v8', include: ['src/**'], exclude: ['src/components/ui/**', 'src/**/*.test.*', 'src/main.tsx', 'src/setup-tests.ts', 'src/test-utils.tsx'], reporter: ['text', 'json-summary', 'cobertura'] },
  },
  server: { proxy: Object.fromEntries(apiPaths.map((p) => [p, backend])) },   // dev: same origin as the API, no CORS
})
