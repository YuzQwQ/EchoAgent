import { defineConfig } from 'vitest/config';
import vue from '@vitejs/plugin-vue';

export default defineConfig({
  base: './',
  plugins: [vue()],
  build: {
    outDir: 'renderer',
    emptyOutDir: true,
    rollupOptions: {
      input: {
        main: 'index.html',
        trace: 'trace-window.html',
      },
    },
  },
  test: {
    environment: 'jsdom',
  },
});
