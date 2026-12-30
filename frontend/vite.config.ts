import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

// In development the page and the API share one address, exactly as they do behind Nginx.
const api = 'http://localhost:8000';
export default defineConfig({
  plugins: [react()],
  server: { port: 4000, proxy: { '/api': api, '/docs': api, '/openapi.json': api, '/ws': { target: 'ws://localhost:8000', ws: true } } },
});
