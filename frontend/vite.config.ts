import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

// The dev server proxies the API to a running `sagebox serve --dev --port <SAGEBOX_PORT>` (default 8765).
// Open that server's address once (it carries the token and sets the cookie), then open http://127.0.0.1:5173/.
const backend = `http://127.0.0.1:${process.env.SAGEBOX_PORT ?? '8765'}`

export default defineConfig({
  plugins: [react()],
  build: {
    outDir: '../src/sagebox/web',
    emptyOutDir: true,
  },
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    proxy: {
      '/api': { target: backend, changeOrigin: true },
      '/ws': { target: backend, changeOrigin: true, ws: true },
    },
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.ts'],
    globals: true,
    css: false,
  },
})
