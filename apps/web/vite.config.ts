import react from '@vitejs/plugin-react';
import { fileURLToPath } from 'node:url';
import { defineConfig } from 'vitest/config';

const api = `http://127.0.0.1:${process.env.CHESS_LAB_PORT ?? 8100}`;

export default defineConfig({
  plugins: [react()],
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
  server: { host: '127.0.0.1', port: Number(process.env.CHESS_LAB_WEB_PORT ?? 5273), strictPort: true, proxy: { '/api': { target: api, changeOrigin: true } } },
  build: { target: 'es2023', sourcemap: false },
  test: { environment: 'jsdom', setupFiles: ['tests/setup.ts'], include: ['tests/**/*.test.{ts,tsx}'] },
});
