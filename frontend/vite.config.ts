import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        // The dev server may run on any port; present the trusted backend origin to Django's CSRF check.
        headers: { origin: 'http://127.0.0.1:8000' },
      },
    },
  },
})
