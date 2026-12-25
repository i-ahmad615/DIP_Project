import react from '@vitejs/plugin-react';
import { defineConfig, type Plugin } from 'vite';

/** Every browser that can run this app reads woff2, so other formats are left out. */
const onlyModernFonts: Plugin = {
  name: 'only-modern-fonts',
  enforce: 'pre',
  transform(code, id) {
    if (!id.includes('katex') || !id.endsWith('.css')) return null;
    return code.replace(/,url\([^)]*\.(?:woff|ttf)\) format\("\w+"\)/g, '');
  },
};

export default defineConfig({
  plugins: [onlyModernFonts, react()],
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
