/**
 * NAV-R04 移动端菜单触控遮挡 · 专用 Playwright 配置。
 *
 * 沿用 #351（PR #351 / nav/nav-08 分支）的 `nav-centers.playwright.config.ts`，
 * 仅把 testMatch 改为本单的独立触摸 spec（`nav-centers-touch.spec.ts`），
 * 不把 #351 的整份验收 spec 带入产品补丁。
 *
 * 与根 `playwright.config.ts` 的差别：
 * - 使用独立端口 5175（本机 5173 被共享 docker 栈 qa-frontend 占用，复用会跑到
 *   旧构建/共享数据面）；
 * - `reuseExistingServer: false` ⇒ 强制对本 worktree 源码起 vite dev；
 * - 浏览器层 mock `/api/v1`（不连真实后端/DB）。
 *
 * ⚠ `outputDir` 必须落在 vite 监听根（`frontend/`）之外：失败用例会写截图/
 *  trace，若写在 `frontend/` 内会触发 vite dev server 重启，导致随后用例
 *  偶发 `net::ERR_CONNECTION_REFUSED`（实测：输出目录在 `frontend/` 内时
 *  repeat-each=3 有 15 例假红；移到仓库根后 36/36 通过）。此处用系统临时目录，
 * 既不污染仓库也不触发 vite 监听。
 */

import { defineConfig } from "@playwright/test";
import { tmpdir } from "node:os";
import { join } from "node:path";

export default defineConfig({
  testDir: "./",
  testMatch: /nav-centers-touch\.spec\.ts/,
  timeout: 45_000,
  expect: { timeout: 8_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  outputDir: join(tmpdir(), "qa-nav-r04-playwright"),
  use: {
    baseURL: "http://localhost:5175",
    // NAV-R04 需要真实触摸事件（tap）验证触控命中。
    hasTouch: true,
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
