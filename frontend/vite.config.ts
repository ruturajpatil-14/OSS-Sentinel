import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

export default defineConfig({
  plugins: [react()],
  build: { rollupOptions: { output: { manualChunks: { charts: ['recharts'] } } } },
  server: {
    host: '127.0.0.1',
    proxy: {
      '/api': process.env.SENTINEL_API_URL || 'http://127.0.0.1:8000',
      '/docs': process.env.SENTINEL_API_URL || 'http://127.0.0.1:8000',
      '/openapi.json': process.env.SENTINEL_API_URL || 'http://127.0.0.1:8000',
    },
  },
});
