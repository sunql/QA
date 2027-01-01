/**
 * Q4-C01 · 样板集成补验与 0235 回归 · 隔离 Playwright 配置。
 *
 * 目标栈：vite dev 5191 → uvicorn 127.0.0.1:8041 → 5434/qa_metadata_test_q4c01（0235）。
 * 纪律：真实浏览器 + 真实后端，禁止 mock / 禁止 page.route 拦截 /api/v1。
 *
 * 运行（从 frontend 目录）：
 *   Q4C01_BASE_URL=http://127.0.0.1:5191 \
 *   Q4C01_API_URL=http://127.0.0.1:8041/api/v1 \
 *   Q4C01_SHOTS_DIR=<abs>/docs/nav/ui/shots/q4-c01-0235 \
 *   Q4C01_EVIDENCE_DIR=<abs>/Harness/changes/2026-12-31-q4-c01-sample-integration-0235/evidence \
 *   Q4C01_PASSWORD=... \
 *     npx playwright test -c <archive>/tools/playwright.q4c01.config.ts
 */
import { createRequire } from "node:module";
import path from "node:path";

const frontendDir = process.env.Q4C01_FRONTEND_DIR ?? process.cwd();
const require = createRequire(path.join(frontendDir, "package.json"));
const { defineConfig } = require("@playwright/test");

const BASE = process.env.Q4C01_BASE_URL ?? "http://127.0.0.1:5191";
const EVIDENCE = process.env.Q4C01_EVIDENCE_DIR ?? path.join(__dirname, "..", "evidence");

export default defineConfig({
    testDir: __dirname,
    testMatch: ["q4c01_capture.spec.ts"],
    timeout: 180_000,
    expect: { timeout: 15_000 },
    fullyParallel: false,
    workers: 1,
    retries: 0,
    reporter: [
        ["list"],
        ["json", { outputFile: path.join(EVIDENCE, "playwright-q4c01-result.json") }],
    ],
    use: {
        baseURL: BASE,
        locale: "zh-CN",
        colorScheme: "light",
        deviceScaleFactor: 1,
        viewport: { width: 1440, height: 900 },
        trace: "off",
        screenshot: "only-on-failure",
    },
});
