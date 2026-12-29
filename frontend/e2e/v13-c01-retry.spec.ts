/**
 * C01 · 失败态与重试恢复（真实进程级断开 + 真实「重试」点击 + 真实单 toast）。
 *
 * 与主采集分开执行（避免正常采集期间断开后端）。
 * 环境变量：NAV_UI_BASE_URL / NAV_UI_USERNAME / NAV_UI_PASSWORD /
 *           NAV_C01_BACKEND_PID / NAV_C01_BACKEND_CMD / NAV_C01_HEALTH_URL /
 *           NAV_C01_SHOTS_DIR / NAV_C01_RUN_FILE / NAV_C01_SHA
 */
import { test } from "@playwright/test";
import { spawn } from "node:child_process";
import { mkdirSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";

import {
  createViewportContext,
  loginRealAndCaptureNav,
  parseViewport,
  takeStableScreenshot,
  waitForPageStable,
  waitForShellReady,
  type RunEnv,
} from "./support/navUiReal";

const PHASE = "after";
const SHA = process.env.NAV_C01_SHA ?? "nosha";
const SHOTS_DIR = resolve(
  process.env.NAV_C01_SHOTS_DIR ??
    "Harness/changes/2026-12-29-v10-c01-business-object-cards/evidence/shots",
);
const RUN_FILE = resolve(
  process.env.NAV_C01_RUN_FILE ??
    "Harness/changes/2026-12-29-v10-c01-business-object-cards/evidence/run-c01-retry.json",
);
const HEALTH_URL =
  process.env.NAV_C01_HEALTH_URL ?? "http://127.0.0.1:18011/api/v1/health";

async function waitForBackend(down: boolean, timeoutMs: number): Promise<void> {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    try {
      const response = await fetch(HEALTH_URL);
      if (down && !response.ok) return;
      if (!down && response.ok) return;
    } catch {
      if (down) return;
    }
    await new Promise((resolveFn) => setTimeout(resolveFn, 300));
  }
  throw new Error(
    down ? "后端未在超时内停止响应" : "后端未在超时内恢复",
  );
}

test("C01 · 失败态与重试恢复（真实断开后端）", async ({ browser }) => {
  const username = process.env.NAV_UI_USERNAME ?? "";
  const password = process.env.NAV_UI_PASSWORD ?? "";
  const pid = Number(process.env.NAV_C01_BACKEND_PID ?? "");
  const restartCmd = process.env.NAV_C01_BACKEND_CMD ?? "";
  if (!username || !password || !pid || !restartCmd) {
    throw new Error(
      "缺少 NAV_UI_USERNAME / NAV_UI_PASSWORD / NAV_C01_BACKEND_PID / NAV_C01_BACKEND_CMD",
    );
  }
  const env: RunEnv = {
    baseUrl: (process.env.NAV_UI_BASE_URL ?? "http://localhost:5191").replace(/\/$/, ""),
    username,
    password,
    phase: PHASE,
    sha: SHA,
    only: ["V31"],
    shotsDir: SHOTS_DIR,
    chatPrompt: "",
    documentKey: "",
    objectCode: "",
    previewPath: "/preview",
  };
  const session = await loginRealAndCaptureNav(browser, env);
  const context = await createViewportContext(
    browser,
    env,
    session.storageState,
    parseViewport("1440x900"),
  );
  const page = await context.newPage();
  const result: Record<string, unknown> = { sha: SHA };
  try {
    await page.goto("/business-objects?perspective=business&view=card", {
      waitUntil: "domcontentloaded",
    });
    await waitForShellReady(page);
    await page
      .locator('[data-testid="ont01-card-item-C01BOTH"]')
      .waitFor({ state: "visible", timeout: 20_000 });

    // 真实断开隔离后端（进程级 SIGTERM）
    process.kill(pid, "SIGTERM");
    await waitForBackend(true, 20_000);
    await page.reload({ waitUntil: "domcontentloaded" });
    const alert = page.locator(".ant-alert-error").first();
    await alert.waitFor({ state: "visible", timeout: 30_000 });
    await page.waitForTimeout(1_500);
    const failFile = resolve(SHOTS_DIR, `C01_failure_${PHASE}_${SHA}.png`);
    mkdirSync(dirname(failFile), { recursive: true });
    await takeStableScreenshot(page, failFile);
    result.failureScreenshot = failFile;
    result.toastCount = await page.locator(".ant-message-notice").count();
    result.failureUrl = page.url();

    // 真实重启隔离后端
    const child = spawn("bash", ["-lc", restartCmd], {
      env: process.env,
      detached: true,
      stdio: "ignore",
    });
    child.unref();
    await waitForBackend(false, 90_000);

    // 真实点击「重试」（antd 对两字按钮插空格）
    const retryButton = page.getByRole("button", { name: /重\s*试/ }).first();
    await retryButton.waitFor({ state: "visible", timeout: 20_000 });
    await retryButton.click();
    await page
      .locator('[data-testid="ont01-card-item-C01BOTH"]')
      .waitFor({ state: "visible", timeout: 30_000 });
    await waitForPageStable(page);
    const recoveredFile = resolve(SHOTS_DIR, `C01_retry_recovered_${PHASE}_${SHA}.png`);
    await takeStableScreenshot(page, recoveredFile);
    result.recoveredScreenshot = recoveredFile;
    result.recoveredUrl = page.url();
    result.status = "captured";
  } catch (error: unknown) {
    result.status = "failed";
    result.error = error instanceof Error ? error.message : String(error);
    throw error;
  } finally {
    mkdirSync(dirname(RUN_FILE), { recursive: true });
    writeFileSync(RUN_FILE, JSON.stringify(result, null, 2), "utf8");
    await context.close();
  }
});
