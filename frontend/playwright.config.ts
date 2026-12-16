import { defineConfig } from '@playwright/test'
const fixture = 'http://127.0.0.1:' + (process.env.XINGPAN_TEST_PORT || '8766')
export default defineConfig({
  testDir: './e2e',
  workers: 1,
  timeout: 30000,
  webServer: process.env.XINGPAN_URL
    ? undefined
    : {
        command: 'uv run python -m tests.serve',
        cwd: '../backend',
        url: fixture + '/api/v1/calendar',
        timeout: 60000,
      },
  use: {
    baseURL: process.env.XINGPAN_URL || fixture,
    channel: 'chrome',
    headless: true,
    locale: 'zh-CN',
  },
})
