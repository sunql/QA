/**
 * UI-06 · 真实截图与逐页对照验收（真实运行，禁用 mock）。
 *
 * 与 nav-centers.spec.ts 的区别：
 * - 不拦截 /api/v1（禁止 page.route / navCentersMock / 静态 HTML / 替换样式）；
 * - 用 Playwright 实际浏览器 + 环境变量提供的已授权测试身份登录真实隔离后端；
 * - 启动前校验 /api/v1/menu-config/navigation 返回 200 且中心/授权叶非空；
 * - 按 docs/nav/ui/coverage.json 遍历 76 行：
 *   · 开放行：按视口（D 两档 / F 五档，390 用触屏上下文）截真实首屏 PNG，
 *     长页另存 fullPage；校验非登录页、非旧壳、非空树、非骨架屏；
 *   · 隐藏行：不放开权限，只验证授权导航响应不含该叶码并写入不可见证据；
 *   · 补充状态行：V69–V76 按各自前提操作，缺条件记 BLOCKED（不算 N/A）。
 * - 每行结果写入 docs/nav/ui/run-<phase>.json（不记录账号口令）。
 *
 * 必填环境变量：
 *   NAV_UI_USERNAME / NAV_UI_PASSWORD  已授权真实测试身份
 *   NAV_UI_SHA                         候选短 SHA（文件名与报告用）
 *   NAV_UI_BASE_URL                    真实前端地址（默认 http://localhost:5180）
 * 可选：
 *   NAV_UI_PHASE=before|after（默认 before）
 *   NAV_UI_ONLY=V01,V31（仅跑指定行）
 *   NAV_UI_CHAT_PROMPT / NAV_UI_DOCUMENT_KEY / NAV_UI_OBJECT_CODE
 *
 * 运行：
 *   cd frontend
 *   NAV_UI_BASE_URL=http://localhost:5180 \
 *   NAV_UI_USERNAME=... NAV_UI_PASSWORD=... NAV_UI_SHA=f15ac59c \
 *   npx playwright test -c e2e/nav-ui-real.playwright.config.ts --workers=1 --reporter=list
 */
import { test } from "@playwright/test";
import { relative } from "node:path";

import {
  UI_DIR,
  authorizedCenterCodes,
  authorizedLeafCodes,
  blockedError,
  createViewportContext,
  fetchNavigationViaPage,
  initRunReport,
  loadCoverage,
  loginRealAndCaptureNav,
  missingRealEnv,
  parseViewport,
  readRunEnv,
  recordRow,
  shotAbsolutePath,
  shotRelativePath,
  takeFullPageIfTall,
  takeStableScreenshot,
  waitForPageStable,
  waitForShellReady,
  type CoverageRow,
  type RunEnv,
  type RunReport,
  type RunRowResult,
  type RunViewportResult,
} from "./support/navUiReal";

const ENV: RunEnv = readRunEnv();
const COVERAGE = loadCoverage();
const SELECTED_ROWS = COVERAGE.rows.filter(
  (row) => ENV.only.length === 0 || ENV.only.includes(row.id),
);

let storageState: Awaited<ReturnType<typeof loginRealAndCaptureNav>>["storageState"];
let navConfig: Awaited<ReturnType<typeof loginRealAndCaptureNav>>["nav"];
let report: RunReport;
let leafCodes = new Set<string>();
let resolvedObjectCode: string | null = null;

test.beforeAll(async ({ browser }) => {
  const missing = missingRealEnv(ENV);
  if (missing.length > 0) {
    throw blockedError(
      `缺少真实环境变量：${missing.join(", ")}（未部署/无账号/接口异常均记 BLOCKED，不能算 N/A）`,
    );
  }
  const login = await loginRealAndCaptureNav(browser, ENV);
  storageState = login.storageState;
  navConfig = login.nav;
  leafCodes = authorizedLeafCodes(navConfig);
  report = initRunReport(ENV, login.navApiStatus, navConfig);
});

function isHiddenRow(row: CoverageRow): boolean {
  return row.condition.includes("隐藏");
}

function currentNavSnapshot(): {
  centers: string[];
  leafCount: number;
  navApiStatus: number;
} {
  return {
    centers: authorizedCenterCodes(navConfig),
    leafCount: leafCodes.size,
    navApiStatus: report.navApiStatus ?? 0,
  };
}

async function fetchJsonViaPage(
  page: import("@playwright/test").Page,
  path: string,
): Promise<{ status: number; body: unknown }> {
  const result = await page.evaluate(async (apiPath: string) => {
    let token: string | null = null;
    try {
      const raw = window.localStorage.getItem("qa-system-auth");
      if (raw) {
        const parsed = JSON.parse(raw) as { state?: { token?: string | null } };
        token = parsed.state?.token ?? null;
      }
    } catch {
      token = null;
    }
    const headers: Record<string, string> = {};
    if (token) headers.Authorization = `Bearer ${token}`;
    const resp = await fetch(apiPath, { headers });
    let body: unknown = null;
    try {
      body = await resp.json();
    } catch {
      body = null;
    }
    return { status: resp.status, body };
  }, path);
  return { status: result.status, body: result.body };
}

async function resolveObjectCode(
  page: import("@playwright/test").Page,
): Promise<string | null> {
  if (ENV.objectCode) return ENV.objectCode;
  if (resolvedObjectCode) return resolvedObjectCode;
  const res = await fetchJsonViaPage(page, "/api/v1/business-objects");
  if (res.status !== 200 || !Array.isArray(res.body) || res.body.length === 0) {
    return null;
  }
  const first = res.body[0] as { code?: unknown };
  if (typeof first.code === "string" && first.code.length > 0) {
    resolvedObjectCode = first.code;
    return resolvedObjectCode;
  }
  return null;
}

async function waitForChatAnswer(page: import("@playwright/test").Page): Promise<boolean> {
  try {
    await page.waitForFunction(
      () =>
        !document.querySelector(".ant-spin-spinning") &&
        !document.querySelector('[data-testid="center-loading"]'),
      undefined,
      { timeout: 90_000 },
    );
    await page.waitForTimeout(500);
    const text = await page.locator("body").innerText();
    return text.includes("引用") || text.includes("来源");
  } catch {
    return false;
  }
}

async function handleStateInteraction(
  row: CoverageRow,
  page: import("@playwright/test").Page,
): Promise<string | undefined> {
  switch (row.id) {
    case "V70":
      return undefined;
    case "V72": {
      const grant = page
        .getByRole("button", { name: /^(菜单授权|查看权限)$/ })
        .first();
      if ((await grant.count()) === 0) {
        return "角色列表无授权/查看权限按钮（无角色行或页面未就绪）";
      }
      await grant.click();
      await page.locator(".ant-modal-content").first().waitFor({
        state: "visible",
        timeout: 10_000,
      });
      return undefined;
    }
    case "V73": {
      const objectCode = await resolveObjectCode(page);
      if (!objectCode) {
        return "无真实测试业务对象（NAV_UI_OBJECT_CODE 未提供且业务对象列表为空）";
      }
      await page.goto(`/business-objects/${encodeURIComponent(objectCode)}`, {
        waitUntil: "domcontentloaded",
      });
      await waitForShellReady(page);
      await waitForPageStable(page);
      return undefined;
    }
    case "V74":
      return undefined;
    case "V75": {
      if (!ENV.documentKey) {
        return "无已授权测试文档（NAV_UI_DOCUMENT_KEY 未提供），无法进入预览页";
      }
      await page.goto(
        `${ENV.previewPath}?documentKey=${encodeURIComponent(ENV.documentKey)}`,
        { waitUntil: "domcontentloaded" },
      );
      await waitForShellReady(page);
      await waitForPageStable(page);
      return undefined;
    }
    case "V76": {
      const designer = page.getByRole("button", { name: /进入设计器/ }).first();
      if ((await designer.count()) === 0) {
        return "应用列表为空，无已创建应用可进入设计器打开态";
      }
      await designer.click();
      const designerRoot = page.locator('[data-testid="ai-app-designer"]');
      await designerRoot.waitFor({ state: "visible", timeout: 15_000 });
      await designerRoot.scrollIntoViewIfNeeded();
      return undefined;
    }
    case "V71": {
      if (!ENV.chatPrompt) {
        return "未提供真实模型/获准问题（NAV_UI_CHAT_PROMPT），无法截取已返回答案及引用区";
      }
      const textarea = page.locator("textarea").first();
      if ((await textarea.count()) === 0) return "聊天输入框未渲染";
      await textarea.fill(ENV.chatPrompt);
      await textarea.press("Enter");
      const answered = await waitForChatAnswer(page);
      return answered ? undefined : "等待真实答案与引用超时（模型不可用或未返回引用）";
    }
    default:
      return undefined;
  }
}

async function captureViewport(
  browser: import("@playwright/test").Browser,
  row: CoverageRow,
  viewportLabel: string,
): Promise<RunViewportResult> {
  const viewport = parseViewport(viewportLabel);
  const context = await createViewportContext(
    browser,
    ENV,
    storageState,
    viewport,
  );
  const page = await context.newPage();
  const result: RunViewportResult = {
    viewport: viewportLabel,
    status: "failed",
  };
  try {
    if (row.id === "V73") {
      // 先落到业务对象列表页，再在同源真实上下文中解析真实测试对象 code。
      await page.goto("/business-objects", { waitUntil: "domcontentloaded" });
      await waitForShellReady(page);
      await waitForPageStable(page);
    } else {
      await page.goto(row.path, { waitUntil: "domcontentloaded" });
      await waitForShellReady(page);
      await waitForPageStable(page);
    }
    const blockedReason = await handleStateInteraction(row, page);
    if (blockedReason) {
      result.status = "blocked";
      result.blockedReason = blockedReason;
      result.finalUrl = page.url();
      return result;
    }
    await waitForShellReady(page);
    await waitForPageStable(page);

    const finalUrl = page.url();
    result.finalUrl = finalUrl;
    if (new URL(finalUrl).pathname.startsWith("/login")) {
      throw new Error("页面落在登录页（登录态丢失）");
    }
    if ((await page.locator('[data-testid="center-empty"]').count()) > 0) {
      throw new Error("页面显示空树/空授权（center-empty）");
    }
    if ((await page.locator('[data-testid="center-workspace"]').count()) === 0) {
      throw new Error("未检测到七中心外壳（可能落入 404 旧壳）");
    }
    const navCheck = await fetchNavigationViaPage(page);
    result.navApiStatus = navCheck.status;
    if (navCheck.status !== 200) {
      throw new Error(`导航接口状态 ${navCheck.status}（期望 200）`);
    }
    const body = navCheck.body;
    if (body) {
      const codes = authorizedLeafCodes(body);
      if (row.code.startsWith("item.")) {
        result.leafCodePresent = codes.has(row.code);
        if (!result.leafCodePresent) {
          throw blockedError(
            `授权导航不含叶码 ${row.code}（条件：${row.condition}）`,
          );
        }
      }
    }

    const rel = shotRelativePath(row, viewportLabel, ENV.phase, ENV.sha, false);
    const abs = shotAbsolutePath(rel);
    await takeStableScreenshot(page, abs);
    result.screenshot = relative(UI_DIR, abs);
    const fullAbs = shotAbsolutePath(
      shotRelativePath(row, viewportLabel, ENV.phase, ENV.sha, true),
    );
    const tookFull = await takeFullPageIfTall(page, fullAbs);
    if (tookFull) {
      result.fullPageScreenshot = relative(UI_DIR, fullAbs);
    }
    result.status = "captured";
    result.capturedAt = new Date().toISOString();
    return result;
  } catch (err: unknown) {
    const message = err instanceof Error ? err.message : String(err);
    if (message.startsWith("BLOCKED:")) {
      result.status = "blocked";
      result.blockedReason = message;
    } else {
      result.status = "failed";
      result.error = message;
    }
    return result;
  } finally {
    await context.close();
  }
}

async function runRow(
  browser: import("@playwright/test").Browser,
  row: CoverageRow,
): Promise<RunRowResult> {
  if (isHiddenRow(row)) {
    const present = row.code.startsWith("item.") ? leafCodes.has(row.code) : false;
    const snapshot = currentNavSnapshot();
    const entry: RunRowResult = {
      id: row.id,
      status: present ? "failed" : "hidden-verified",
      reason: present
        ? `隐藏项 ${row.code} 出现在已授权导航中`
        : "授权导航响应不含该隐藏叶码（未放开权限）",
      hiddenEvidence: {
        leafCode: row.code.startsWith("item.") ? row.code : null,
        leafCodePresentInNav: present,
        navApiStatus: snapshot.navApiStatus,
        authorizedLeafCount: snapshot.leafCount,
      },
      viewports: [],
    };
    recordRow(report, entry);
    return entry;
  }

  if (row.code.startsWith("item.") && !leafCodes.has(row.code)) {
    const entry: RunRowResult = {
      id: row.id,
      status: "blocked",
      reason: `授权导航不含叶码 ${row.code}（条件：${row.condition}）`,
      viewports: [],
    };
    recordRow(report, entry);
    return entry;
  }

  const viewportResults: RunViewportResult[] = [];
  for (const viewportLabel of row.viewports) {
    const viewportResult = await captureViewport(browser, row, viewportLabel);
    viewportResults.push(viewportResult);
    if (viewportResult.status === "blocked") break;
  }
  const anyBlocked = viewportResults.some((item) => item.status === "blocked");
  const anyFailed = viewportResults.some((item) => item.status === "failed");
  const status: RunRowResult["status"] = anyBlocked
    ? "blocked"
    : anyFailed
      ? "failed"
      : "captured";
  const entry: RunRowResult = {
    id: row.id,
    status,
    reason:
      anyBlocked
        ? viewportResults.find((item) => item.status === "blocked")?.blockedReason
        : anyFailed
          ? viewportResults.find((item) => item.status === "failed")?.error
          : undefined,
    viewports: viewportResults,
  };
  recordRow(report, entry);
  return entry;
}

for (const row of SELECTED_ROWS) {
  const title = `${row.id} ${row.center} · ${row.name}（${row.path}｜${row.tier} 档）`;
  test(title, async ({ browser }) => {
    const entry = await runRow(browser, row);
    if (entry.status === "captured") return;
    if (entry.status === "hidden-verified") return;
    const detail = entry.reason ?? "未知原因";
    if (entry.status === "blocked") {
      throw blockedError(`${row.id} 未采集：${detail}`);
    }
    throw new Error(`${row.id} 采集失败：${detail}`);
  });
}

test("UI-06 采集汇总（run report 与矩阵分母核对）", async ({}, testInfo) => {
  const expected = SELECTED_ROWS.map((row) => row.id);
  const missing = expected.filter((id) => !report.rows[id]);
  const counts = { captured: 0, blocked: 0, failed: 0, "hidden-verified": 0 };
  let shotCount = 0;
  let fullPageCount = 0;
  for (const id of expected) {
    const entry = report.rows[id];
    if (!entry) continue;
    counts[entry.status] += 1;
    for (const vp of entry.viewports) {
      if (vp.screenshot) shotCount += 1;
      if (vp.fullPageScreenshot) fullPageCount += 1;
    }
  }
  testInfo.annotations.push({
    type: "ui06-summary",
    description: JSON.stringify({ phase: ENV.phase, sha: ENV.sha, ...counts, shotCount, fullPageCount }),
  });
  if (missing.length > 0) {
    throw new Error(`run report 缺少行：${missing.join(", ")}`);
  }
});

