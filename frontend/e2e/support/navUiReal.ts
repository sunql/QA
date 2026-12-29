/**
 * UI-06 · 真实截图基础设施共享脚手架（非 spec，不被 vitest 收集）。
 *
 * 纪律：只访问真实前端与真实后端，禁止 page.route / mock / 静态 HTML / 替换样式。
 * 数据来源：docs/nav/ui/coverage.json（由截图矩阵生成，单点事实）。
 * 运行记录：docs/nav/ui/run-<phase>.json（行 × 视口截图/阻塞/隐藏证据），不记录账号口令。
 */
import { readFileSync, writeFileSync, mkdirSync, existsSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import type { Browser, BrowserContext, Page } from "@playwright/test";

import type { NavigationConfig, NavPage } from "../../src/types/menuConfig";

const HERE = dirname(fileURLToPath(import.meta.url));
export const REPO_ROOT = resolve(HERE, "..", "..", "..");
export const UI_DIR = resolve(REPO_ROOT, "docs", "nav", "ui");
const COVERAGE_PATH = resolve(UI_DIR, "coverage.json");

export type RowStatus = "captured" | "blocked" | "hidden-verified" | "failed";

export interface CoverageRow {
  id: string;
  center: string;
  code: string;
  name: string;
  path: string;
  reference: string;
  viewports: string[];
  condition: string;
  perspective: string | null;
  focus: string;
  tier: "F" | "D";
  routeInApp: boolean;
  inMenuMap: boolean;
  mapped: {
    center: string;
    group: string;
    flag: string | null;
    placement: string;
    hidden: boolean;
    disposition: string;
    canonical: boolean;
  } | null;
  status: string;
  shots: { before: string[]; after: string[] };
  note: string;
  diff?: string;
}

export interface CoverageData {
  schema: string;
  generatedAt: string;
  candidate: { branch: string; sha: string; originMain: string };
  statusEnum: string[];
  rows: CoverageRow[];
  counts: Record<string, number>;
}

export interface ViewportSpec {
  label: string;
  width: number;
  height: number;
  isMobile: boolean;
  hasTouch: boolean;
}

export interface RunEnv {
  baseUrl: string;
  username: string;
  password: string;
  phase: "before" | "after";
  sha: string;
  only: string[];
  shotsDir: string;
  chatPrompt: string;
  documentKey: string;
  objectCode: string;
  previewPath: string;
}

export interface RunViewportResult {
  viewport: string;
  status: "captured" | "blocked" | "failed";
  finalUrl?: string;
  navApiStatus?: number;
  leafCodePresent?: boolean;
  screenshot?: string;
  fullPageScreenshot?: string;
  blockedReason?: string;
  error?: string;
  capturedAt?: string;
}

export interface RunRowResult {
  id: string;
  status: RowStatus;
  reason?: string;
  hiddenEvidence?: {
    leafCode: string | null;
    leafCodePresentInNav: boolean;
    navApiStatus: number;
    authorizedLeafCount: number;
  };
  viewports: RunViewportResult[];
}

export interface RunReport {
  schema: "nav-ui-run/v1";
  phase: "before" | "after";
  sha: string;
  baseUrl: string;
  startedAt: string;
  updatedAt: string;
  navApiStatus: number | null;
  authorizedCenters: string[];
  authorizedLeafCount: number;
  rows: Record<string, RunRowResult>;
}

let cachedCoverage: CoverageData | null = null;

export function loadCoverage(): CoverageData {
  if (cachedCoverage) return cachedCoverage;
  const raw = readFileSync(COVERAGE_PATH, "utf8");
  cachedCoverage = JSON.parse(raw) as CoverageData;
  return cachedCoverage;
}

export function parseViewport(label: string): ViewportSpec {
  const [w, h] = label.split("x").map((part) => Number.parseInt(part, 10));
  const isMobile = w <= 767;
  return {
    label,
    width: w,
    height: h,
    isMobile,
    hasTouch: isMobile,
  };
}

export function readRunEnv(): RunEnv {
  const phase = process.env.NAV_UI_PHASE === "after" ? "after" : "before";
  return {
    baseUrl: (process.env.NAV_UI_BASE_URL ?? "http://localhost:5180").replace(/\/$/, ""),
    username: process.env.NAV_UI_USERNAME ?? "",
    password: process.env.NAV_UI_PASSWORD ?? "",
    phase,
    sha: process.env.NAV_UI_SHA ?? "nosha",
    only: (process.env.NAV_UI_ONLY ?? "")
      .split(",")
      .map((part) => part.trim().toUpperCase())
      .filter(Boolean),
    shotsDir: resolve(
      UI_DIR,
      process.env.NAV_UI_SHOTS_DIR ?? `shots/${phase}`,
    ),
    chatPrompt: process.env.NAV_UI_CHAT_PROMPT ?? "",
    documentKey: process.env.NAV_UI_DOCUMENT_KEY ?? "",
    objectCode: process.env.NAV_UI_OBJECT_CODE ?? "",
    previewPath: process.env.NAV_UI_PREVIEW_PATH ?? "/preview",
  };
}

export function missingRealEnv(env: RunEnv): string[] {
  const missing: string[] = [];
  if (!env.username) missing.push("NAV_UI_USERNAME");
  if (!env.password) missing.push("NAV_UI_PASSWORD");
  if (!process.env.NAV_UI_SHA) missing.push("NAV_UI_SHA");
  return missing;
}

/**
 * 截图落盘目录（相对 ``docs/nav/ui``）。
 *
 * 默认 `shots/<phase>`（UI-06 既有约定）；环境变量 `NAV_UI_SHOTS_DIR` 可把**同一次
 * 采集**写到独立目录（如 V1.3 的 `shots/v13-before`），避免与其它批次的改前基线
 * 混在同一目录、也避免覆盖既有证据。
 */
export function shotsDirRelative(phase: "before" | "after"): string {
  return (process.env.NAV_UI_SHOTS_DIR ?? `shots/${phase}`).replace(/\/+$/, "");
}

export function shotRelativePath(
  row: CoverageRow,
  viewportLabel: string,
  phase: "before" | "after",
  sha: string,
  fullPage = false,
): string {
  const perspective = row.perspective ?? "default";
  const suffix = fullPage ? "_full" : "";
  return `${shotsDirRelative(phase)}/${row.id}_${perspective}_${viewportLabel}_${phase}_${sha}${suffix}.png`;
}

export function shotAbsolutePath(relativeToUi: string): string {
  return resolve(UI_DIR, relativeToUi);
}

export function flattenNavPages(nav: NavigationConfig): NavPage[] {
  const pages: NavPage[] = [];
  const pushPage = (page: NavPage): void => {
    pages.push(page);
  };
  for (const center of nav.centers ?? []) {
    for (const child of center.children ?? []) {
      if (child.kind === "group") {
        for (const page of child.children ?? []) pushPage(page);
      } else if (child.kind === "page") {
        pushPage(child as NavPage);
      }
    }
  }
  for (const page of nav.utilities ?? []) pushPage(page);
  return pages;
}

export function authorizedLeafCodes(nav: NavigationConfig): Set<string> {
  const codes = new Set<string>();
  for (const page of flattenNavPages(nav)) {
    codes.add(page.code);
    if (page.aliasOf) codes.add(page.aliasOf);
  }
  return codes;
}

export function authorizedCenterCodes(nav: NavigationConfig): string[] {
  return (nav.centers ?? []).map((center) => center.code);
}

function blockedError(message: string): Error {
  return new Error(`BLOCKED: ${message}`);
}

/** 在真实浏览器上下文中（同源、带 localStorage 登录态）请求真实导航接口。 */
export async function fetchNavigationViaPage(page: Page): Promise<{
  status: number;
  body: NavigationConfig | null;
}> {
  const result = await page.evaluate(async () => {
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
    const resp = await fetch("/api/v1/menu-config/navigation", { headers });
    let body: unknown = null;
    try {
      body = await resp.json();
    } catch {
      body = null;
    }
    return { status: resp.status, body };
  });
  return {
    status: result.status,
    body: (result.body as NavigationConfig | null) ?? null,
  };
}

export interface LoginResult {
  storageState: Awaited<ReturnType<BrowserContext["storageState"]>>;
  nav: NavigationConfig;
  navApiStatus: number;
}

export async function loginRealAndCaptureNav(
  browser: Browser,
  env: RunEnv,
): Promise<LoginResult> {
  const context = await browser.newContext({
    baseURL: env.baseUrl,
    viewport: { width: 1440, height: 900 },
    locale: "zh-CN",
    colorScheme: "light",
    deviceScaleFactor: 1,
  });
  try {
    const page = await context.newPage();
    await page.goto("/login", { waitUntil: "domcontentloaded" });
    await page.locator('input[autocomplete="username"]').fill(env.username);
    await page.locator('input[autocomplete="current-password"]').fill(env.password);
    await page.locator('button[type="submit"]').click();
    await page.waitForURL((url) => !url.pathname.startsWith("/login"), {
      timeout: 20_000,
    });
    if (page.url().includes("/change-password")) {
      throw blockedError(
        "登录身份 must_change_password=true，被强制改密页拦截；请使用已核验测试身份",
      );
    }
    await page
      .locator('[data-testid="center-workspace"]')
      .waitFor({ state: "visible", timeout: 20_000 });
    await waitForShellReady(page);
    if (await page.locator('[data-testid="center-empty"]').count()) {
      throw blockedError("导航接口返回空树/空授权（center-empty）");
    }
    const navResult = await fetchNavigationViaPage(page);
    if (navResult.status === 404) {
      throw blockedError(
        "导航接口 /api/v1/menu-config/navigation 返回 404（ENABLE_NAV_CENTERS 关闭或旧后端）",
      );
    }
    if (navResult.status !== 200 || !navResult.body) {
      throw blockedError(`导航接口异常：HTTP ${navResult.status}`);
    }
    const nav = navResult.body;
    const centers = authorizedCenterCodes(nav);
    if (centers.length === 0) {
      throw blockedError("导航接口 200 但未返回任何已授权中心（空树/未迁移）");
    }
    const storageState = await context.storageState();
    return { storageState, nav, navApiStatus: navResult.status };
  } finally {
    await context.close();
  }
}

export async function createViewportContext(
  browser: Browser,
  env: RunEnv,
  storageState: Awaited<ReturnType<BrowserContext["storageState"]>>,
  viewport: ViewportSpec,
): Promise<BrowserContext> {
  return browser.newContext({
    baseURL: env.baseUrl,
    storageState,
    viewport: { width: viewport.width, height: viewport.height },
    locale: "zh-CN",
    colorScheme: "light",
    deviceScaleFactor: 1,
    isMobile: viewport.isMobile,
    hasTouch: viewport.hasTouch,
  });
}

export async function waitForShellReady(page: Page, timeout = 20_000): Promise<void> {
  await page.waitForFunction(
    () => !document.querySelector('[data-testid="center-loading"]'),
    undefined,
    { timeout },
  );
  await page.locator('[data-testid="center-workspace"]').waitFor({ state: "visible", timeout });
}

export async function waitForPageStable(page: Page, timeout = 15_000): Promise<void> {
  await page.waitForFunction(
    () =>
      !document.querySelector(
        '[data-testid="center-loading"], .ant-skeleton-active, .ant-spin-spinning',
      ),
    undefined,
    { timeout },
  );
  await page.evaluate(async () => {
    if (document.fonts && document.fonts.ready) await document.fonts.ready;
  });
  await page.waitForTimeout(350);
}

export async function takeStableScreenshot(
  page: Page,
  absPath: string,
): Promise<void> {
  mkdirSync(dirname(absPath), { recursive: true });
  await page.screenshot({ path: absPath, fullPage: false });
}

export async function takeFullPageIfTall(
  page: Page,
  absPath: string,
): Promise<boolean> {
  const metrics = await page.evaluate(() => {
    const doc = document.documentElement;
    const inner = document.querySelector('[data-testid="center-workspace-scroll"]');
    const innerOverflow =
      inner instanceof HTMLElement ? inner.scrollHeight - inner.clientHeight : 0;
    return {
      docOverflow: doc.scrollHeight - window.innerHeight,
      innerOverflow,
    };
  });
  mkdirSync(dirname(absPath), { recursive: true });
  if (metrics.docOverflow > 4) {
    await page.screenshot({ path: absPath, fullPage: true });
    return true;
  }
  if (metrics.innerOverflow > 4) {
    // 七中心壳主区是内部滚动容器，document 本身不溢出；用同宽更高视口让
    // 内部滚动区完整展开后存 fullPage（不改样式/不裁切，保留导航）。
    const viewport = page.viewportSize();
    if (!viewport) return false;
    const extra = Math.min(metrics.innerOverflow, 6000);
    await page.setViewportSize({
      width: viewport.width,
      height: viewport.height + extra,
    });
    await page.waitForTimeout(150);
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.screenshot({ path: absPath, fullPage: true });
    await page.setViewportSize(viewport);
    return true;
  }
  return false;
}

export function runReportPath(phase: "before" | "after"): string {
  // `NAV_UI_RUN_FILE` 可把本轮运行记录写到独立文件（如 `run-v13-before.json`），
  // 不覆盖既有批次的运行记录（任务书：不得覆盖旧证据）。
  const override = process.env.NAV_UI_RUN_FILE;
  if (override) return resolve(UI_DIR, override);
  return resolve(UI_DIR, `run-${phase}.json`);
}

export function readRunReport(phase: "before" | "after"): RunReport | null {
  const path = runReportPath(phase);
  if (!existsSync(path)) return null;
  return JSON.parse(readFileSync(path, "utf8")) as RunReport;
}

export function writeRunReport(report: RunReport): void {
  report.updatedAt = new Date().toISOString();
  writeFileSync(runReportPath(report.phase), JSON.stringify(report, null, 2), "utf8");
}

export function initRunReport(env: RunEnv, navApiStatus: number, nav: NavigationConfig): RunReport {
  const existing = readRunReport(env.phase);
  if (existing && existing.sha === env.sha && existing.baseUrl === env.baseUrl) {
    return {
      ...existing,
      navApiStatus,
      authorizedCenters: authorizedCenterCodes(nav),
      authorizedLeafCount: authorizedLeafCodes(nav).size,
    };
  }
  return {
    schema: "nav-ui-run/v1",
    phase: env.phase,
    sha: env.sha,
    baseUrl: env.baseUrl,
    startedAt: new Date().toISOString(),
    updatedAt: new Date().toISOString(),
    navApiStatus,
    authorizedCenters: authorizedCenterCodes(nav),
    authorizedLeafCount: authorizedLeafCodes(nav).size,
    rows: {},
  };
}

export function recordRow(report: RunReport, row: RunRowResult): void {
  report.rows[row.id] = row;
  writeRunReport(report);
}

export { blockedError };
