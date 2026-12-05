import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: './tests',
  timeout: 60000,
  use: {
    baseURL: process.env.SENTINEL_TEST_URL || 'http://127.0.0.1:5173',
    launchOptions: process.env.SENTINEL_BROWSER ? { executablePath: process.env.SENTINEL_BROWSER } : {},
    screenshot: 'only-on-failure',
    trace: 'retain-on-failure',
  },
});
