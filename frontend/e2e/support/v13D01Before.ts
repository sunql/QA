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

export const SHA = process.env.NAV_UI_SHA ?? "nosha";

/** Playwright storageState 的解析后类型（storageState() 是方法，不是值）。 */
export type StorageState = Awaited<ReturnType<BrowserContext["storageState"]>>;
export type LoginSession = Awaited<ReturnType<typeof loginRealAndCaptureNav>>;
export const STEP = process.env.NAV_UI_D01_STEP ?? "main";
/** 文件名里的阶段段（`V31_<场景>_<视口>_<token>_<sha>.png`）。 */
export const SHOT_TOKEN = process.env.NAV_UI_SHOT_TOKEN ?? "before";
/** 运行记录里的阶段字段。 */
export const PHASE = process.env.NAV_UI_PHASE === "after" ? "after" : "before";
export const SHOTS_DIR = (
  process.env.NAV_UI_SHOTS_DIR ?? `shots/v13-${SHOT_TOKEN}`
).replace(/\/+$/, "");
export const RUN_FILE = resolve(
  UI_DIR,
  process.env.NAV_UI_RUN_FILE ?? `run-v13-${SHOT_TOKEN}.json`,
);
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

/** 真实计算样式实测（只读，不改 DOM）。 */
export async function measure(page: Page): Promise<Record<string, unknown>> {
  return page.evaluate(() => {
    const pick = <T extends Element>(selector: string): T | null =>
      document.querySelector<T>(selector);
    const rectOf = (el: Element | null): Record<string, number> | null =>
      el
        ? {
            width: Math.round(el.getBoundingClientRect().width * 100) / 100,
            height: Math.round(el.getBoundingClientRect().height * 100) / 100,
            top: Math.round(el.getBoundingClientRect().top * 100) / 100,
            left: Math.round(el.getBoundingClientRect().left * 100) / 100,
          }
        : null;
    // getPropertyValue 只认 CSS 连字符写法 ⇒ camelCase 属性名统一转 kebab-case。
    const toCssName = (prop: string): string =>
      prop.replace(/[A-Z]/g, (char) => `-${char.toLowerCase()}`);
    const styleOf = (
      el: Element | null,
      props: string[],
    ): Record<string, string> | null => {
      if (!el) return null;
      const computed = getComputedStyle(el);
      const out: Record<string, string> = {};
      for (const prop of props) {
        out[prop] = computed.getPropertyValue(toCssName(prop)).trim();
      }
      return out;
    };
    const textProps = [
      "fontSize",
      "fontWeight",
      "lineHeight",
      "color",
      "backgroundColor",
    ];

    const topbar = pick('[data-testid="center-topbar"]');
    const rail = pick('[data-testid="center-rail"]');
    const railActive = pick('[data-testid="center-rail"] button[data-active="true"]');
    const railNormal = pick(
      '[data-testid="center-rail"] button:not([data-active="true"])',
    );
    // ⚠️ 必须限定直接子级：antd 图标自身是 <span class="anticon">，
    //    不限定时会命中图标容器（22px）而不是文字标签。
    const railLabelOf = (el: Element | null): Element | null =>
      el ? el.querySelector(":scope > span:last-of-type") : null;
    const secondary = pick('[data-testid="center-secondary"]');
    const secondaryTitle = pick('[data-testid="center-secondary-title"]');
    const groupHeader = pick('[data-nav-group="group.data.business.architecture"]');
    const groupLabel = groupHeader
      ? groupHeader.querySelector("span")
      : null;
    const activeLeaf = pick('[data-nav-item="item.businessObjects"]');
    const pageHeader = pick('[data-testid="page-header"]');
    const pageTitle = pick('[data-testid="page-header"] h1');
    const grid = pick('[data-testid="ont01-card-grid"]');
    const firstCard = pick('[data-testid^="ont01-card-item-"]');
    const cardName = pick('[data-testid^="ont01-link-"]');
    const cardStatusTag = pick('[data-testid^="ont01-card-status-"] .ant-tag');
    // 卡片正文/辅助排版测点（对应 UI-V15-A §5.4 第 27/28/37/46 行）。
    // CSS Module 类名会被哈希 ⇒ 一律用 data-testid + 元素位置定位，不依赖类名。
    const cardNameText = cardName
      ? cardName.querySelector(":scope > span:first-of-type")
      : null;
    const cardCodeText = cardName
      ? cardName.querySelector(":scope > span:last-of-type")
      : null;
    const cardDomain = pick('[data-testid^="ont01-card-domain-"]');
    const cardDescription = pick('[data-testid^="ont01-card-description-"]');
    const cardResponsibility = pick('[data-testid^="ont01-card-responsibility-"]');
    const cardIcon = pick('[data-testid^="ont01-card-icon-"]');
    // 只取 antd 输入框（Select 的隐藏 input 也带 placeholder，会误命中）。
    const toolbarSearch = pick('[data-testid="page-header"] input.ant-input');
    // 圆角画在 affix 包装层（antd v5 allowClear）⇒ 圆角必须量包装层，不是内层 input。
    const toolbarSearchInput = pick('[data-testid="bizobj-search"]');
    const toolbarSearchWrapper = (
      toolbarSearchInput?.closest(".ant-input-affix-wrapper") ?? null
    ) as HTMLElement | null;
    const toolbarRows = Array.from(
      document.querySelectorAll('[data-testid="bizobj-toolbar-row"]'),
    );
    const secondarySearch = pick('[data-testid="center-secondary-search"]');
    const perspectiveSwitch = pick('[data-testid="perspective-switch"]');
    const pagePerspectiveSwitch = pick('[data-testid="nav05-perspective-switcher"]');
    const workspace = pick('[data-testid="center-workspace"]');
    const workspaceScroll = pick('[data-testid="center-workspace-scroll"]');

    const gridStyle = grid ? getComputedStyle(grid) : null;
    const cardStyle = firstCard ? getComputedStyle(firstCard) : null;
    const cardRect = firstCard?.getBoundingClientRect() ?? null;
    const headerRect = pageHeader?.getBoundingClientRect() ?? null;
    const secondaryRect = secondary?.getBoundingClientRect() ?? null;

    return {
      topbar: {
        rect: rectOf(topbar),
        style: styleOf(topbar, [
          "height",
          "backgroundColor",
          "borderRadius",
          "boxShadow",
          "borderBottom",
        ]),
      },
      rail: {
        rect: rectOf(rail),
        style: styleOf(rail, ["width", "backgroundColor"]),
        activeItem: {
          rect: rectOf(railActive),
          style: styleOf(railActive, [
            "backgroundColor",
            "color",
            "borderRadius",
            "width",
            "height",
          ]),
          labelStyle: styleOf(railLabelOf(railActive), textProps),
        },
        normalItem: {
          style: styleOf(railNormal, ["backgroundColor", "color"]),
          labelStyle: styleOf(railLabelOf(railNormal), textProps),
        },
      },
      secondary: {
        rect: rectOf(secondary),
        style: styleOf(secondary, ["backgroundColor", "width"]),
        titleStyle: styleOf(secondaryTitle, textProps),
        groupLabelStyle: styleOf(groupLabel, textProps),
        activeLeafStyle: styleOf(activeLeaf, textProps),
      },
      workspace: {
        rect: rectOf(workspace),
        scrollRect: rectOf(workspaceScroll),
        contentLeftGap:
          headerRect && secondaryRect
            ? Math.round((headerRect.left - secondaryRect.right) * 100) / 100
            : null,
        contentTopGap:
          headerRect && workspace
            ? Math.round(
                (headerRect.top - workspace.getBoundingClientRect().top) * 100,
              ) / 100
            : null,
      },
      pageHeader: {
        titleStyle: styleOf(pageTitle, textProps),
        rect: rectOf(pageHeader),
      },
      perspectiveSwitch: {
        secondaryCount: document.querySelectorAll('[data-testid="perspective-switch"]').length,
        pageCount: document.querySelectorAll(
          '[data-testid="nav05-perspective-switcher"]',
        ).length,
        secondaryRect: rectOf(perspectiveSwitch),
        pageRect: rectOf(pagePerspectiveSwitch),
      },
      search: {
        toolbar: {
          rect: rectOf(toolbarSearch),
          style: styleOf(toolbarSearch, [
            "borderRadius",
            "width",
            "fontSize",
          ]),
          wrapper: {
            rect: rectOf(toolbarSearchWrapper),
            style: styleOf(toolbarSearchWrapper, [
              "borderRadius",
              "width",
              "fontSize",
              "height",
            ]),
          },
        },
        secondary: {
          rect: rectOf(secondarySearch),
          style: styleOf(secondarySearch, ["borderRadius", "width"]),
        },
      },
      toolbar: {
        rowCount: toolbarRows.length,
        rowHeights: toolbarRows.map((row) =>
          Math.round(row.getBoundingClientRect().height * 100) / 100,
        ),
        rowFlexWrap: toolbarRows.map(
          (row) => getComputedStyle(row).flexWrap,
        ),
      },
      toasts: {
        // 全局错误提示条数（DEV-16：改前 13 条堆叠满屏 ⇒ 改后应为 1 条单槽位）。
        count: document.querySelectorAll(".ant-message-notice").length,
        texts: Array.from(
          document.querySelectorAll(".ant-message-notice-content"),
        ).map((node) => (node.textContent ?? "").trim()),
      },
      a11y: {
        // 触控目标（视觉标准「触控目标建议 44px」）与键盘可达（role/tabIndex）。
        topbarMenuButton: {
          rect: rectOf(pick('[data-testid="center-menu-button"]')),
          style: styleOf(pick('[data-testid="center-menu-button"]'), [
            "width",
            "height",
          ]),
        },
        firstCard: {
          role: firstCard?.getAttribute("role") ?? null,
          tabIndex: firstCard?.getAttribute("tabindex") ?? null,
        },
      },
      cards: {
        count: document.querySelectorAll('[data-testid^="ont01-card-item-"]').length,
        gridGap: gridStyle ? gridStyle.gap : null,
        gridColumns: gridStyle ? gridStyle.gridTemplateColumns : null,
        first: {
          rect: rectOf(firstCard),
          border: cardStyle?.border ?? null,
          borderColor: cardStyle?.borderColor ?? null,
          borderRadius: cardStyle?.borderRadius ?? null,
          boxShadow: cardStyle?.boxShadow ?? null,
          backgroundColor: cardStyle?.backgroundColor ?? null,
          topViewport:
            cardRect === null
              ? null
              : Math.round(cardRect.top * 100) / 100,
          topFromDocumentTop:
            cardRect === null
              ? null
              : Math.round((cardRect.top + window.scrollY) * 100) / 100,
        },
        nameStyle: styleOf(cardName, textProps),
        cardTypography: {
          icon: styleOf(cardIcon, textProps),
          name: styleOf(cardNameText, textProps),
          code: styleOf(cardCodeText, textProps),
          domain: styleOf(cardDomain, textProps),
          responsibility: styleOf(cardResponsibility, textProps),
          description: styleOf(cardDescription, textProps),
        },
        statusTagStyle: styleOf(cardStatusTag, [
          "color",
          "backgroundColor",
          "borderColor",
          "fontSize",
        ]),
      },
    };
  });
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
    results.push({
      scenario: "failure_retry",
      ...(await captureAfter(
        page,
        "retry",
        "1440x900",
        async () => {
          await alert.waitFor({ state: "visible" });
        },
        "后端真实断开后重载 ⇒ 导航加载失败（带「重试」按钮的真实错误态）",
      )),
    });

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
