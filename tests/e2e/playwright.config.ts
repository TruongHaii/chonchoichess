import { execFileSync } from 'node:child_process';
import { existsSync } from 'node:fs';
import { resolve } from 'node:path';
import { defineConfig } from '@playwright/test';

// A free port for each run, so that two of them never meet. The workers read it from the environment.
const free = "const s = require('net').createServer().listen(0, '127.0.0.1', () => { console.log(s.address().port); s.close(); })";
const port = Number(process.env.CHESS_LAB_E2E_PORT ??= execFileSync(process.execPath, ['-e', free], { encoding: 'utf8' }).trim());
const root = resolve(__dirname, '../..');
const python = [process.env.CHESS_LAB_PYTHON, `${root}/.venv/bin/python`].find((path) => path && existsSync(path)) ?? 'python3';

export default defineConfig({
  testDir: __dirname,
  outputDir: `${root}/test-results`,
  fullyParallel: false,
  workers: 1,  // one engine, one queue
  retries: 0,
  timeout: 90_000,
  reporter: [['list']],
  use: { baseURL: `http://127.0.0.1:${port}`, viewport: { width: 1440, height: 900 }, locale: 'vi-VN', timezoneId: 'Asia/Ho_Chi_Minh', colorScheme: 'light', contextOptions: { reducedMotion: 'reduce' }, screenshot: 'only-on-failure' },
  webServer: { command: `"${python}" "${__dirname}/server.py" ${port}`, url: `http://127.0.0.1:${port}/api/v1/health`, reuseExistingServer: false, timeout: 30_000, gracefulShutdown: { signal: 'SIGTERM', timeout: 5_000 } },
});
