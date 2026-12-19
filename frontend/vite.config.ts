import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// In production FastAPI serves the built files, so the UI and API share one origin.
// In development (`npm run dev`) Vite proxies API calls to the FastAPI server on :8000.
const backend = 'http://127.0.0.1:8000'

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': backend,
      '/healthz': backend,
      '/docs': backend,
      '/openapi.json': backend,
    },
  },
  build: { outDir: 'dist', emptyOutDir: true },
})
