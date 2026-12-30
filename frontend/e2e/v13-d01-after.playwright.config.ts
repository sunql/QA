/**
 * UI-V15-B · V1.3「改后 V31」实拍专用 Playwright 配置（真实后端，禁止 mock）。
 *
 * 与 UI-V15-A 改前配置**逐字同口径**：不拦截 /api/v1、固定浅色 / 中文 /
 * 100% 缩放 / DPR 1 / workers=1；
 * - 外部已起前端（隔离环境 5180）时用 NAV_UI_BASE_URL 指向它，不再自起 webServer；
 * - 账号口令只从环境变量读，禁止写进仓库。
 */
import { defineConfig } from "@playwright/test";

const baseURL = process.env.NAV_UI_BASE_URL ?? "http://localhost:5180";
const externalFrontend = Boolean(process.env.NAV_UI_BASE_URL);
const backendUrl = process.env.NAV_UI_BACKEND_URL ?? "http://127.0.0.1:18000";

export default defineConfig({
  testDir: "./",
  testMatch: /v13-d01-after\.spec\.ts/,
  timeout: 900_000,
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
    actionTimeout: 30_000,
    navigationTimeout: 30_000,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  webServer: externalFrontend
    ? undefined
    : {
        command:
          "npm run dev -- --config e2e/vite.nav-ui-real.config.ts --port 5180 --strictPort",
        url: baseURL,
        reuseExistingServer: false,
        timeout: 120_000,
        env: { NAV_UI_BACKEND_URL: backendUrl },
      },
});
