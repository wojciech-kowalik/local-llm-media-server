import { execSync } from 'node:child_process'
import path from 'node:path'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

const backend = process.env.BACKEND_URL ?? 'http://127.0.0.1:8780'
const apiPaths = ['/status', '/unload', '/logs', '/v1', '/health']

// Every commit gets its own version: <major.minor from package.json>.<commit count> (+ short sha), derived from git at build time.
function appVersion(): string {
  const base = process.env.npm_package_version?.replace(/\.\d+$/, '') ?? '0.1'
  try {
    const git = (a: string) => execSync(`git ${a}`, { stdio: ['ignore', 'pipe', 'ignore'] }).toString().trim()
    return `${base}.${git('rev-list --count HEAD')}+${git('rev-parse --short HEAD')}`
  } catch {
    return `${base}.0`   // no git (e.g. source tarball)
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
