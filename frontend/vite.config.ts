import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// In dev, forward API calls to the FastAPI dev server (no CORS needed).
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: { '/api': 'http://localhost:8000' },
  },
})
