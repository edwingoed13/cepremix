import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import tailwindcss from '@tailwindcss/vite'
import { fileURLToPath, URL } from 'node:url'

// https://vite.dev/config/
export default defineConfig({
  plugins: [vue(), tailwindcss()],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  server: {
    port: 5173,
    // Proxy hacia FastAPI en desarrollo: el front en :5173 habla con el backend en :8000
    proxy: {
      '/api': 'http://127.0.0.1:8000',
      '/ws': { target: 'ws://127.0.0.1:8000', ws: true },
      '/stream': 'http://127.0.0.1:8000',
      '/audio': 'http://127.0.0.1:8000',
      '/canvas': 'http://127.0.0.1:8000',
      '/acceso/api': 'http://127.0.0.1:8000',
    },
  },
})
