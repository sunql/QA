/**
 * Q4-B09 隔离 Playwright 配置（归档副本）。
 *
 * 目的：把 UI E2E 打到**隔离栈**（vite dev 5179 → uvicorn 8019 → 5434
 * `qa_metadata_test_q4b09`），避免写 5433（dev/prod 同体库）。
 *
 * 前置：
 *   1. 后端：`cd backend && ENABLE_NAV_CENTERS=true ENABLE_AGENT_ORCHESTRATION=true \
 *        ENABLE_AI_APPLICATIONS=true RATE_LIMIT_REQUESTS=1000000 \
 *        .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8019`
 *   2. 前端：`cd frontend && npx vite --config vite.config.q4b09.config.ts`
 *   3. 夹具：`python3 -I tools/clone_menu_rbac_fixture.py`（5433 只读 → 5434 可写）
 *
 * 运行（从 frontend 目录）：
 *   NODE_PATH="$PWD/node_modules" Q4B09_BASE_URL=http://localhost:5179 \
 *     npx playwright test -c <archive>/tools/playwright.q4b09.config.ts
 *
 * 说明：`@playwright/test` 的解析依赖 NODE_PATH（归档目录不在 frontend/ 之下，
 * Node 的逐级向上查找找不到 node_modules）。
 */
import { createRequire } from "node:module";
import path from "node:path";

const frontendDir = process.env.Q4B09_FRONTEND ?? process.cwd();
const require = createRequire(path.join(frontendDir, "package.json"));
const { defineConfig } = require("@playwright/test");

const ISOLATED_BASE = process.env.Q4B09_BASE_URL ?? "http://localhost:5179";

export default defineConfig({
    testDir: __dirname,
    timeout: 60_000,
    expect: { timeout: 15_000 },
    fullyParallel: false,
    workers: 1,
    retries: 0,
    reporter: [["list"], ["json", { outputFile: "test-results/q4b09-menu-admin-ui.json" }]],
    use: {
        baseURL: ISOLATED_BASE,
        trace: "off",
        screenshot: "only-on-failure",
    },
});
