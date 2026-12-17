import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// During development the Python server (python -m langtutor.server) runs on :8000
// and Vite forwards /api to it. In production the Python server serves web/dist itself.
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: { '/api': 'http://127.0.0.1:8000' },
  },
})
