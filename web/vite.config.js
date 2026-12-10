import { defineConfig } from 'vite'
import { svelte } from '@sveltejs/vite-plugin-svelte'

// The built pages are served by the Python server from `web/dist`.
// In development (`npm run dev`) the API calls are proxied to a server on port 8000.
export default defineConfig({
  plugins: [svelte()],
  base: './',
  server: { proxy: { '/api': 'http://localhost:8000', '/ws': { target: 'ws://localhost:8000', ws: true } } },
})
