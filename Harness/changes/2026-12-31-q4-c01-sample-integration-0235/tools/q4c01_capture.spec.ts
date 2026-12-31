/**
 * Q4-C01 · 样板集成补验与 0235 回归（真实浏览器 + 真实后端，禁止 mock）。
 *
 * 目标栈：vite dev 5191 → uvicorn 127.0.0.1:8041 → 5434/qa_metadata_test_q4c01（alembic 0235）。
 * 截图落 `docs/nav/ui/shots/q4-c01-0235/`（新目录，不改写任何既有截图）。
 * 读数 / 请求轨迹落 `Harness/changes/2026-12-31-q4-c01-sample-integration-0235/evidence/`。
 */
import { execFileSync, spawn } from "node:child_process";
import fs from "node:fs";
import path from "node:path";

import { test, expect, type APIRequestContext, type Browser, type BrowserContext, type Page } from "@playwright/test";

type StorageState = Awaited<ReturnType<BrowserContext["storageState"]>>;

const BASE = process.env.Q4C01_BASE_URL ?? "http://127.0.0.1:5191";
const API = process.env.Q4C01_API_URL ?? "http://127.0.0.1:8041/api/v1";
const SHOTS = process.env.Q4C01_SHOTS_DIR ?? "";
const EVID = process.env.Q4C01_EVIDENCE_DIR ?? "";
const PASSWORD = process.env.Q4C01_PASSWORD ?? "";
const REPO_ROOT = process.env.Q4C01_REPO_ROOT ?? "";
const BACKEND_PID = Number(process.env.Q4C01_BACKEND_PID ?? "");
const BACKEND_CMD = process.env.Q4C01_BACKEND_CMD ?? "";
const BACKEND_CWD = process.env.Q4C01_BACKEND_CWD ?? "";
const HEALTH_URL = process.env.Q4C01_BACKEND_HEALTH_URL ?? "http://127.0.0.1:8041/api/v1/health";

const ADMIN = "q4c01_admin";
const USER = "q4c01_user";
const NOAUTH = "q4c01_noauth";

interface NetEntry {
  tag: string;
  method: string;
  path: string;
  status: number;
}

const netLog: NetEntry[] = [];
const findings: Record<string, unknown> = {};
const measurements: Record<string, unknown> = { shots: {} };

test.describe.configure({ mode: "serial" });

if (!PASSWORD || !SHOTS || !EVID) {
  throw new Error("缺少 Q4C01_PASSWORD / Q4C01_SHOTS_DIR / Q4C01_EVIDENCE_DIR");
}

function saveEvidence(name: string, data: unknown): void {
  fs.mkdirSync(EVID, { recursive: true });
  fs.writeFileSync(path.join(EVID, name), `${JSON.stringify(data, null, 2)}\n`, "utf8");
}

function attachNet(page: Page, tag: string): void {
  page.on("response", (res) => {
    const url = res.url();
    if (!url.includes("/api/v1/")) return;
    try {
      const u = new URL(url);
      netLog.push({ tag, method: res.request().method(), path: u.pathname + u.search, status: res.status() });
    } catch {
      /* ignore */
    }
  });
}

async function shoot(page: Page, name: string, fullPage = false): Promise<string> {
  fs.mkdirSync(SHOTS, { recursive: true });
  const file = `${name}.png`;
  await page.screenshot({ path: path.join(SHOTS, file), fullPage });
  return `shots/q4-c01-0235/${file}`;
}

async function waitShell(page: Page): Promise<void> {
  await page.waitForFunction(() => !document.querySelector('[data-testid="center-loading"]'), undefined, {
    timeout: 25_000,
  });
  await page
    .waitForFunction(() => !document.querySelector(".ant-spin-spinning, .ant-skeleton-active"), undefined, {
      timeout: 20_000,
    })
    .catch(() => undefined);
  await page.waitForTimeout(700);
}

async function uiLogin(browser: Browser, username: string): Promise<StorageState> {
  const context = await browser.newContext({
    baseURL: BASE,
    locale: "zh-CN",
    colorScheme: "light",
    deviceScaleFactor: 1,
    viewport: { width: 1440, height: 900 },
  });
  try {
    const page = await context.newPage();
    await page.goto("/login", { waitUntil: "domcontentloaded" });
    await page.locator('input[autocomplete="username"]').fill(username);
    await page.locator('input[autocomplete="current-password"]').fill(PASSWORD);
    await page.locator('button[type="submit"]').click();
    await page.waitForURL((u) => !u.pathname.startsWith("/login"), { timeout: 20_000 });
    return await context.storageState();
  } finally {
    await context.close();
  }
}

async function openAs(
  browser: Browser,
  state: StorageState,
  urlPath: string,
  viewport = { width: 1440, height: 900 },
  tag = "page",
): Promise<{ page: Page; close: () => Promise<void> }> {
  const context = await browser.newContext({
    baseURL: BASE,
    storageState: state,
    locale: "zh-CN",
    colorScheme: "light",
    deviceScaleFactor: 1,
    viewport,
  });
  const page = await context.newPage();
  attachNet(page, tag);
  await page.goto(urlPath, { waitUntil: "domcontentloaded" });
  await waitShell(page);
  return { page, close: () => context.close() };
}

async function apiLogin(request: APIRequestContext, username: string): Promise<{ token: string; userId: number }> {
  const res = await request.post(`${API}/auth/login`, { data: { username, password: PASSWORD } });
  expect(res.status()).toBe(200);
  const body = await res.json();
  return { token: body.accessToken, userId: body.user.id };
}

async function apiCall(
  request: APIRequestContext,
  method: string,
  apiPath: string,
  token: string,
  data?: unknown,
): Promise<{ status: number; body: unknown }> {
  const res = await request.fetch(`${API}${apiPath}`, {
    method,
    headers: {
      Authorization: `Bearer ${token}`,
      ...(data !== undefined ? { "Content-Type": "application/json" } : {}),
    },
    data: data === undefined ? undefined : data,
  });
  let body: unknown = null;
  try {
    body = await res.json();
  } catch {
    body = null;
  }
  return { status: res.status(), body };
}


async function waitBusinessData(page: Page): Promise<void> {
  await page
    .waitForFunction(
      () => {
        const total = document.querySelector('[data-testid="ont01-total"]');
        const cards = document.querySelectorAll('[data-testid^="ont01-card-item-"]').length;
        const rows = document.querySelectorAll(".ant-table-tbody tr.ant-table-row").length;
        const groups = document.querySelectorAll('[data-testid="bizobj-groups"]').length;
        const empty = document.querySelector(".ant-empty");
        return Boolean(total) || cards > 0 || rows > 0 || groups > 0 || empty !== null;
      },
      undefined,
      { timeout: 20_000 },
    )
    .catch(() => undefined);
  await page.waitForTimeout(500);
}

async function measureShell(page: Page): Promise<Record<string, unknown>> {
  return page.evaluate(() => {
    const rect = (el: Element | null) => {
      if (!el) return null;
      const r = el.getBoundingClientRect();
      return { x: r.x, y: r.y, left: r.left, top: r.top, width: r.width, height: r.height };
    };
    const style = (el: Element | null) => {
      if (!el) return null;
      const s = getComputedStyle(el as HTMLElement);
      return {
        height: s.height,
        borderBottom: s.borderBottom,
        backgroundColor: s.backgroundColor,
        paddingLeft: s.paddingLeft,
        paddingRight: s.paddingRight,
        fontSize: s.fontSize,
        fontWeight: s.fontWeight,
        color: s.color,
      };
    };
    const topbar = document.querySelector('[data-testid="center-topbar"]');
    const rail = document.querySelector('[data-testid="center-rail"]');
    const secondary = document.querySelector('[data-testid="center-secondary"]');
    const workspace = document.querySelector('[data-testid="center-workspace"]');
    const pageHeader = document.querySelector('[data-testid="page-header"]');
    const titleEl = document.querySelector('[data-testid="center-secondary-title"]');
    const h1 = document.querySelector('[data-testid="page-header"] h1');
    const railButtons = Array.from(document.querySelectorAll("[data-rail-center]")).map((b) => ({
      code: b.getAttribute("data-rail-center"),
      active: b.getAttribute("data-active"),
      ariaCurrent: b.getAttribute("aria-current"),
      label: b.getAttribute("aria-label"),
      rect: rect(b),
    }));
    const activeLeaf = Array.from(document.querySelectorAll("[data-nav-item][aria-current='page']")).map(
      (e) => e.getAttribute("data-nav-item"),
    );
    const navLeaves = Array.from(document.querySelectorAll("[data-nav-item]")).map((e) =>
      e.getAttribute("data-nav-item"),
    );
    const perspectiveButtons = Array.from(
      document.querySelectorAll("[data-testid='perspective-switch'] [data-perspective]"),
    ).map((b) => ({
      perspective: b.getAttribute("data-perspective"),
      active: b.getAttribute("data-active"),
      ariaPressed: b.getAttribute("aria-pressed"),
      text: (b.textContent ?? "").trim(),
    }));
    const perspectiveSwitchers = document.querySelectorAll("[data-testid='perspective-switch']").length;
    const pageSwitchers = document.querySelectorAll("[data-testid='nav05-perspective-switcher']").length;
    return {
      url: location.pathname + location.search,
      viewport: { width: window.innerWidth, height: window.innerHeight },
      topbar: { rect: rect(topbar), style: style(topbar) },
      rail: { rect: rect(rail), style: style(rail) },
      secondary: { rect: rect(secondary), style: style(secondary) },
      workspace: { rect: rect(workspace), style: style(workspace) },
      pageHeader: { rect: rect(pageHeader), style: style(pageHeader) },
      secondaryTitle: titleEl ? (titleEl.textContent ?? "").trim() : null,
      pageTitle: h1 ? (h1.textContent ?? "").trim() : null,
      railButtons,
      activeLeaf,
      navLeaves,
      perspectiveButtons,
      perspectiveSwitchers,
      pageSwitchers,
      centerEmpty: document.querySelector('[data-testid="center-empty"]') !== null,
    };
  });
}

async function measureBusinessObjects(page: Page): Promise<Record<string, unknown>> {
  return page.evaluate(() => {
    const text = (sel: string) => {
      const el = document.querySelector(sel);
      return el ? (el.textContent ?? "").trim() : null;
    };
    const cards = Array.from(document.querySelectorAll('[data-testid^="ont01-card-item-"]')).map((e) =>
      (e.getAttribute("data-testid") ?? "").replace("ont01-card-item-", ""),
    );
    const cardStatus: Record<string, string | null> = {};
    const cardDept: Record<string, string | null> = {};
    const cardUser: Record<string, string | null> = {};
    for (const code of cards) {
      cardStatus[code] = text(`[data-testid="ont01-card-status-${code}"]`);
      cardDept[code] = text(`[data-testid="ont01-card-department-${code}"]`);
      cardUser[code] = text(`[data-testid="ont01-card-user-${code}"]`);
    }
    const headers = Array.from(document.querySelectorAll(".ant-table-thead th")).map((th) =>
      (th.textContent ?? "").trim(),
    );
    const headerHints = Array.from(
      document.querySelectorAll(".ant-table-thead th [role='img'][aria-label]"),
    ).map((e) => e.getAttribute("aria-label"));
    const listStatus: Record<string, string | null> = {};
    for (const el of Array.from(document.querySelectorAll('[data-testid^="ont01-list-status-"]'))) {
      const code = (el.getAttribute("data-testid") ?? "").replace("ont01-list-status-", "");
      listStatus[code] = (el.textContent ?? "").trim();
    }
    const listResp: Record<string, string | null> = {};
    for (const el of Array.from(document.querySelectorAll('[data-testid^="ont01-list-responsibility-"]'))) {
      const code = (el.getAttribute("data-testid") ?? "").replace("ont01-list-responsibility-", "");
      listResp[code] = (el.textContent ?? "").trim();
    }
    const groups = Array.from(document.querySelectorAll('[data-testid^="bizobj-group-title-"]')).map((e) => ({
      testId: e.getAttribute("data-testid"),
      text: (e.textContent ?? "").trim(),
    }));
    const rows = Array.from(document.querySelectorAll(".ant-table-tbody tr.ant-table-row")).map((tr) =>
      (tr.textContent ?? "").trim().slice(0, 200),
    );
    const tooltipTitles = Array.from(document.querySelectorAll(".ant-tooltip-inner")).map((e) =>
      (e.textContent ?? "").trim(),
    );
    return {
      url: location.pathname + location.search,
      total: text('[data-testid="ont01-total"]'),
      cards,
      cardStatus,
      cardDept,
      cardUser,
      headers,
      headerHints,
      listStatus,
      listResp,
      groups,
      tableRowCount: rows.length,
      tableRows: rows,
      tooltipTitles,
      pager: {
        total: text(".ant-pagination-total-text"),
        items: Array.from(document.querySelectorAll(".ant-pagination-item")).map((e) => (e.textContent ?? "").trim()),
        active: document.querySelector(".ant-pagination-item-active")?.textContent?.trim() ?? null,
      },
      writeEntry: {
        newMenu: document.querySelector('[data-testid="bizobj-new-menu"]') !== null,
        modelingButton: document.querySelector('[data-testid="bizobj-modeling-button"]') !== null,
        editButtons: document.querySelectorAll('[data-testid^="ont01-card-edit-"]').length,
      },
      readonlyAlert: document.querySelector('[data-testid="nav05-business-object-readonly"]') !== null,
      pageTitle: text('[data-testid="page-header"] h1'),
      pageHeaderPresent: document.querySelector('[data-testid="page-header"]') !== null,
      helpTriggerPresent: document.querySelector('[data-testid="ui02-business-object-help-trigger"]') !== null,
      toolbarPresent: document.querySelector('[data-testid="bizobj-toolbar-row"]') !== null,
      searchPresent: document.querySelector('[data-testid="bizobj-search"]') !== null,
      domainSelectPresent: document.querySelector('[data-testid="bizobj-domain-select"]') !== null,
      statusSelectPresent: document.querySelector('[data-testid="bizobj-status-select"]') !== null,
      groupSelectPresent: document.querySelector('[data-testid="bizobj-group-select"]') !== null,
      groupSelectAriaLabel:
        document.querySelector('[data-testid="bizobj-group-select"] input')?.getAttribute("aria-label") ?? null,
    };
  });
}

async function measureDetail(page: Page): Promise<Record<string, unknown>> {
  return page.evaluate(() => {
    const text = (sel: string) => {
      const el = document.querySelector(sel);
      return el ? (el.textContent ?? "").trim() : null;
    };
    return {
      url: location.pathname + location.search,
      publishStatus: text('[data-testid="workbench-publish-status"]'),
      publishStatusTitle: document.querySelector('[data-testid="workbench-publish-status"]')?.getAttribute("title") ?? null,
      responsibleDept: text('[data-testid="workbench-responsible-department"]'),
      responsibleUser: text('[data-testid="workbench-responsible-user"]'),
      workbenchList: document.querySelector('[data-testid="ont02-workbench-list"]') !== null,
      newMenu: document.querySelector('[data-testid="bizobj-new-menu"]') !== null,
      modelingEntry: Array.from(document.querySelectorAll("button")).some(
        (b) => (b.textContent ?? "").includes("建模") && (b.textContent ?? "").includes("新建"),
      ),
      deniedAlert: Array.from(document.querySelectorAll(".ant-alert-error")).map((e) => (e.textContent ?? "").trim()),
      bodyText: (document.body.innerText ?? "").slice(0, 600),
    };
  });
}

async function waitHealth(timeoutMs: number): Promise<boolean> {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    try {
      const r = await fetch(HEALTH_URL);
      if (r.ok) return true;
    } catch {
      /* not up yet */
    }
    await new Promise((resolve) => setTimeout(resolve, 400));
  }
  return false;
}

async function waitHealthDown(timeoutMs: number): Promise<boolean> {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    try {
      const r = await fetch(HEALTH_URL);
      if (!r.ok) return true;
    } catch {
      return true;
    }
    await new Promise((resolve) => setTimeout(resolve, 300));
  }
  return false;
}

test("T1 管理员主场景：外壳 / UI-V02..V06 / B02 对象 / 过滤分页返回 / 刷新", async ({ browser, request }) => {
  const adminApi = await apiLogin(request, ADMIN);
  const state = await uiLogin(browser, ADMIN);

  // --- 1. 外壳基线 1440 / 1920（UI-V02 通栏外框 + 边距） ---
  const main = await openAs(browser, state, "/business-objects", { width: 1440, height: 900 }, "admin-shell1440");
  const page = main.page;
  await waitShell(page);
  await waitBusinessData(page);
  const shell1440 = await measureShell(page);
  measurements["shell1440"] = shell1440;
  measurements["businessObjects1440"] = await measureBusinessObjects(page);
  measurements["shots"] = { ...(measurements["shots"] as object ?? {}), shell1440: await shoot(page, "q4c01_admin_shell_1440x900") };

  // UI-V03 七中心次序 + 授权隐藏（导航 API 快照）
  const navAdmin = await apiCall(request, "GET", "/menu-config/navigation", adminApi.token);
  const navUser = await apiCall(request, "GET", "/menu-config/navigation", (await apiLogin(request, USER)).token);
  const navNoauth = await apiCall(request, "GET", "/menu-config/navigation", (await apiLogin(request, NOAUTH)).token);
  saveEvidence("01-nav-snapshot.json", {
    capturedAt: new Date().toISOString(),
    admin: { status: navAdmin.status, body: navAdmin.body },
    user: { status: navUser.status, body: navUser.body },
    noauth: { status: navNoauth.status, body: navNoauth.body },
  });

  // 1920 外壳
  await page.setViewportSize({ width: 1920, height: 1080 });
  await page.waitForTimeout(900);
  measurements["shell1920"] = await measureShell(page);
  (measurements["shots"] as Record<string, string>)["shell1920"] = await shoot(page, "q4c01_admin_shell_1920x1080");
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.waitForTimeout(400);

  // --- 2. UI-V06：帮助抽屉 / 列表 / 分组 / 搜索（B02 发布状态） ---
  await page.locator('[data-testid="ui02-business-object-help-trigger"]').click();
  await page.locator('[data-testid="ui02-business-object-help-content"]').waitFor({ state: "visible", timeout: 10_000 });
  await page.waitForTimeout(500);
  measurements["help"] = { drawerVisible: true, text: (await page.locator('[data-testid="ui02-business-object-help-content"]').innerText()).slice(0, 400) };
  (measurements["shots"] as Record<string, string>)["help"] = await shoot(page, "q4c01_admin_help_1440x900");
  await page.keyboard.press("Escape");
  await page.waitForTimeout(400);

  // 列表视图（中文）：责任归属列 + 9 嵌套键中的中文回退/字典
  await page.goto("/business-objects?view=list", { waitUntil: "domcontentloaded" });
  await waitShell(page);
  await waitBusinessData(page);
  const zhList = await measureBusinessObjects(page);
  measurements["zhList"] = zhList;
  (measurements["shots"] as Record<string, string>)["list"] = await shoot(page, "q4c01_admin_list_1440x900");
  // 组标题/分组下拉选项（中文）
  await page.locator('[data-testid="bizobj-group-select"] .ant-select-selector').click();
  await page.waitForTimeout(400);
  const zhGroupOptions = await page.locator(".ant-select-item-option").allInnerTexts();
  await page.keyboard.press("Escape");
  const zhHints = zhList.headerHints as string[] | undefined;
  findings["i18nZh"] = {
    headers: zhList.headers,
    headerHints: zhHints,
    groupAriaLabel: zhList.groupSelectAriaLabel,
    groupOptions: zhGroupOptions,
    hasResponsibilityHeader: (zhList.headers as string[]).some((h) => h.includes("责任归属")),
    hasStatusHint: (zhHints ?? []).some((h) => h.includes("发布状态来自权威发布指针")),
    hasResponsibilityHint: (zhHints ?? []).some((h) => h.includes("责任部门与责任人各自独立展示")),
    groupOptionsHaveAll: ["不分组", "按对象类型", "按责任部门", "按责任人"].every((t) => zhGroupOptions.some((o) => o.includes(t))),
  };

  // 分组（按责任部门）：有责任组 + 未维护组
  await page.goto("/business-objects?group=department", { waitUntil: "domcontentloaded" });
  await waitShell(page);
  await page
    .waitForFunction(() => document.querySelector('[data-testid="bizobj-groups"]') !== null, undefined, { timeout: 20_000 })
    .catch(() => undefined);
  await page.waitForTimeout(500);
  const zhGroup = await measureBusinessObjects(page);
  measurements["zhGroup"] = zhGroup;
  (measurements["shots"] as Record<string, string>)["group"] = await shoot(page, "q4c01_admin_group_department_1440x900");
  findings["i18nZh"].groupUnassignedVisible = ((zhGroup.groups as Array<{ text: string }>) ?? []).some((g) => g.text.includes("未维护"));

  // 搜索 B02（真实过滤）⇒ 三张 B02 卡片 + 发布状态
  await page.goto("/business-objects?q=B02", { waitUntil: "domcontentloaded" });
  await waitShell(page);
  await waitBusinessData(page);
  const b02Cards = await measureBusinessObjects(page);
  measurements["b02Cards"] = b02Cards;
  (measurements["shots"] as Record<string, string>)["b02Cards"] = await shoot(page, "q4c01_admin_b02_cards_1440x900");

  // 刷新：同一 URL 重载后内容与发布状态一致
  await page.reload({ waitUntil: "domcontentloaded" });
  await waitShell(page);
  await waitBusinessData(page);
  const b02CardsAfterReload = await measureBusinessObjects(page);
  measurements["b02CardsAfterReload"] = b02CardsAfterReload;
  (measurements["shots"] as Record<string, string>)["refresh"] = await shoot(page, "q4c01_admin_refresh_1440x900");
  findings["refresh"] = {
    sameCards: JSON.stringify((b02Cards.cards as string[]) ?? []) === JSON.stringify((b02CardsAfterReload.cards as string[]) ?? []),
    sameStatus: JSON.stringify(b02Cards.cardStatus ?? {}) === JSON.stringify(b02CardsAfterReload.cardStatus ?? {}),
  };

  // B02 详情（卡片→详情）
  await page.locator('[data-testid="ont01-link-B02OBJ01"]').click();
  await page.waitForURL(/\/business-objects\/B02OBJ01/, { timeout: 15_000 });
  await waitShell(page);
  await page.waitForTimeout(800);
  const detail01 = await measureDetail(page);
  measurements["detail01"] = detail01;
  (measurements["shots"] as Record<string, string>)["detail01"] = await shoot(page, "q4c01_admin_detail_b02obj01_1440x900");

  // 返回：浏览器后退回到带 q=B02 的列表（保留筛选）
  await page.goBack({ waitUntil: "domcontentloaded" });
  await waitShell(page);
  await page.waitForTimeout(700);
  const backState = await measureBusinessObjects(page);
  measurements["backState"] = { url: backState.url, cards: backState.cards, total: backState.total };
  findings["back"] = {
    url: backState.url,
    cards: backState.cards,
    preservedQuery: String(backState.url).includes("q=B02"),
  };
  (measurements["shots"] as Record<string, string>)["back"] = await shoot(page, "q4c01_admin_back_1440x900");

  // B02OBJ03 详情（未知/待维护）
  await page.goto("/business-objects/B02OBJ03", { waitUntil: "domcontentloaded" });
  await waitShell(page);
  await page.waitForTimeout(900);
  const detail03 = await measureDetail(page);
  measurements["detail03"] = detail03;
  (measurements["shots"] as Record<string, string>)["detail03"] = await shoot(page, "q4c01_admin_detail_b02obj03_1440x900");

  // B02 列表视图（发布状态列）
  await page.goto("/business-objects?q=B02&view=list", { waitUntil: "domcontentloaded" });
  await waitShell(page);
  await waitBusinessData(page);
  const b02List = await measureBusinessObjects(page);
  measurements["b02List"] = b02List;
  (measurements["shots"] as Record<string, string>)["b02List"] = await shoot(page, "q4c01_admin_b02_list_1440x900");

  // 过滤：域 = QUALITY（B02OBJ01 附域 + B02OBJ03 主域）
  await page.goto("/business-objects?domain=QUALITY&view=list", { waitUntil: "domcontentloaded" });
  await waitShell(page);
  await waitBusinessData(page);
  const qualityFilter = await measureBusinessObjects(page);
  measurements["qualityFilter"] = { url: qualityFilter.url, listStatus: qualityFilter.listStatus };
  (measurements["shots"] as Record<string, string>)["filter"] = await shoot(page, "q4c01_admin_filter_quality_1440x900");

  // 分页：列表视图切换 10 条/页 → 第 2 页
  await page.goto("/business-objects?view=list", { waitUntil: "domcontentloaded" });
  await waitShell(page);
  await waitBusinessData(page);
  const pagerSelect = page.locator(".ant-pagination-options .ant-select-selector").first();
  const pagerSelectExists = (await pagerSelect.count()) > 0;
  let pagination: Record<string, unknown> = { pagerSelectExists };
  if (pagerSelectExists) {
    await pagerSelect.click();
    await page.waitForTimeout(400);
    const opt10 = page.locator(".ant-select-item-option", { hasText: /^10\b/ }).first();
    if ((await opt10.count()) > 0) {
      await opt10.click();
      await page.waitForTimeout(700);
    }
    const page1 = await measureBusinessObjects(page);
    const page2Link = page.locator(".ant-pagination-item-2").first();
    const hasPage2 = (await page2Link.count()) > 0;
    if (hasPage2) {
      await page2Link.click();
      await page.waitForTimeout(700);
    }
    const page2 = await measureBusinessObjects(page);
    pagination = {
      pagerSelectExists,
      hasPage2,
      page1Rows: page1.tableRowCount,
      page2Rows: page2.tableRowCount,
      page2Url: page2.url,
      page2Codes: (page2.listStatus as Record<string, string> | undefined) ? Object.keys(page2.listStatus as Record<string, string>) : [],
    };
    (measurements["shots"] as Record<string, string>)["pagination"] = await shoot(page, "q4c01_admin_pagination_page2_1440x900");
  }
  findings["pagination"] = pagination;

  // 对象工作台列表（C02 v32 批次）+ 技术视角（UI-V04）
  await page.goto("/object-workbench", { waitUntil: "domcontentloaded" });
  await waitShell(page);
  await page.waitForTimeout(1000);
  const wbList = await page.evaluate(() => ({
    url: location.pathname + location.search,
    hasList: document.querySelector('[data-testid="ont02-workbench-list"]') !== null,
    buttons: Array.from(document.querySelectorAll("button")).map((b) => (b.textContent ?? "").trim()).filter(Boolean).slice(0, 30),
    bodyText: (document.body.innerText ?? "").slice(0, 300),
  }));
  measurements["workbenchList"] = wbList;
  (measurements["shots"] as Record<string, string>)["workbenchList"] = await shoot(page, "q4c01_admin_workbench_1440x900");

  // 技术视角切换（二级栏唯一视角入口 ⇒ /local-import）
  const perspSwitch = page.locator('[data-testid="perspective-switch"] [data-perspective="technical"]');
  let perspectiveSnap: Record<string, unknown> = {};
  if ((await perspSwitch.count()) > 0) {
    await perspSwitch.click();
    await page.waitForTimeout(1200);
    await waitShell(page);
    perspectiveSnap = await measureShell(page);
    measurements["technicalPerspective"] = perspectiveSnap;
    (measurements["shots"] as Record<string, string>)["technical"] = await shoot(page, "q4c01_admin_technical_1440x900");
  } else {
    await page.goto("/local-import", { waitUntil: "domcontentloaded" });
    await waitShell(page);
    perspectiveSnap = await measureShell(page);
    measurements["technicalPerspective"] = perspectiveSnap;
    (measurements["shots"] as Record<string, string>)["technical"] = await shoot(page, "q4c01_admin_technical_1440x900");
  }
  findings["perspective"] = {
    afterUrl: perspectiveSnap.url,
    perspectiveButtons: perspectiveSnap.perspectiveButtons,
    perspectiveSwitchers: perspectiveSnap.perspectiveSwitchers,
    pageSwitchers: perspectiveSnap.pageSwitchers,
    activeLeaf: perspectiveSnap.activeLeaf,
    secondaryTitle: perspectiveSnap.secondaryTitle,
  };

  await main.close();

  // --- 3. 移动端 390：菜单展开（UI-V02/V03 触控回退） ---
  const mobile = await openAs(browser, state, "/business-objects", { width: 390, height: 844 }, "admin-mobile");
  const mp = mobile.page;
  await waitShell(mp);
  await waitBusinessData(mp);
  const mobileClosed = await measureShell(mp);
  const menuBtn = mp.locator('[data-testid="center-menu-button"]').first();
  if ((await menuBtn.count()) > 0) {
    await menuBtn.click();
    await mp.locator('[data-testid="center-mobile-nav"]').waitFor({ state: "visible", timeout: 10_000 });
    await mp.waitForTimeout(600);
  }
  measurements["mobile"] = { closed: mobileClosed, menuOpen: await measureShell(mp) };
  (measurements["shots"] as Record<string, string>)["mobile"] = await shoot(mp, "q4c01_admin_mobile_menu_390x844");
  (measurements["shots"] as Record<string, string>)["mobileFull"] = await shoot(mp, "q4c01_admin_mobile_menu_390x844_full", true);
  await mobile.close();

  // --- 4. 英文 i18n 九键运行回归 ---
  const en = await openAs(browser, state, "/business-objects?view=list", { width: 1440, height: 900 }, "admin-en");
  const enPage = en.page;
  await enPage.locator('[data-testid="user-menu-trigger"]').click();
  const enItem = enPage.locator(".ant-dropdown-menu-item", { hasText: /^EN$/ }).first();
  await enItem.waitFor({ state: "visible", timeout: 10_000 });
  await enItem.click();
  await waitShell(enPage);
  await waitBusinessData(enPage);
  const enList = await measureBusinessObjects(enPage);
  await enPage.locator('[data-testid="bizobj-group-select"] .ant-select-selector').click();
  await enPage.waitForTimeout(500);
  const enGroupOptions = await enPage.locator(".ant-select-item-option").allInnerTexts();
  await enPage.keyboard.press("Escape");
  await enPage.waitForTimeout(300);
  (measurements["shots"] as Record<string, string>)["enList"] = await shoot(enPage, "q4c01_admin_en_list_1440x900");

  // 英文分组（未维护 = Unassigned）：整页导航会重置内存 i18n ⇒ 重新切 EN
  await enPage.goto("/business-objects?group=department", { waitUntil: "domcontentloaded" });
  await waitShell(enPage);
  await enPage
    .waitForFunction(() => document.querySelector('[data-testid="bizobj-groups"]') !== null, undefined, { timeout: 20_000 })
    .catch(() => undefined);
  await enPage.locator('[data-testid="user-menu-trigger"]').click();
  const enItem2 = enPage.locator(".ant-dropdown-menu-item", { hasText: /^EN$/ }).first();
  await enItem2.waitFor({ state: "visible", timeout: 10_000 });
  await enItem2.click();
  await enPage.waitForTimeout(800);
  const enGroup = await measureBusinessObjects(enPage);
  (measurements["shots"] as Record<string, string>)["enGroup"] = await shoot(enPage, "q4c01_admin_en_group_1440x900");
  const enHints = enList.headerHints as string[] | undefined;
  findings["i18nEn"] = {
    headers: enList.headers,
    headerHints: enHints,
    groupAriaLabel: enList.groupSelectAriaLabel,
    groupOptions: enGroupOptions,
    groups: enGroup.groups,
    hasResponsibilityHeader: (enList.headers as string[]).some((h) => h.includes("Responsibility")),
    hasStatusHint: (enHints ?? []).some((h) => h.includes("Publish status comes from the authoritative release pointer")),
    hasResponsibilityHint: (enHints ?? []).some((h) => h.includes("Responsible department and owner are shown independently")),
    groupOptionsHaveAll: ["No grouping", "By object type", "By department", "By owner"].every((t) =>
      enGroupOptions.some((o) => o.includes(t)),
    ),
    unassignedVisible: ((enGroup.groups as Array<{ text: string }>) ?? []).some((g) => g.text.includes("Unassigned")),
  };
  await en.close();

  saveEvidence("02-admin-main.json", { measurements, findings });
  saveEvidence("03-network-log-admin.json", netLog.filter((e) => !e.tag.includes("user") && !e.tag.includes("noauth")));
});

test("T2 普通用户 / 无权 / 撤权 403", async ({ browser, request }) => {
  const userApi = await apiLogin(request, USER);
  const state = await uiLogin(browser, USER);
  const userCtx = await openAs(browser, state, "/business-objects", { width: 1440, height: 900 }, "user-main");
  const up = userCtx.page;
  await waitShell(up);
  await waitBusinessData(up);
  const userList = await measureBusinessObjects(up);
  measurements["userList"] = userList;
  (measurements["shots"] as Record<string, string>)["userShell"] = await shoot(up, "q4c01_user_shell_1440x900");

  // 普通用户详情（可读，只读）
  await up.goto("/business-objects/B02OBJ01", { waitUntil: "domcontentloaded" });
  await waitShell(up);
  await up.waitForTimeout(800);
  measurements["userDetail"] = await measureDetail(up);
  (measurements["shots"] as Record<string, string>)["userDetail"] = await shoot(up, "q4c01_user_detail_b02obj01_1440x900");
  await userCtx.close();

  // 普通用户 /object-workbench（无建模写入口）
  const userWb = await openAs(browser, state, "/object-workbench", { width: 1440, height: 900 }, "user-wb");
  await waitShell(userWb.page);
  await userWb.page.waitForTimeout(700);
  measurements["userWorkbench"] = await userWb.page.evaluate(() => ({
    url: location.pathname + location.search,
    newMenu: document.querySelector('[data-testid="bizobj-new-menu"]') !== null,
    modelingEntry: Array.from(document.querySelectorAll("button")).some((b) => {
      const t = (b.textContent ?? "").trim();
      return t.includes("新建") && t.includes("建模");
    }),
    buttons: Array.from(document.querySelectorAll("button")).map((b) => (b.textContent ?? "").trim()).filter(Boolean).slice(0, 25),
  }));
  (measurements["shots"] as Record<string, string>)["userWorkbench"] = await shoot(userWb.page, "q4c01_user_workbench_1440x900");
  await userWb.close();

  // 无权身份（无授权菜单）
  const noauthState = await uiLogin(browser, NOAUTH);
  const noauthCtx = await openAs(browser, noauthState, "/business-objects", { width: 1440, height: 900 }, "noauth");
  await waitShell(noauthCtx.page);
  await noauthCtx.page.waitForTimeout(800);
  const noauthSnap = await measureShell(noauthCtx.page);
  measurements["noauth"] = { shell: noauthSnap, bodyText: (await noauthCtx.page.locator("body").innerText()).slice(0, 400) };
  (measurements["shots"] as Record<string, string>)["noauth"] = await shoot(noauthCtx.page, "q4c01_noauth_shell_1440x900");
  await noauthCtx.close();

  // --- 撤权：菜单直授清空（admin API set-replace）+ 资产授权撤销（DB） ---
  const adminApi = await apiLogin(request, ADMIN);
  const before = {
    navStatus: (await apiCall(request, "GET", "/business-objects", userApi.token)).status,
    listCount: ((await apiCall(request, "GET", "/business-objects", userApi.token)).body as unknown[]).length,
    detailSupplier: await apiCall(request, "GET", "/business-objects/SUPPLIER", userApi.token),
  };
  // 第 1 步：仅撤资产授权（菜单仍保留）⇒ 详情 403（真实拒绝页）+ 列表可见 0
  const python = path.join(REPO_ROOT, "backend/.venv/bin/python");
  const grantScript = path.join(REPO_ROOT, "Harness/changes/2026-12-31-q4-c01-sample-integration-0235/tools/q4c01_asset_grant.py");
  const revokeOut = execFileSync(python, [grantScript, "revoke", USER], {
    env: { ...process.env, Q4C01_DSN: `postgresql://qa_user:${process.env.Q4C01_PG_PASSWORD ?? ""}@localhost:5434/qa_metadata_test_q4c01` },
    encoding: "utf8",
  });
  const afterAssetList = await apiCall(request, "GET", "/business-objects", userApi.token);
  const afterDetail = await apiCall(request, "GET", "/business-objects/SUPPLIER", userApi.token);
  const afterDetailB02 = await apiCall(request, "GET", "/business-objects/B02OBJ01", userApi.token);

  const revokedCtx = await openAs(browser, state, "/business-objects/SUPPLIER", { width: 1440, height: 900 }, "user-revoked");
  await waitShell(revokedCtx.page);
  await revokedCtx.page.waitForTimeout(1200);
  measurements["revokedDetail"] = await measureDetail(revokedCtx.page);
  (measurements["shots"] as Record<string, string>)["revoked"] = await shoot(revokedCtx.page, "q4c01_user_revoked_403_1440x900");
  await revokedCtx.page.goto("/business-objects", { waitUntil: "domcontentloaded" });
  await waitShell(revokedCtx.page);
  await revokedCtx.page.waitForTimeout(1200);
  measurements["revokedList"] = await measureBusinessObjects(revokedCtx.page);
  (measurements["shots"] as Record<string, string>)["revokedList"] = await shoot(revokedCtx.page, "q4c01_user_revoked_list_1440x900");
  await revokedCtx.close();

  // 第 2 步：再清空菜单直授（admin API set-replace）⇒ 导航空（授权隐藏）
  const revokeMenu = await apiCall(request, "PUT", `/users/${userApi.userId}/permissions`, adminApi.token, { menuCodes: [] });
  const afterNav = await apiCall(request, "GET", "/menu-config/navigation", userApi.token);
  const afterList = await apiCall(request, "GET", "/business-objects", userApi.token);
  const revokedMenuCtx = await openAs(browser, state, "/business-objects", { width: 1440, height: 900 }, "user-revoked-menu");
  await waitShell(revokedMenuCtx.page);
  await revokedMenuCtx.page.waitForTimeout(900);
  measurements["revokedMenuShell"] = await measureShell(revokedMenuCtx.page);
  (measurements["shots"] as Record<string, string>)["revokedMenu"] = await shoot(revokedMenuCtx.page, "q4c01_user_revoked_menu_1440x900");
  await revokedMenuCtx.close();

  findings["revoke"] = {
    before: {
      listStatus: before.navStatus,
      listCount: before.listCount,
      detailSupplierStatus: before.detailSupplier.status,
    },
    revokeMenuStatus: revokeMenu.status,
    revokeAssetOutput: revokeOut.trim(),
    after: {
      assetOnly: {
        listStatus: afterAssetList.status,
        listCount: Array.isArray(afterAssetList.body) ? afterAssetList.body.length : null,
        detailSupplierStatus: afterDetail.status,
        detailSupplierBody: afterDetail.body,
        detailB02Status: afterDetailB02.status,
        detailB02Body: afterDetailB02.body,
      },
      menuCleared: {
        navCenters: ((afterNav.body as { centers?: Array<{ code: string }> })?.centers ?? []).map((c) => c.code),
        listStatus: afterList.status,
        listCount: Array.isArray(afterList.body) ? afterList.body.length : null,
      },
    },
  };

  // --- 恢复：重跑 setup（重授菜单 + 资产授权） ---
  const setupOut = execFileSync(python, [path.join(REPO_ROOT, "Harness/changes/2026-12-31-q4-c01-sample-integration-0235/tools/q4c01_setup.py")], {
    env: {
      ...process.env,
      Q4C01_PASSWORD: PASSWORD,
      Q4C01_DSN: `postgresql://qa_user:${process.env.Q4C01_PG_PASSWORD ?? ""}@localhost:5434/qa_metadata_test_q4c01`,
    },
    encoding: "utf8",
  });
  const restoredList = await apiCall(request, "GET", "/business-objects", userApi.token);
  const restoredDetail = await apiCall(request, "GET", "/business-objects/SUPPLIER", userApi.token);
  findings["revoke"].restored = {
    setupOutput: setupOut.trim().split("\n").slice(0, 3),
    listStatus: restoredList.status,
    listCount: Array.isArray(restoredList.body) ? restoredList.body.length : null,
    detailStatus: restoredDetail.status,
  };

  saveEvidence("04-user-noauth-revoke.json", { measurements: { ...measurements }, findings: { ...findings } });
});

test("T3 B02 发布链：回滚 + 三作用域逐个归档（0235 派生）", async ({ browser, request }) => {
  test.skip(!REPO_ROOT, "缺少 Q4C01_REPO_ROOT（归档/回滚步骤需要调用发布脚本）");
  const adminApi = await apiLogin(request, ADMIN);
  const state = await uiLogin(browser, ADMIN);

  const listB02 = async (): Promise<Record<string, unknown>> => {
    const res = await apiCall(request, "GET", "/business-objects", adminApi.token);
    const rows = Array.isArray(res.body) ? (res.body as Array<Record<string, unknown>>) : [];
    return Object.fromEntries(
      rows
        .filter((r) => String(r.code ?? "").startsWith("B02"))
        .map((r) => [String(r.code), { publishStatus: r.publishStatus, publishedReleaseId: r.publishedReleaseId, publishedReleaseVersion: r.publishedReleaseVersion }]),
    );
  };

  const steps: Array<Record<string, unknown>> = [];
  const ctx = await openAs(browser, state, "/business-objects?q=B02", { width: 1440, height: 900 }, "lifecycle");
  const page = ctx.page;
  await waitShell(page);
  await waitBusinessData(page);
  const initial = await listB02();
  steps.push({ step: "initial-published", api: initial, ui: await measureBusinessObjects(page) });

  // 回滚：回滚 global-v1（副本式 → 新 ACTIVE；global-v2 归档）
  const py = path.join(REPO_ROOT, "backend/.venv/bin/python");
  const publishScript = path.join(REPO_ROOT, "Harness/changes/2026-12-31-q4-c01-sample-integration-0235/tools/q4c01_publish.py");
  const pubEnv = {
    ...process.env,
    Q4C01_PASSWORD: PASSWORD,
    DATABASE_URL: `postgresql+asyncpg://qa_user:${process.env.Q4C01_PG_PASSWORD ?? ""}@localhost:5434/qa_metadata_test_q4c01`,
    ENABLE_SEMANTIC_RELEASE: "true",
  };
  const rollbackOut = execFileSync(py, [publishScript, "rollback"], { cwd: path.join(REPO_ROOT, "backend"), env: pubEnv, encoding: "utf8" });
  await page.reload({ waitUntil: "domcontentloaded" });
  await waitShell(page);
  await waitBusinessData(page);
  const afterRollback = await listB02();
  steps.push({ step: "after-rollback", api: afterRollback, ui: await measureBusinessObjects(page), scriptExit: 0, scriptTail: rollbackOut.split("\n").slice(-12) });
  (measurements["shots"] as Record<string, string>)["afterRollback"] = await shoot(page, "q4c01_b02_after_rollback_1440x900");

  // 逐个归档三个作用域：qual → proc → global-rollback；只有最后一个归档后变 ARCHIVED
  const releasesRes = await apiCall(request, "GET", "/semantic/releases?limit=50", adminApi.token);
  const releaseRows = ((releasesRes.body as { rows?: Array<Record<string, unknown>> })?.rows ?? []) as Array<Record<string, unknown>>;
  const releaseIdByVersion = Object.fromEntries(releaseRows.map((r) => [String(r.version), Number(r.id)]));
  const archiveOrder = ["q4c01-qual-v1", "q4c01-proc-v1", "q4c01-global-rollback"];
  const archiveSteps: Array<Record<string, unknown>> = [];
  for (let i = 0; i < archiveOrder.length; i += 1) {
    const version = archiveOrder[i];
    const rid = releaseIdByVersion[version];
    const archived = await apiCall(request, "POST", `/semantic/releases/${rid}/archive`, adminApi.token);
    await page.reload({ waitUntil: "domcontentloaded" });
    await waitShell(page);
    await waitBusinessData(page);
    const apiState = await listB02();
    const uiState = await measureBusinessObjects(page);
    archiveSteps.push({ archived: version, id: rid, httpStatus: archived.status, api: apiState, ui: uiState });
    steps.push({ step: `after-archive-${version}`, api: apiState, ui: uiState });
    (measurements["shots"] as Record<string, string>)[`archive${i}`] = await shoot(page, `q4c01_b02_tier${i + 1}_archive_1440x900`);
  }
  await ctx.close();

  // 恢复：重新发布一份全局 ACTIVE（供后续 UI-V06/V00.. 保持「有发布」状态）
  const restoreOut = execFileSync(py, [publishScript, "restore"], { cwd: path.join(REPO_ROOT, "backend"), env: pubEnv, encoding: "utf8" });
  const afterRestore = await listB02();

  findings["lifecycle"] = { steps, archiveSteps, restored: afterRestore };
  saveEvidence("05-publish-lifecycle.json", { findings: { lifecycle: findings["lifecycle"] }, measurements: { shots: measurements["shots"] } });
});

test("T4 失败重试（真实进程级断开后端 → 错误态 → 重启后点重试恢复）", async ({ browser }) => {
  test.skip(!BACKEND_PID || !BACKEND_CMD, "缺少 Q4C01_BACKEND_PID / Q4C01_BACKEND_CMD");
  const state = await uiLogin(browser, ADMIN);
  const ctx = await openAs(browser, state, "/business-objects", { width: 1440, height: 900 }, "retry");
  const page = ctx.page;
  await waitShell(page);

  process.kill(BACKEND_PID, "SIGTERM");
  const down = await waitHealthDown(25_000);
  expect(down).toBe(true);
  await page.reload({ waitUntil: "domcontentloaded" });
  const alert = page.locator(".ant-alert-error").first();
  await alert.waitFor({ state: "visible", timeout: 30_000 });
  await page.waitForTimeout(500);
  const failureState = await page.evaluate(() => ({
    url: location.pathname + location.search,
    alerts: Array.from(document.querySelectorAll(".ant-alert-error")).map((e) => (e.textContent ?? "").trim().slice(0, 300)),
    retryButtons: Array.from(document.querySelectorAll("button")).map((b) => (b.textContent ?? "").trim()).filter((t) => t.includes("重") && t.includes("试")),
  }));
  (measurements["shots"] as Record<string, string>)["retryFailure"] = await shoot(page, "q4c01_retry_failure_1440x900");

  const child = spawn(BACKEND_CMD, { shell: true, cwd: BACKEND_CWD || undefined, env: process.env, detached: true, stdio: "ignore" });
  child.unref();
  const up = await waitHealth(90_000);
  expect(up).toBe(true);

  const retryBtn = page.getByRole("button", { name: /重\s*试/ }).first();
  let clicked = false;
  if ((await retryBtn.count()) > 0) {
    await retryBtn.click({ timeout: 15_000 });
    clicked = true;
    await waitShell(page);
  }
  await page.waitForTimeout(1500);
  const recoveredState = await measureBusinessObjects(page);
  (measurements["shots"] as Record<string, string>)["retryRecovered"] = await shoot(page, "q4c01_retry_recovered_1440x900");

  findings["retry"] = { down, failureState, clickedRetry: clicked, recoveredState };
  saveEvidence("06-failure-retry.json", { findings: { retry: findings["retry"] }, measurements: { shots: measurements["shots"] } });
  saveEvidence("07-network-log.json", netLog);
  saveEvidence("08-measurements.json", measurements);
  await ctx.close();
});
