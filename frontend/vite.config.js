import { defineConfig } from 'vite';
import vue from '@vitejs/plugin-vue';
import { copyFileSync, mkdirSync } from 'node:fs';
export default defineConfig({
  plugins: [
    vue(),
    {
      name: 'print-cards',
      closeBundle() {
        mkdirSync('dist', { recursive: true });
        copyFileSync('cards.html', 'dist/cards.html');
      },
    },
  ],
  build: { outDir: 'dist', emptyOutDir: true },
  server: {
    proxy: {
      '/api': { target: 'http://127.0.0.1:8765', changeOrigin: false },
    },
  },
});
