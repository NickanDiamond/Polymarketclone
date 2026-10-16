import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Proxies /api calls to the FastAPI backend during local dev so the
// frontend can just call fetch('/api/...') with no CORS juggling.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: 'http://localhost:8000',
        changeOrigin: true,
      },
    },
  },
})
