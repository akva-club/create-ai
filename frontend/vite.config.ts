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
        target: 'https://tiktok.akva.club',
        ws: true,
        changeOrigin: true,
        // The API sets cookies for akva.club and checks Origin for CSRF: present this dev host as the site.
        cookieDomainRewrite: '',
        headers: { origin: 'https://tiktok.akva.club' },
      },
    },
  },
})
