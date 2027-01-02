/**
 * NAV-F03 交互补验共享定义与基础设施（非 spec，不被 vitest 收集）。
 *
 * 纪律：只访问真实前端与真实后端，禁止 page.route / mock / 静态 HTML / 改 DOM。
 * 凭据只从环境变量读取，结果文件不落口令。19 场景 × 2 视口定义在此单点维护。
 */
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import type { Browser, BrowserContext, Page } from "@playwright/test";

const HERE = dirname(fileURLToPath(import.meta.url));
export const REPO_ROOT = resolve(HERE, "..", "..", "..");
export const EVIDENCE_DIR = resolve(
  REPO_ROOT,
  process.env.NAV_F03_EVIDENCE_DIR ?? "docs/nav/evidence/NAV-F03",
);
export const SHOTS_DIR = resolve(EVIDENCE_DIR, "shots");
export const RESULTS_FILE = resolve(EVIDENCE_DIR, "run-results.json");

export type Perspective = "business" | "technical" | "default";

export interface ScenarioDef {
  id: string;
  name: string;
  path: string;
  perspective: Perspective;
  hidden: boolean;
  code: string;
  checkKind: "app-entry" | "field-filter-detail";
}

export interface ViewportDef {
  label: string;
  width: number;
  height: number;
}

export type RowStatus =
  | "pass"
  | "fail"
  | "pending_f06"
  | "pending_signoff"
  | "blocked";

export interface StepLog {
  step: string;
  detail?: string;
  url?: string;
  at: string;
}

export interface AssertionResult {
  name: string;
  expected: string;
  actual: string;
  pass: boolean;
}

export interface Defect {
  summary: string;
  minimalPath: string;
  expected: string;
  actual: string;
  owner: string;
}

export interface RowResult {
  scenario: string;
  name: string;
  path: string;
  perspective: Perspective;
  viewport: string;
  identity: string;
  hidden: boolean;
  status: RowStatus;
  f06Pending: boolean;
  signoffPending: boolean;
  startingState: string;
  steps: StepLog[];
  assertions: AssertionResult[];
  urls: Record<string, string>;
  readings: Record<string, unknown>;
  notes: string[];
  defects: Defect[];
  screenshots: string[];
  startedAt: string;
  finishedAt: string;
}

export interface Creds {
  username: string;
  password: string;
}

export const VIEWPORTS: readonly ViewportDef[] = [
  { label: "1440x900", width: 1440, height: 900 },
  { label: "1920x1080", width: 1920, height: 1080 },
];

export const SCENARIOS: readonly ScenarioDef[] = [
  { id: "V11", name: "Agent 注册/管理", path: "/agents", perspective: "default", hidden: false, code: "item.agents", checkKind: "app-entry" },
  { id: "V12", name: "Agent 运行", path: "/agents/run", perspective: "default", hidden: false, code: "item.agentRuntime", checkKind: "app-entry" },
  { id: "V13", name: "Agent 编排", path: "/agent-orchestrations", perspective: "default", hidden: false, code: "item.agentOrchestration", checkKind: "app-entry" },
  { id: "V14", name: "Agent 任务", path: "/agent-tasks", perspective: "default", hidden: false, code: "item.agentTasks", checkKind: "app-entry" },
  { id: "V15", name: "研究分析", path: "/research", perspective: "default", hidden: true, code: "item.researchSession", checkKind: "app-entry" },
  { id: "V16", name: "研究对比", path: "/research/compare", perspective: "default", hidden: true, code: "item.researchCompare", checkKind: "app-entry" },
  { id: "V30", name: "业务域管理", path: "/data-domains", perspective: "business", hidden: false, code: "item.dataDomains", checkKind: "field-filter-detail" },
  { id: "V33", name: "指标治理", path: "/kpi-governance", perspective: "business", hidden: true, code: "item.kpiGovernance", checkKind: "field-filter-detail" },
  { id: "V35", name: "本地数据初始化", path: "/local-import", perspective: "technical", hidden: false, code: "item.localImport", checkKind: "field-filter-detail" },
  { id: "V37", name: "本体属性管理", path: "/ontology-properties", perspective: "technical", hidden: false, code: "item.ontologyProperties", checkKind: "field-filter-detail" },
  { id: "V38", name: "本体发现", path: "/discovery-review", perspective: "technical", hidden: false, code: "item.discoveryReview", checkKind: "field-filter-detail" },
  { id: "V39", name: "语义发布", path: "/semantic-release", perspective: "technical", hidden: false, code: "item.semanticRelease", checkKind: "field-filter-detail" },
  { id: "V40", name: "Feature 目录", path: "/features", perspective: "technical", hidden: false, code: "item.features", checkKind: "field-filter-detail" },
  { id: "V41", name: "编码映射", path: "/entity-mapping", perspective: "technical", hidden: false, code: "item.entityMapping", checkKind: "field-filter-detail" },
  { id: "V42", name: "Feature 规则", path: "/admin/feature-rules", perspective: "technical", hidden: false, code: "item.adminFeatureRules", checkKind: "field-filter-detail" },
  { id: "V43", name: "数据质量管理", path: "/data-quality", perspective: "technical", hidden: false, code: "item.dataQuality", checkKind: "field-filter-detail" },
  { id: "V44", name: "规则参数", path: "/data-quality/rule-params", perspective: "technical", hidden: true, code: "item.dataQualityRuleParams", checkKind: "field-filter-detail" },
  { id: "V45", name: "质量生成", path: "/data-quality/generate", perspective: "technical", hidden: true, code: "item.dataQualityGenerate", checkKind: "field-filter-detail" },
  { id: "V46", name: "质量报告", path: "/data-quality/reports", perspective: "technical", hidden: true, code: "item.dataQualityReport", checkKind: "field-filter-detail" },
];

export function scenarioById(id: string): ScenarioDef {
  const found = SCENARIOS.find((item) => item.id === id);
  if (!found) throw new Error(`未知场景 ${id}`);
  return found;
}

export function baseUrl(): string {
  return (process.env.NAV_UI_BASE_URL ?? "http://127.0.0.1:5224").replace(/\/$/, "");
}

export function apiBaseUrl(): string {
  return (process.env.NAV_F03_API_BASE_URL ?? "http://127.0.0.1:8074").replace(/\/$/, "");
}

export function readAdminCreds(): Creds {
  const username = process.env.NAV_UI_USERNAME ?? "";
  const password = process.env.NAV_UI_PASSWORD ?? "";
  if (!username || !password) {
    throw new Error("BLOCKED: 缺少环境变量 NAV_UI_USERNAME / NAV_UI_PASSWORD");
  }
  return { username, password };
}

export function readRoleCreds(role: "BUSINESS" | "TECHNICAL" | "NOAUTH"): Creds | null {
  const username = process.env[`NAV_UI_${role}_USERNAME`] ?? "";
  const password = process.env[`NAV_UI_${role}_PASSWORD`] ?? "";
  if (!username || !password) return null;
  return { username, password };
}

export type IdentityRole = "admin" | "business" | "technical" | "noauth";

export interface OpenedPage {
  context: BrowserContext;
  page: Page;
  identity: string;
}

const storageCache = new Map<string, Awaited<ReturnType<BrowserContext["storageState"]>>>();

function credsFor(role: IdentityRole): Creds {
  if (role === "admin") return readAdminCreds();
  const creds = readRoleCreds(role.toUpperCase() as "BUSINESS" | "TECHNICAL" | "NOAUTH");
  if (!creds) throw new Error(`BLOCKED: 缺少 ${role} 身份环境变量`);
  return creds;
}

export function identityLabel(role: IdentityRole, creds: Creds): string {
  const kind =
    role === "admin" ? "合成admin" : role === "business" ? "合成业务视角" : role === "technical" ? "合成技术视角" : "合成无授权";
  return `${kind}（${creds.username}）`;
}

async function storageFor(role: IdentityRole, creds: Creds): Promise<Awaited<ReturnType<BrowserContext["storageState"]>>> {
  const key = `${baseUrl()}|${role}|${creds.username}`;
  const cached = storageCache.get(key);
  if (cached) return cached;
  const browser = sharedBrowser;
  if (!browser) throw new Error("browser 未初始化");
  const context = await browser.newContext({
    baseURL: baseUrl(),
    viewport: { width: 1440, height: 900 },
    locale: "zh-CN",
    colorScheme: "light",
    deviceScaleFactor: 1,
  });
  try {
    const page = await context.newPage();
    await page.goto("/login", { waitUntil: "domcontentloaded" });
    await page.locator('input[autocomplete="username"]').fill(creds.username);
    await page.locator('input[autocomplete="current-password"]').fill(creds.password);
    await page.locator('button[type="submit"]').click();
    await page.waitForURL((url) => !url.pathname.startsWith("/login"), { timeout: 20_000 });
    if (page.url().includes("/change-password")) {
      throw new Error("BLOCKED: 登录身份 must_change_password=true");
    }
    await page.locator('[data-testid="center-workspace"]').waitFor({ state: "visible", timeout: 20_000 });
    const state = await context.storageState();
    storageCache.set(key, state);
    return state;
  } finally {
    await context.close();
  }
}

let sharedBrowser: Browser | null = null;

export function bindBrowser(browser: Browser): void {
  sharedBrowser = browser;
}

export async function openPage(role: IdentityRole, viewport: ViewportDef): Promise<OpenedPage> {
  const creds = credsFor(role);
  const state = await storageFor(role, creds);
  const browser = sharedBrowser;
  if (!browser) throw new Error("browser 未初始化");
  const context = await browser.newContext({
    baseURL: baseUrl(),
    storageState: state,
    viewport: { width: viewport.width, height: viewport.height },
    locale: "zh-CN",
    colorScheme: "light",
    deviceScaleFactor: 1,
  });
  const page = await context.newPage();
  page.setDefaultTimeout(12_000);
  await page.goto("/home", { waitUntil: "domcontentloaded" });
  await page.locator('[data-testid="center-workspace"]').waitFor({ state: "visible", timeout: 20_000 }).catch(() => undefined);
  await waitForStable(page);
  return { context, page, identity: identityLabel(role, creds) };
}

export function newRowResult(scenario: ScenarioDef, viewport: ViewportDef, identity: string): RowResult {
  return {
    scenario: scenario.id,
    name: scenario.name,
    path: scenario.path,
    perspective: scenario.perspective,
    viewport: viewport.label,
    identity,
    hidden: scenario.hidden,
    status: "blocked",
    f06Pending: scenario.hidden,
    signoffPending: false,
    startingState: "仅 D04 渲染图，无交互证据（本包补交互实测）",
    steps: [],
    assertions: [],
    urls: {},
    readings: {},
    notes: [],
    defects: [],
    screenshots: [],
    startedAt: new Date().toISOString(),
    finishedAt: "",
  };
}

export function addStep(result: RowResult, step: string, detail?: string, url?: string): void {
  result.steps.push({ step, detail, url, at: new Date().toISOString() });
}

export function check(
  result: RowResult,
  name: string,
  expected: string,
  actual: string,
  pass: boolean,
): boolean {
  result.assertions.push({ name, expected, actual, pass });
  return pass;
}

export function addNote(result: RowResult, note: string): void {
  result.notes.push(note);
}

export function writeResult(result: RowResult): void {
  mkdirSync(EVIDENCE_DIR, { recursive: true });
  let all: Record<string, RowResult> = {};
  if (existsSync(RESULTS_FILE)) {
    try {
      all = JSON.parse(readFileSync(RESULTS_FILE, "utf8")) as Record<string, RowResult>;
    } catch {
      all = {};
    }
  }
  all[`${result.scenario}_${result.viewport}`] = result;
  writeFileSync(RESULTS_FILE, `${JSON.stringify(all, null, 2)}\n`, "utf8");
}

export function finalizeResult(result: RowResult): RowResult {
  const finished = { ...result, finishedAt: new Date().toISOString() };
  const failed = finished.assertions.filter((item) => !item.pass);
  if (failed.length > 0) {
    finished.status = "fail";
    finished.defects = failed.map((item) => ({
      summary: `${finished.scenario} ${item.name} 断言失败`,
      minimalPath: `${finished.viewport} ${finished.path}`,
      expected: item.expected,
      actual: item.actual,
      owner: "A/C（待主控分派）",
    }));
  } else if (finished.hidden) {
    finished.status = "pending_f06";
    finished.f06Pending = true;
  } else if (finished.signoffPending) {
    finished.status = "pending_signoff";
  } else {
    finished.status = "pass";
  }
  writeResult(finished);
  return finished;
}

// ---------- 页面等待与真实导航 ----------

export async function waitForStable(page: Page, timeout = 20_000): Promise<void> {
  await page
    .waitForFunction(
      () =>
        !document.querySelector(
          '[data-testid="center-loading"], .ant-skeleton-active, .ant-spin-spinning',
        ),
      undefined,
      { timeout },
    )
    .catch(() => undefined);
  await page.evaluate(async () => {
    if (document.fonts && document.fonts.ready) await document.fonts.ready;
  });
  await page.waitForTimeout(450);
}

export async function waitForShell(page: Page, timeout = 20_000): Promise<void> {
  await page
    .waitForFunction(() => !document.querySelector('[data-testid="center-loading"]'), undefined, { timeout })
    .catch(() => undefined);
  await page.locator('[data-testid="center-workspace"]').waitFor({ state: "visible", timeout });
}

export async function gotoPath(page: Page, path: string): Promise<void> {
  await page.goto(path, { waitUntil: "domcontentloaded" });
  await waitForShell(page);
  await waitForStable(page);
}

export interface NavLeaf {
  code: string;
  path: string | null;
  presentationId: string | null;
  aliasOf: string | null;
  labelKey: string | null;
  placement: string | null;
  perspective: string | null;
}

export interface NavSnapshot {
  status: number;
  body: Record<string, unknown> | null;
  leaves: NavLeaf[];
}

interface RawNavNode {
  kind?: string;
  code?: string;
  path?: string | null;
  presentationId?: string | null;
  aliasOf?: string | null;
  labelKey?: string | null;
  placement?: string | null;
  presentations?: Array<{ perspective?: string | null; canonical?: boolean; id?: string }>;
  children?: RawNavNode[];
}

export async function fetchNav(page: Page): Promise<NavSnapshot> {
  const apiUrl = `${apiBaseUrl()}/api/v1/menu-config/navigation`;
  const raw = await page.evaluate(async (url: string) => {
    let token: string | null = null;
    try {
      const stored = window.localStorage.getItem("qa-system-auth");
      if (stored) {
        const parsed = JSON.parse(stored) as { state?: { token?: string | null } };
        token = parsed.state?.token ?? null;
      }
    } catch {
      token = null;
    }
    const headers: Record<string, string> = {};
    if (token) headers.Authorization = `Bearer ${token}`;
    const resp = await fetch(url, { headers });
    let body: unknown = null;
    try {
      body = await resp.json();
    } catch {
      body = null;
    }
    return { status: resp.status, body };
  }, apiUrl);
  const body = (raw.body as Record<string, unknown> | null) ?? null;
  return { status: raw.status, body, leaves: flattenNavLeaves(body) };
}

export function flattenNavLeaves(body: Record<string, unknown> | null): NavLeaf[] {
  if (!body) return [];
  const leaves: NavLeaf[] = [];
  const visit = (node: unknown): void => {
    if (!node || typeof node !== "object") return;
    if (Array.isArray(node)) {
      for (const item of node) visit(item);
      return;
    }
    const record = node as RawNavNode;
    if (record.kind === "page" && typeof record.code === "string") {
      const canonical = (record.presentations ?? []).find((item) => item.canonical);
      const perspective = canonical?.perspective ?? (record.presentations ?? [])[0]?.perspective ?? null;
      leaves.push({
        code: record.code,
        path: record.path ?? null,
        presentationId: record.presentationId ?? null,
        aliasOf: record.aliasOf ?? null,
        labelKey: record.labelKey ?? null,
        placement: record.placement ?? null,
        perspective,
      });
    }
    for (const key of ["centers", "utilities", "children"]) {
      const child = (record as Record<string, unknown>)[key];
      if (child) visit(child);
    }
  };
  for (const key of ["centers", "utilities", "children"]) {
    const child = body[key as keyof typeof body];
    if (child) visit(child);
  }
  if (leaves.length === 0) visit(body);
  return leaves;
}

export function countNavCode(nav: NavSnapshot, code: string): number {
  return nav.leaves.filter((leaf) => leaf.code === code || leaf.aliasOf === code).length;
}

// ---------- DOM 读数 ----------

export interface SecondaryNavItem {
  code: string;
  label: string;
  current: boolean;
}

export interface PageSnapshot {
  url: string;
  centerCode: string | null;
  centerTitle: string | null;
  h2: string[];
  h3: string[];
  cardTitles: string[];
  alerts: string[];
  tableHeaders: string[];
  tableRows: number;
  emptyText: string | null;
  activeTab: string | null;
  perspectiveSwitch: string[];
  secondaryNav: SecondaryNavItem[];
  secondaryGroups: string[];
  testids: string[];
  bodySample: string;
}

export async function readSnapshot(page: Page): Promise<PageSnapshot> {
  return page.evaluate(() => {
    const workspace =
      document.querySelector('[data-testid="center-workspace-scroll"]') ??
      document.querySelector('[data-testid="center-workspace"]') ??
      document.body;
    const activePane =
      workspace.querySelector(".ant-tabs-tabpane-active") ?? workspace;
    const textOf = (node: Element | null): string =>
      (node?.textContent ?? "").replace(/\s+/g, " ").trim();
    const visible = (node: Element): boolean => {
      const rect = node.getBoundingClientRect();
      return rect.width > 0 && rect.height > 0;
    };
    const headers = Array.from(activePane.querySelectorAll("thead th"))
      .filter(visible)
      .map((node) => textOf(node))
      .filter(Boolean);
    const rows = Array.from(activePane.querySelectorAll("tbody tr"))
      .filter(visible)
      .filter((row) => !row.classList.contains("ant-table-measure-row"))
      .filter((row) => !row.classList.contains("ant-table-placeholder"))
      .filter((row) => !row.textContent?.includes("暂无数据"));
    const emptyNode = activePane.querySelector(".ant-empty-description, .ant-empty-normal");
    const secondary = document.querySelector('[data-testid="center-secondary"]');
    const perspectiveButtons = Array.from(
      document.querySelectorAll('[data-testid="perspective-switch"] button, [data-testid="perspective-switch"] .ant-segmented-item'),
    )
      .filter(visible)
      .map((node) => textOf(node))
      .filter(Boolean);
    return {
      url: location.pathname + location.search,
      centerCode: secondary?.getAttribute("data-center") ?? null,
      centerTitle: textOf(document.querySelector('[data-testid="center-secondary-title"]')) || null,
      h2: Array.from(activePane.querySelectorAll("h2")).filter(visible).map((node) => textOf(node)).filter(Boolean),
      h3: Array.from(activePane.querySelectorAll("h3")).filter(visible).map((node) => textOf(node)).filter(Boolean),
      cardTitles: Array.from(activePane.querySelectorAll(".ant-card-head-title, .ant-descriptions-title"))
        .filter(visible)
        .map((node) => textOf(node))
        .filter(Boolean),
      alerts: Array.from(activePane.querySelectorAll(".ant-alert")).filter(visible).map((node) => textOf(node)).filter(Boolean),
      tableHeaders: headers,
      tableRows: rows.length,
      emptyText: textOf(emptyNode) || null,
      activeTab: textOf(activePane.querySelector(".ant-tabs-tab-active") ?? document.querySelector(".ant-tabs-tab-active")) || null,
      perspectiveSwitch: perspectiveButtons,
      secondaryNav: Array.from(
        document.querySelectorAll('[data-testid="center-secondary"] [data-nav-item]'),
      )
        .filter(visible)
        .map((node) => ({
          code: node.getAttribute("data-nav-item") ?? "",
          label: textOf(node),
          current: node.getAttribute("aria-current") === "page",
        })),
      secondaryGroups: Array.from(
        document.querySelectorAll('[data-testid="center-secondary"] [data-nav-group]'),
      )
        .filter(visible)
        .map((node) => textOf(node))
        .filter(Boolean),
      testids: Array.from(activePane.querySelectorAll("[data-testid]")).map(
        (node) => node.getAttribute("data-testid") ?? "",
      ),
      bodySample: textOf(document.body).slice(0, 600),
    };
  });
}

export function duplicateSecondaryItems(items: SecondaryNavItem[]): string[] {
  const seen = new Map<string, number>();
  for (const item of items) {
    const key = `${item.code}|${item.label}`;
    seen.set(key, (seen.get(key) ?? 0) + 1);
  }
  return [...seen.entries()].filter(([, count]) => count > 1).map(([key]) => key);
}

export async function directoryCounts(
  page: Page,
  code: string,
): Promise<{ cards: number; openButtons: number }> {
  const cards = await page.locator(`[data-testid="application-directory-entry-${code}"]`).count();
  const openButtons = await page
    .locator(`[data-testid="application-directory-entry-open-${code}"]`)
    .count();
  return { cards, openButtons };
}

export async function screenshotRow(
  page: Page,
  result: RowResult,
  tag: string,
): Promise<void> {
  mkdirSync(SHOTS_DIR, { recursive: true });
  const file = `${result.scenario}_${result.viewport}_${tag}.png`;
  const abs = resolve(SHOTS_DIR, file);
  await page.screenshot({ path: abs, fullPage: false });
  result.screenshots.push(`docs/nav/evidence/NAV-F03/shots/${file}`);
}

// ---------- 交互辅助 ----------

export async function closeOverlay(page: Page): Promise<void> {
  const closeBtn = page.locator(".ant-modal-close:visible, .ant-drawer-close:visible").last();
  if ((await closeBtn.count()) > 0) {
    await closeBtn.click({ timeout: 3000 }).catch(async () => {
      await page.keyboard.press("Escape");
    });
  } else {
    await page.keyboard.press("Escape");
  }
  await page.waitForTimeout(600);
  if ((await hasVisibleModal(page)) || (await hasVisibleDrawer(page))) {
    await page.keyboard.press("Escape");
    await page.waitForTimeout(400);
  }
}

export async function hasVisibleModal(page: Page): Promise<boolean> {
  return page.locator(".ant-modal-content:visible").count().then((count) => count > 0);
}

export async function hasVisibleDrawer(page: Page): Promise<boolean> {
  return page.locator(".ant-drawer-content:visible").count().then((count) => count > 0);
}

export async function overlayTitle(page: Page): Promise<string> {
  const modalTitle = page.locator(".ant-modal-content:visible .ant-modal-title").last();
  if ((await modalTitle.count()) > 0) {
    return (await modalTitle.innerText().catch(() => "")).trim();
  }
  const drawerTitle = page.locator(".ant-drawer-content:visible .ant-drawer-title").last();
  if ((await drawerTitle.count()) > 0) {
    return (await drawerTitle.innerText().catch(() => "")).trim();
  }
  return "";
}

export async function openAntSelect(page: Page, locator: ReturnType<Page["locator"]>): Promise<string[]> {
  await locator.scrollIntoViewIfNeeded().catch(() => undefined);
  await locator.click();
  const dropdown = page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden)").last();
  await dropdown.waitFor({ state: "visible", timeout: 8000 });
  const options = dropdown.locator(".ant-select-item-option");
  await options.first().waitFor({ state: "visible", timeout: 8000 }).catch(() => undefined);
  return options.allTextContents();
}

export async function pickDropdownOption(page: Page, text?: string, index = 0): Promise<string> {
  const dropdown = page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden)").last();
  const options = dropdown.locator(".ant-select-item-option");
  if (text) {
    const target = options.filter({ hasText: text }).first();
    await target.click();
    return (await target.innerText()).trim();
  }
  const chosen = options.nth(index);
  const label = (await chosen.innerText()).trim();
  await chosen.click();
  return label;
}

export async function clickButton(page: Page, pattern: RegExp, within = "body"): Promise<void> {
  const scope = within === "body" ? page : page.locator(within);
  await scope.getByRole("button", { name: pattern }).first().click();
}

export function logDefectNote(result: RowResult, note: string): void {
  result.notes.push(note);
}
