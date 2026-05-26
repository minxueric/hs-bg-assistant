import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import { resolve } from 'path';

// Vite bundles the React UI into ``dist/``; Electron loads that as the overlay
// page. We keep base="./" so the HTML works under the file:// protocol that
// Electron uses for packaged builds.
export default defineConfig({
  plugins: [react()],
  base: './',
  build: {
    outDir: 'dist',
    rollupOptions: {
      input: resolve(__dirname, 'index.html'),
    },
  },
});
