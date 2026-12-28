/**
 * NAV-08 七中心导航浏览器用例专用 Playwright 配置。
 *
 * 与根 `playwright.config.ts` 的差别：
 * - 使用独立端口 5175（本机 5173 被共享 docker 栈 qa-frontend 占用，复用会跑到
 *   旧构建/共享数据面）；
 * - `reuseExistingServer: false` ⇒ 强制对本 worktree 源码起 vite dev；
 * - 仅匹配 `nav-centers.spec.ts`，浏览器层 mock `/api/v1`（不连真实后端/DB）。
 */

import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./",
  testMatch: /nav-centers\.spec\.ts/,
  timeout: 45_000,
  expect: { timeout: 8_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  use: {
    baseURL: "http://localhost:5175",
    trace: "on-first-retry",
    screenshot: "only-on-failure",
  },
  webServer: {
    command: "npm run dev -- --port 5175 --strictPort",
    url: "http://localhost:5175",
    reuseExistingServer: false,
    timeout: 120_000,
  },
});
