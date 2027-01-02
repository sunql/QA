/**
 * NAV-F03 · 19 场景 × 2 视口 交互补验专用 Playwright 配置（真实栈，禁止 mock）。
 *
 * - 不拦截 /api/v1；不注入静态 HTML；不改 DOM。
 * - 已由外部启动隔离前端（默认 127.0.0.1:5224）与真实后端（127.0.0.1:8074）时，
 *   设置 NAV_UI_BASE_URL 即不再自起 webServer。
 * - 凭据必须经环境变量注入（NAV_UI_USERNAME / NAV_UI_PASSWORD 等），禁止落仓库。
 */
import { defineConfig } from "@playwright/test";

const baseURL = process.env.NAV_UI_BASE_URL ?? "http://127.0.0.1:5224";
const externalFrontend = Boolean(process.env.NAV_UI_BASE_URL);

export default defineConfig({
  testDir: "./",
  testMatch: /nav-f03-interaction\.spec\.ts/,
  timeout: 180_000,
  expect: { timeout: 10_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  forbidOnly: true,
  reporter: [["list"]],
  use: {
    baseURL,
    locale: "zh-CN",
    colorScheme: "light",
    deviceScaleFactor: 1,
    viewport: { width: 1440, height: 900 },
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  webServer: externalFrontend
    ? undefined
    : {
        command: "npm run dev -- --port 5224 --strictPort",
        url: baseURL,
        reuseExistingServer: false,
        timeout: 120_000,
      },
});
