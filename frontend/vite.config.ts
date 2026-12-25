import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: { '/api': 'http://127.0.0.1:8000', '/start': 'http://127.0.0.1:8000' },
  },
  build: {
    // The Python server delivers the built interface from this folder.
    outDir: '../backend/app/static',
    emptyOutDir: true,
    chunkSizeWarningLimit: 1200,
  },
});
