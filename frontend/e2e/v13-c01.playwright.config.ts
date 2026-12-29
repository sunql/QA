/**
 * C01 · 业务对象卡片/列表实拍专用 Playwright 配置。
 *
 * 固定浅色 / 中文 / 100% 缩放 / DPR 1；外部已起隔离前端（5191）时直接复用。
 */
import { defineConfig } from "@playwright/test";

const baseURL = process.env.NAV_UI_BASE_URL ?? "http://localhost:5191";

export default defineConfig({
  testDir: "./",
  testMatch: /v13-c01-business-object-cards\.spec\.ts/,
  timeout: 600_000,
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
});
