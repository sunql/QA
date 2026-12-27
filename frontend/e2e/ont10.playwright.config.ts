/**
 * ONT-10（C5）浏览器联验专用 Playwright 配置。
 *
 * 与根 `playwright.config.ts` 的差别：
 * - 使用独立端口 5174（本机 5173 被常驻 qa-frontend 容器占用，复用会跑到旧构建）；
 * - `reuseExistingServer: false` ⇒ 强制对本 worktree 源码起 vite dev；
 * - 仅匹配 `ont10-drafts.spec.ts`（浏览器层 mock，不连真实后端/DB）。
 */

import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./",
  testMatch: /ont10-drafts\.spec\.ts/,
  timeout: 30_000,
  expect: { timeout: 8_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  use: {
    baseURL: "http://localhost:5174",
    trace: "on-first-retry",
    screenshot: "only-on-failure",
  },
  webServer: {
    command: "npm run dev -- --port 5174 --strictPort",
    url: "http://localhost:5174",
    reuseExistingServer: false,
    timeout: 120_000,
  },
});
