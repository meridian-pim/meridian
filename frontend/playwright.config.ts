import { defineConfig, devices } from '@playwright/test'

/**
 * E2E 跑在真实后端上，不 mock。
 * 前置：PostgreSQL 已起、后端跑在 8000、且存在测试账号（见 e2e/README.md）。
 * 被测地址是前端 dev server（默认 5173），API 由 vite proxy 转到 8000。
 *
 * 用 `localhost` 而不是 `127.0.0.1`：vite 默认监听 `localhost`，在 IPv6 优先的
 * 机器上只绑到 `::1`，此时探测 `127.0.0.1:5173` 永远连不上，webServer 会一直
 * 等到超时（「Timed out waiting 60000ms from config.webServer」）。
 */
const baseURL = process.env.E2E_BASE_URL ?? 'http://localhost:5173'
// 默认本地运行只需要 Chromium，跨浏览器验证时显式启用额外项目。
const includeExtraBrowsers = process.env.E2E_ALL_BROWSERS === '1'

export default defineConfig({
  testDir: './e2e',
  fullyParallel: false, // 共用一个后端数据库，串行跑避免互相干扰
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 2 : 0,
  workers: 1,
  timeout: 60_000,
  expect: { timeout: 15_000 },
  reporter: process.env.CI ? [['github'], ['html', { open: 'never' }]] : [['list']],

  use: {
    baseURL,
    trace: 'on-first-retry',
    screenshot: 'only-on-failure',
    locale: 'zh-CN',
    timezoneId: 'Asia/Shanghai',
    actionTimeout: 15_000,
    navigationTimeout: 30_000,
  },

  projects: [
    { name: 'chromium', use: { ...devices['Desktop Chrome'] } },
    // iPhone 15 描述默认走 WebKit。套 Chromium 视口/触摸，避免再装一层浏览器。
    {
      name: 'mobile',
      use: { ...devices['iPhone 15'], browserName: 'chromium' },
    },
    ...(includeExtraBrowsers ? [{ name: 'firefox', use: { ...devices['Desktop Firefox'] } }] : []),
    ...(includeExtraBrowsers ? [{ name: 'webkit', use: { ...devices['Desktop Safari'] } }] : []),
  ],

  webServer: process.env.E2E_NO_SERVER
    ? undefined
    : {
        command: 'npm run dev',
        url: baseURL,
        reuseExistingServer: !process.env.CI,
        timeout: 60_000,
      },
})
