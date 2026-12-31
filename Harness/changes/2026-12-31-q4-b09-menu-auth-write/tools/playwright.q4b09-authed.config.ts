/**
 * Q4-B09 隔离 Playwright 配置（**已登录身份**版，2026-12-31 接手者新增）。
 *
 * 与同目录 `playwright.q4b09.config.ts`（前代理落盘、7/7 失败）的关系：
 *   - 前者**不改动**；它失败的真实原因见 `verification.md`「UI E2E 缺口」段
 *     （spec 未登录 ⇒ RequireAuth 把 /admin/menus 弹到 /login ⇒ 首个
 *     `.ant-tabs-tab 树形视图` 断言必然失败）。
 *   - 本配置 + `menu_admin_ui_q4b09_authed.spec.ts` 是**新增**的补证用例：
 *     走**真实登录表单**（POST /api/v1/auth/login → 真实 JWT → Bearer），
 *     再用真实后端做菜单写 / 授权写 / 拒绝后读回。
 *
 * 目标栈（与前代理一致，且当前仍在跑）：
 *   vite dev 5179 → uvicorn 127.0.0.1:8019 → 5434 `qa_metadata_test_q4b09`
 *   （5433 dev/prod 同体库**只读**，本包不写）
 *
 * 运行（从 frontend 目录）：
 *   NODE_PATH="$PWD/node_modules" Q4B09_BASE_URL=http://localhost:5179 \
 *   Q4B09_UI_USERNAME=... Q4B09_UI_PASSWORD=... \
 *     npx playwright test -c <archive>/tools/playwright.q4b09-authed.config.ts
 *
 * 凭据纪律：用户名/口令**只经环境变量**传入，不落盘、不进截图、不进报告。
 */
import { createRequire } from "node:module";
import path from "node:path";

const frontendDir = process.env.Q4B09_FRONTEND ?? process.cwd();
const require = createRequire(path.join(frontendDir, "package.json"));
const { defineConfig } = require("@playwright/test");

const ISOLATED_BASE = process.env.Q4B09_BASE_URL ?? "http://localhost:5179";

export default defineConfig({
    testDir: __dirname,
    testMatch: ["menu_admin_ui_q4b09_authed.spec.ts"],
    timeout: 90_000,
    expect: { timeout: 15_000 },
    fullyParallel: false,
    workers: 1,
    retries: 0,
    reporter: [
        ["list"],
        ["json", { outputFile: "test-results/q4b09-menu-admin-ui-authed.json" }],
    ],
    use: {
        baseURL: ISOLATED_BASE,
        trace: "off",
        screenshot: "only-on-failure",
        viewport: { width: 1440, height: 900 },
    },
});
