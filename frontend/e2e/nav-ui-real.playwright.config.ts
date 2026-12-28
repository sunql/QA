/**
 * UI-06 真实截图专用 Playwright 配置（真实后端，禁止 mock）。
 *
 * - 专用端口 5180（避开共享 docker 栈占用的 5173 与 nav-centers 的 5175）；
 * - 不拦截 /api/v1；webServer 仅启动本 worktree 的 vite dev，`/api` 代理到
 *   环境变量 `NAV_UI_BACKEND_URL` 指定的真实隔离后端（默认 http://localhost:18000）；
 * - 已由外部启动前端（隔离环境）时设置 `NAV_UI_BASE_URL`，则不再自起 webServer；
 * - baseURL / 测试身份从环境变量读取，禁止在仓库内写死账号口令；
 * - 固定浅色 / 中文 / 100% 缩放 / deviceScaleFactor=1；390 触屏上下文在 spec 内建。
 */
import { defineConfig } from "@playwright/test";

const baseURL = process.env.NAV_UI_BASE_URL ?? "http://localhost:5180";
const externalFrontend = Boolean(process.env.NAV_UI_BASE_URL);
const backendUrl = process.env.NAV_UI_BACKEND_URL ?? "http://localhost:18000";

export default defineConfig({
  testDir: "./",
  testMatch: /nav-ui-real\.spec\.ts/,
  timeout: 120_000,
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
        command: "npm run dev -- --config e2e/vite.nav-ui-real.config.ts --port 5180 --strictPort",
        url: baseURL,
        reuseExistingServer: false,
        timeout: 120_000,
        env: { NAV_UI_BACKEND_URL: backendUrl },
      },
});
