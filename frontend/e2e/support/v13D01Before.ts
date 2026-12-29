/**
 * UI-V15 · V1.3「V31 实拍」的共享脚手架（非 spec，不被 vitest 收集）。
 *
 * 纪律：只访问真实前端与真实后端，禁止 page.route / mock / 静态 HTML / 替换样式；
 * 截图命名与运行记录路径均可由环境变量重定向（不覆盖既有批次证据）。
 *
 * 阶段参数化（向后兼容，UI-V15-A 改前行为**逐字不变**）：
 * - `NAV_UI_SHOT_TOKEN`（默认 `before`）⇒ 文件名里的 `_before_` / `_after_` 段；
 * - `NAV_UI_PHASE`（默认 `before`）⇒ 运行记录里的 `phase`；
 * - `NAV_UI_SHOTS_DIR` / `NAV_UI_RUN_FILE` ⇒ 落盘位置（改前批次用默认值即可）。
 * UI-V15-B 改后实拍通过这些变量复用**同一套采集与实测口径**，不新增第二份实现。
 */
import { test } from "@playwright/test";
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { spawn } from "node:child_process";
import type { Browser, BrowserContext, Page } from "@playwright/test";

import {
  UI_DIR,
  authorizedLeafCodes,
  createViewportContext,
  fetchNavigationViaPage,
  loginRealAndCaptureNav,
  parseViewport,
  takeFullPageIfTall,
  takeStableScreenshot,
  waitForPageStable,
  waitForShellReady,
  type RunEnv,
} from "./navUiReal";
import { measure, measureCardsByCode } from "./v13D01Measure";

export const SHA = process.env.NAV_UI_SHA ?? "nosha";

/** Playwright storageState 的解析后类型（storageState() 是方法，不是值）。 */
export type StorageState = Awaited<ReturnType<BrowserContext["storageState"]>>;
export type LoginSession = Awaited<ReturnType<typeof loginRealAndCaptureNav>>;
export const STEP = process.env.NAV_UI_D01_STEP ?? "main";

/** 阶段段的合法取值（文件名片段 ⇒ 落盘目录 ⇒ 运行记录名，三者同源）。 */
const SHOT_TOKEN_PATTERN = /^[a-z0-9][a-z0-9_-]*$/;

/**
 * 文件名里的阶段段（`V31_<场景>_<视口>_<token>_<sha>.png`）。
 *
 * ⚠️ 白名单校验：该片段会拼进**落盘路径** ⇒ 非法字符（含 `../`、绝对路径分隔符）
 *    一律回落默认值，避免把截图写到 `docs/nav/ui/` 之外。
 */
export const SHOT_TOKEN: string = (() => {
  const raw = (process.env.NAV_UI_SHOT_TOKEN ?? "before").trim();
  return SHOT_TOKEN_PATTERN.test(raw) ? raw : "before";
})();

/**
 * 运行记录里的阶段字段（**与 SHOT_TOKEN 同源**：单一事实源）。
 *
 * ⚠️ 阶段与阶段段必须一致：两者分离时，「改后」批次可能写进「改前」批次的
 *    运行记录文件并整体覆盖已提交的基线 ⇒ 此处直接拒绝采集。
 */
export const PHASE: "before" | "after" = SHOT_TOKEN === "after" ? "after" : "before";

const REQUESTED_PHASE = process.env.NAV_UI_PHASE?.trim();
if (REQUESTED_PHASE && REQUESTED_PHASE !== PHASE) {
  throw new Error(
    `NAV_UI_PHASE=${REQUESTED_PHASE} 与 NAV_UI_SHOT_TOKEN=${SHOT_TOKEN} 指向不同阶段，拒绝采集` +
      `（改后批次须同时设 NAV_UI_SHOT_TOKEN=after 与 NAV_UI_PHASE=after）`,
  );
}

export const SHOTS_DIR = (
  process.env.NAV_UI_SHOTS_DIR ?? `shots/v13-${SHOT_TOKEN}`
).replace(/\/+$/, "");
export const RUN_FILE = resolve(
  UI_DIR,
  process.env.NAV_UI_RUN_FILE ?? `run-v13-${SHOT_TOKEN}.json`,
);
/** 实测模块（独立文件；此处转出以保持既有 import 路径可用）。 */
export { measure, measureCardsByCode };

export const V31_PATH = "/business-objects";
export const V31_LEAF = "item.businessObjects";

/** 五档基线视口 + 与原型同尺寸的对照视口。 */
export const BASE_VIEWPORTS = [
  "1440x900",
  "1920x1080",
  "1280x800",
  "1024x768",
  "390x844",
  "883x912",
];

export interface ShotResult {
  viewport: string;
  status: "captured" | "blocked" | "failed";
  finalUrl?: string;
  navApiStatus?: number;
  leafCodePresent?: boolean;
  screenshot?: string;
  fullPageScreenshot?: string;
  capturedAt?: string;
  blockedReason?: string;
  error?: string;
  metrics?: Record<string, unknown>;
  notes?: string;
}

export interface ScenarioResult extends ShotResult {
  scenario: string;
}

interface RunFileShape {
  schema: string;
  phase: string;
  sha: string;
  baseUrl: string;
  startedAt: string;
  updatedAt: string;
  navApiStatus: number | null;
  authorizedCenters: string[];
  authorizedLeafCount: number;
  rows: Record<
    string,
    {
      id: string;
      status: string;
      reason?: string;
      viewports: ShotResult[];
      scenarios?: ScenarioResult[];
      metrics?: Record<string, unknown>;
    }
  >;
}

function readRunFile(): RunFileShape | null {
  if (!existsSync(RUN_FILE)) return null;
  return JSON.parse(readFileSync(RUN_FILE, "utf8")) as RunFileShape;
}

export function mergeByKey<T>(
  existing: T[] | undefined,
  incoming: T[],
  keyOf: (item: T) => string,
): T[] {
  const merged = new Map<string, T>();
  for (const item of existing ?? []) merged.set(keyOf(item), item);
  for (const item of incoming) merged.set(keyOf(item), item);
  return [...merged.values()];
}

/** 写回运行记录：按 viewport / scenario 键合并，保留其它步已采的条目。 */
export function persist(
  row: {
    viewports: ShotResult[];
    scenarios: ScenarioResult[];
    metrics: Record<string, unknown>;
  },
  nav: {
    navApiStatus: number;
    centers: string[];
    leafCount: number;
  },
): void {
  const current = readRunFile();
  // ⛔ 阶段守卫：已存在的运行记录若属于**另一个阶段**（例如「改前」基线
  //    `run-v13-before.json`），一律拒绝写入 ⇒ 一次误设的环境变量不会毁掉
  //    已提交的证据基线（任务书：不得覆盖旧证据）。
  if (current && current.phase !== PHASE) {
    throw new Error(
      `运行记录 ${RUN_FILE} 属于阶段 ${current.phase}，当前批次阶段为 ${PHASE}：` +
        `拒绝写入（请改用 NAV_UI_RUN_FILE 指向本阶段自己的记录文件）`,
    );
  }
  const base: RunFileShape =
    current && current.sha === SHA
      ? current
      : {
          schema: "nav-ui-run/v1",
          phase: PHASE,
          sha: SHA,
          baseUrl: process.env.NAV_UI_BASE_URL ?? "",
          startedAt: new Date().toISOString(),
          updatedAt: new Date().toISOString(),
          navApiStatus: null,
          authorizedCenters: [],
          authorizedLeafCount: 0,
          rows: {},
        };
  const previous = base.rows.V31;
  base.rows.V31 = {
    id: "V31",
    status: previous?.status ?? "captured",
    reason: previous?.reason,
    viewports: mergeByKey(previous?.viewports, row.viewports, (item) => item.viewport),
    scenarios: mergeByKey(previous?.scenarios, row.scenarios, (item) => item.scenario),
    ...(Object.keys(row.metrics).length > 0
      ? { metrics: { ...(previous?.metrics ?? {}), ...row.metrics } }
      : {}),
  };
  base.updatedAt = new Date().toISOString();
  base.navApiStatus = nav.navApiStatus;
  base.authorizedCenters = nav.centers;
  base.authorizedLeafCount = nav.leafCount;
  mkdirSync(resolve(UI_DIR, SHOTS_DIR), { recursive: true });
  writeFileSync(RUN_FILE, `${JSON.stringify(base, null, 2)}\n`, "utf8");
}

/** 截图落盘（相对 docs/nav/ui）。 */
export function shotPath(label: string, viewport: string, full = false): string {
  return `${SHOTS_DIR}/V31_${label}_${viewport}_${SHOT_TOKEN}_${SHA}${full ? "_full" : ""}.png`;
}


/** 打开页面并等到稳定（真实首屏）。 */
export async function openBusinessObjects(page: Page): Promise<void> {
  await page.goto(V31_PATH, { waitUntil: "domcontentloaded" });
  await waitForShellReady(page);
  await waitForPageStable(page);
}

/** 单视口拍摄（含计算样式实测）。 */
export async function capture(
  browser: Browser,
  storageState: StorageState,
  env: RunEnv,
  label: string,
  viewportLabel: string,
  notes?: string,
): Promise<ShotResult> {
  const viewport = parseViewport(viewportLabel);
  const context = await createViewportContext(browser, env, storageState, viewport);
  const page = await context.newPage();
  const result: ShotResult = { viewport: viewportLabel, status: "failed" };
  try {
    await openBusinessObjects(page);
    const navCheck = await fetchNavigationViaPage(page);
    result.navApiStatus = navCheck.status;
    if (navCheck.body) {
      result.leafCodePresent = authorizedLeafCodes(navCheck.body).has(V31_LEAF);
    }
    if (result.leafCodePresent === false) {
      result.status = "blocked";
      result.blockedReason = `授权导航不含叶码 ${V31_LEAF}`;
      result.finalUrl = page.url();
      return result;
    }
    result.finalUrl = page.url();
    const abs = resolve(UI_DIR, shotPath(label, viewportLabel));
    mkdirSync(resolve(abs, ".."), { recursive: true });
    await takeStableScreenshot(page, abs);
    result.screenshot = shotPath(label, viewportLabel);
    const fullAbs = resolve(UI_DIR, shotPath(label, viewportLabel, true));
    if (await takeFullPageIfTall(page, fullAbs)) {
      result.fullPageScreenshot = shotPath(label, viewportLabel, true);
    }
    result.metrics = await measure(page);
    result.status = "captured";
    result.capturedAt = new Date().toISOString();
    if (notes) result.notes = notes;
    return result;
  } catch (error: unknown) {
    const message = error instanceof Error ? error.message : String(error);
    if (message.startsWith("BLOCKED:")) {
      result.status = "blocked";
      result.blockedReason = message;
    } else {
      result.status = "failed";
      result.error = message;
    }
    result.finalUrl = page.url();
    return result;
  } finally {
    await context.close();
  }
}

/** 在已打开的页面上做一次动作并补拍（动作后重新稳定）。 */
export async function captureAfter(
  page: Page,
  label: string,
  viewportLabel: string,
  action: () => Promise<string | void>,
  notes?: string,
): Promise<ShotResult> {
  const result: ShotResult = { viewport: viewportLabel, status: "failed" };
  try {
    const dynamicNote = await action();
    await waitForPageStable(page);
    const navCheck = await fetchNavigationViaPage(page);
    result.navApiStatus = navCheck.status;
    result.leafCodePresent = navCheck.body
      ? authorizedLeafCodes(navCheck.body).has(V31_LEAF)
      : undefined;
    result.finalUrl = page.url();
    const abs = resolve(UI_DIR, shotPath(label, viewportLabel));
    mkdirSync(resolve(abs, ".."), { recursive: true });
    await takeStableScreenshot(page, abs);
    result.screenshot = shotPath(label, viewportLabel);
    result.metrics = await measure(page);
    result.status = "captured";
    result.capturedAt = new Date().toISOString();
    const finalNote = dynamicNote ?? notes;
    if (finalNote) result.notes = finalNote;
    return result;
  } catch (error: unknown) {
    const message = error instanceof Error ? error.message : String(error);
    if (message.startsWith("BLOCKED:")) {
      result.status = "blocked";
      result.blockedReason = message;
    } else {
      result.status = "failed";
      result.error = message;
    }
    result.finalUrl = page.url();
    return result;
  }
}

export async function login(
  browser: Browser,
  username: string,
  password: string,
): Promise<{
  storageState: StorageState;
  nav: LoginSession["nav"];
  navApiStatus: number;
}> {
  const env: RunEnv = {
    baseUrl: (process.env.NAV_UI_BASE_URL ?? "http://localhost:5180").replace(
      /\/$/,
      "",
    ),
    username,
    password,
    phase: PHASE,
    sha: SHA,
    only: ["V31"],
    shotsDir: resolve(UI_DIR, SHOTS_DIR),
    chatPrompt: "",
    documentKey: "",
    objectCode: "",
    previewPath: "/preview",
  };
  return loginRealAndCaptureNav(browser, env);
}

test.describe.configure({ mode: "serial" });

export async function loginEnv(): Promise<RunEnv> {
  return {
    baseUrl: (process.env.NAV_UI_BASE_URL ?? "http://localhost:5180").replace(
      /\/$/,
      "",
    ),
    username: process.env.NAV_UI_USERNAME ?? "",
    password: process.env.NAV_UI_PASSWORD ?? "",
    phase: PHASE,
    sha: SHA,
    only: ["V31"],
    shotsDir: resolve(UI_DIR, SHOTS_DIR),
    chatPrompt: "",
    documentKey: "",
    objectCode: "",
    previewPath: "/preview",
  };
}

/** 真实断开后端 → 失败态 → 重启后端 → 真实点「重试」恢复。 */
export async function captureFailureAndRetry(
  browser: Browser,
  session: LoginSession,
  env: RunEnv,
): Promise<ScenarioResult[]> {
  const pid = Number(process.env.NAV_UI_BACKEND_PID ?? "");
  const restartCmd = process.env.NAV_UI_BACKEND_CMD ?? "";
  const restartCwd = process.env.NAV_UI_BACKEND_CWD ?? "";
  if (!pid || !restartCmd) {
    return [
      {
        scenario: "failure_retry",
        viewport: "1440x900",
        status: "blocked",
        blockedReason:
          "缺少 NAV_UI_BACKEND_PID / NAV_UI_BACKEND_CMD：无法在采集进程内真实断开后端",
        finalUrl: "",
      },
    ];
  }

  const context = await createViewportContext(
    browser,
    env,
    session.storageState,
    parseViewport("1440x900"),
  );
  const page = await context.newPage();
  const results: ScenarioResult[] = [];
  try {
    await openBusinessObjects(page);
    // 真实断开后端（进程级 SIGTERM，不是 mock / 不是改 DOM）。
    process.kill(pid, "SIGTERM");
    await waitForBackendDown();
    await page.reload({ waitUntil: "domcontentloaded" });
    const alert = page.locator(".ant-alert-error").first();
    await alert.waitFor({ state: "visible", timeout: 30_000 });
    const failureShot = await captureAfter(
      page,
      "retry",
      "1440x900",
      async () => {
        await alert.waitFor({ state: "visible" });
      },
      "后端真实断开后重载 ⇒ 导航加载失败（带「重试」按钮的真实错误态）",
    );
    // ⚠️ DEV-16 的判定点依赖「失败态确实有全局错误提示」：antd message 会自动消失
    //    ⇒ 若实测到 0 条，说明截图时机偏晚或提示未弹 ⇒ **必须显式失败**，
    //    否则「没看到 toast」会被误读成「已修复（不再堆叠）」。
    const failureToasts = (failureShot.metrics?.toasts ?? {}) as {
      count?: number;
      texts?: string[];
    };
    if ((failureToasts.count ?? 0) < 1) {
      throw new Error(
        `失败态未观测到全局错误提示（toasts.count=${failureToasts.count ?? "null"}）：` +
          "截图时机或提示行为异常，拒绝产出「无遮挡」的假绿判定",
      );
    }
    results.push({ scenario: "failure_retry", ...failureShot });

    // 重启后端并真实点击「重试」恢复。
    const child = spawn(restartCmd, {
      shell: true,
      cwd: restartCwd || undefined,
      env: process.env,
      detached: true,
      stdio: "ignore",
    });
    child.unref();
    await waitForBackendUp();
    results.push({
      scenario: "failure_retry_recovered",
      ...(await captureAfter(
        page,
        "retry_recovered",
        "1440x900",
        async () => {
          // ⚠️ antd 对两个汉字的按钮会插入间距（"重 试"）⇒ 匹配要容忍空格。
          const retryButton = page
            .getByRole("button", { name: /重\s*试/ })
            .first();
          if ((await retryButton.count()) > 0) {
            await retryButton.click({ timeout: 15_000 });
            await waitForShellReady(page);
            await page.waitForTimeout(1500);
            return "后端恢复后点击真实「重试」按钮 ⇒ 页面恢复";
          }
          await page.waitForTimeout(1500);
          return "后端恢复后错误态已自行消失（重试按钮不再存在）⇒ 记录自动恢复后的首屏";
        },
        "后端恢复后的首屏（重试按钮存在则真实点击）",
      )),
    });
    return results;
  } finally {
    await context.close();
  }
}

/** 后端探活地址（默认与隔离环境一致：127.0.0.1:18010）。 */
const BACKEND_HEALTH_URL =
  process.env.NAV_UI_BACKEND_HEALTH_URL ?? "http://127.0.0.1:18010/api/v1/health";

async function waitForBackendDown(): Promise<void> {
  const deadline = Date.now() + 20_000;
  while (Date.now() < deadline) {
    try {
      const response = await fetch(BACKEND_HEALTH_URL);
      if (!response.ok) return;
    } catch {
      return;
    }
    await new Promise((resolve) => setTimeout(resolve, 300));
  }
  throw new Error("后端未在 20s 内停止响应");
}

async function waitForBackendUp(): Promise<void> {
  const deadline = Date.now() + 90_000;
  while (Date.now() < deadline) {
    try {
      const response = await fetch(BACKEND_HEALTH_URL);
      if (response.ok) return;
    } catch {
      /* 尚未就绪，继续等 */
    }
    await new Promise((resolve) => setTimeout(resolve, 500));
  }
  throw new Error("后端未在 90s 内恢复");
}
