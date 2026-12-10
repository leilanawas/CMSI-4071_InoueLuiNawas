import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    host: '0.0.0.0',
    port: 5174,
    // Cloudflare quick tunnels + phone testing
    allowedHosts: ['.trycloudflare.com', 'localhost', '127.0.0.1'],
    // Same-origin /api so a single HTTPS tunnel works on phones
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8741',
        changeOrigin: true,
      },
    },
  },
})
