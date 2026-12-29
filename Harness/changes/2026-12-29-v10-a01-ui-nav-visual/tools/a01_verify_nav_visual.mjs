#!/usr/bin/env node
/**
 * V1.0 A01 · 全局导航 / 视觉 / 权限 / 开关 实测采集器（真实浏览器 + 真实后端 + 隔离 PG）。
 *
 * 纪律：
 * - 不拦截 /api/v1（无 mock）；不造静态 HTML；不改 DOM。
 * - 口令只经环境变量传入（不写日志、不写 JSON）。
 * - 输出：metrics JSON + 1440×900 原图（整页）到 A01_OUT_DIR。
 *
 * 环境变量：
 *   A01_BASE_URL                 隔离前端（默认 http://localhost:5182）
 *   A01_USERNAME                 管理员登录名（默认 d01_admin_a）
 *   A01_PASSWORD                 管理员口令
 *   A01_BUYER_PROC_PASSWORD      d01_buyer_proc 口令（权限反例）
 *   A01_USER_PLAIN_PASSWORD      d01_user_plain 口令（最小权限反例）
 *   A01_LEGAL_PROC_PASSWORD      d01_legal_proc 口令（API 矩阵）
 *   A01_REVIEWER_B_PASSWORD      d01_reviewer_b 口令（API 矩阵）
 *   A01_ADMIN_B_PASSWORD         d01_admin_b 口令（API 矩阵）
 *   A01_LEGACY_BASE_URL          可选：ENABLE_NAV_CENTERS=false 的旧壳前端入口
 *   A01_OUT_DIR                  输出目录
 *   A01_SHA                      候选短 SHA
 */
import { mkdirSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";

// 从本 worktree 的 frontend/node_modules 解析 Playwright（不写死本机绝对路径）。
const { chromium } = await import(
  new URL("../../../../frontend/node_modules/playwright-core/index.mjs", import.meta.url).href
);

const BASE = (process.env.A01_BASE_URL ?? "http://localhost:5182").replace(/\/$/, "");
const LEGACY_BASE = process.env.A01_LEGACY_BASE_URL?.replace(/\/$/, "") ?? "";
const OUT_DIR = process.env.A01_OUT_DIR;
const SHA = process.env.A01_SHA ?? "nosha";
const ADMIN_USER = process.env.A01_USERNAME ?? "d01_admin_a";
const ADMIN_PW = process.env.A01_PASSWORD ?? "";
if (!OUT_DIR || !ADMIN_PW) {
  console.error("缺少 A01_OUT_DIR / A01_PASSWORD");
  process.exit(2);
}
mkdirSync(OUT_DIR, { recursive: true });

const checks = [];
const evidence = {
  schema: "v10-a01-nav-visual/v1",
  sha: SHA,
  baseUrl: BASE,
  legacyBaseUrl: LEGACY_BASE || null,
  startedAt: new Date().toISOString(),
  browser: null,
  role: ADMIN_USER,
  viewport: "1440x900",
  locale: "zh-CN",
  colorScheme: "light",
  deviceScaleFactor: 1,
  screenshots: [],
  scenarios: {},
};

function check(group, name, pass, detail) {
  checks.push({ group, name, pass: Boolean(pass), detail });
}

async function api(method, path, { token, body, base = BASE } = {}) {
  const headers = { "Content-Type": "application/json" };
  if (token) headers.Authorization = `Bearer ${token}`;
  const resp = await fetch(`${base}${path}`, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const text = await resp.text();
  let json = null;
  try {
    json = JSON.parse(text);
  } catch {
    json = null;
  }
  return { status: resp.status, json, text: text.slice(0, 400) };
}

async function apiLogin(username, password, base = BASE) {
  const res = await api("POST", "/api/v1/auth/login", { body: { username, password }, base });
  if (res.status !== 200 || !res.json?.accessToken) {
    throw new Error(`API 登录失败 ${username}: ${res.status} ${res.text}`);
  }
  return res.json.accessToken;
}

function tokenFromPage(page) {
  return page.evaluate(() => {
    try {
      const raw = localStorage.getItem("qa-system-auth");
      if (!raw) return null;
      return JSON.parse(raw)?.state?.token ?? null;
    } catch {
      return null;
    }
  });
}

async function waitForStable(page, timeout = 20000) {
  await page.waitForFunction(
    () =>
      !document.querySelector(
        '[data-testid="center-loading"], .ant-skeleton-active, .ant-spin-spinning',
      ),
    undefined,
    { timeout },
  );
  await page.evaluate(async () => {
    if (document.fonts?.ready) await document.fonts.ready;
  });
  await page.waitForTimeout(400);
}

async function waitForShell(page) {
  await page.waitForFunction(
    () => !document.querySelector('[data-testid="center-loading"]'),
    undefined,
    { timeout: 20000 },
  );
  await page.locator('[data-testid="center-workspace"]').waitFor({ state: "visible", timeout: 20000 });
}

async function uiLogin(page, username, password) {
  await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded" });
  await page.locator('input[autocomplete="username"]').fill(username);
  await page.locator('input[autocomplete="current-password"]').fill(password);
  await page.locator('button[type="submit"]').click();
  await page.waitForURL((url) => !url.pathname.startsWith("/login"), { timeout: 20000 });
  if (page.url().includes("/change-password")) {
    throw new Error(`身份 ${username} 被强制改密拦截`);
  }
  await waitForShell(page);
  await waitForStable(page);
}

async function newContext(browser) {
  return browser.newContext({
    viewport: { width: 1440, height: 900 },
    locale: "zh-CN",
    colorScheme: "light",
    deviceScaleFactor: 1,
  });
}

async function shot(page, name, fullPage = false) {
  const file = resolve(OUT_DIR, `A01_${name}_${SHA}.png`);
  await page.screenshot({ path: file, fullPage });
  evidence.screenshots.push({ file: file.split("/").slice(-1)[0], fullPage, path: file });
  return file;
}

/** 七中心壳工作区为内部滚动容器：临时加高视口以整页保存长内容（不改样式/不裁切）。 */
async function shotAdminFull(page, name) {
  const innerOverflow = await page.evaluate(() => {
    const el = document.querySelector('[data-testid="center-workspace-scroll"]');
    return el instanceof HTMLElement ? el.scrollHeight - el.clientHeight : 0;
  });
  if (innerOverflow <= 4) {
    return shot(page, name, false);
  }
  const extra = Math.min(innerOverflow, 6000);
  await page.setViewportSize({ width: 1440, height: 900 + extra });
  await page.waitForTimeout(150);
  await page.evaluate(() => window.scrollTo(0, 0));
  const file = await shot(page, name, true);
  await page.setViewportSize({ width: 1440, height: 900 });
  return file;
}

/** 真实计算样式实测（只读；不改 DOM）。 */
async function measurePage(page) {
  return page.evaluate(() => {
    const pick = (selector) => document.querySelector(selector);
    const rectOf = (el) => {
      if (!el) return null;
      const r = el.getBoundingClientRect();
      return {
        width: Math.round(r.width * 100) / 100,
        height: Math.round(r.height * 100) / 100,
        top: Math.round(r.top * 100) / 100,
        left: Math.round(r.left * 100) / 100,
      };
    };
    const toCss = (prop) => prop.replace(/[A-Z]/g, (c) => `-${c.toLowerCase()}`);
    const styleOf = (el, props) => {
      if (!el) return null;
      const cs = getComputedStyle(el);
      const out = {};
      for (const p of props) out[p] = cs.getPropertyValue(toCss(p)).trim();
      return out;
    };
    const textProps = ["fontSize", "fontWeight", "lineHeight", "color", "backgroundColor"];

    const topbar = pick('[data-testid="center-topbar"]');
    const rail = pick('[data-testid="center-rail"]');
    const railButtons = [...document.querySelectorAll("[data-rail-center]")];
    const railActive = pick('[data-testid="center-rail"] button[data-active="true"]');
    const railNormal = pick('[data-testid="center-rail"] button:not([data-active="true"])');
    const railLabelOf = (el) => (el ? el.querySelector(":scope > span:last-of-type") : null);
    const secondary = pick('[data-testid="center-secondary"]');
    const secondaryTitle = pick('[data-testid="center-secondary-title"]');
    const groupHeader = pick('[data-nav-group="group.data.business.architecture"]');
    const groupLabel = groupHeader ? groupHeader.querySelector("span") : null;
    const activeLeaf = pick('[data-nav-item="item.businessObjects"]');
    const pageHeader = pick('[data-testid="page-header"]');
    const pageTitle = pick('[data-testid="page-header"] h1');
    const grid = pick('[data-testid="ont01-card-grid"]');
    const firstCard = pick('[data-testid^="ont01-card-item-"]');
    const cardName = pick('[data-testid^="ont01-link-"]');
    const secondarySearch = pick('[data-testid="center-secondary-search"]');
    const perspectiveSwitch = pick('[data-testid="perspective-switch"]');
    const pagePerspectiveSwitch = pick('[data-testid="nav05-perspective-switcher"]');
    const workspace = pick('[data-testid="center-workspace"]');
    const workspaceScroll = pick('[data-testid="center-workspace-scroll"]');
    const toolbarRow = pick('[data-testid="bizobj-toolbar-row"]');
    const searchInput = pick('[data-testid="bizobj-search"]');
    const searchWrapper = searchInput?.closest(".ant-input-affix-wrapper") ?? null;
    const scopeEl = topbar?.parentElement ?? null;

    const gridStyle = grid ? getComputedStyle(grid) : null;
    const cardStyle = firstCard ? getComputedStyle(firstCard) : null;
    const headerRect = pageHeader?.getBoundingClientRect() ?? null;
    const secondaryRect = secondary?.getBoundingClientRect() ?? null;
    const firstCardRect = firstCard?.getBoundingClientRect() ?? null;

    const listOf = (sel) => [...document.querySelectorAll(sel)];
    const cardByCode = (code) => pick(`[data-testid="ont01-card-item-${code}"]`);
    const statusTagOf = (code) => pick(`[data-testid="ont01-card-status-${code}"] .ant-tag`);
    const styleTree = (root, selectors) => {
      const out = {};
      for (const [k, sel] of Object.entries(selectors)) {
        const el = root ? root.querySelector(sel) : null;
        out[k] = styleOf(el, ["fontSize", "fontWeight", "color", "overflow", "textOverflow", "whiteSpace"]);
      }
      return out;
    };
    const firstCardRoot = firstCard;
    const cardTypography = firstCardRoot
      ? styleTree(firstCardRoot, {
          icon: '[data-testid^="ont01-card-icon-"]',
          name: '[data-testid^="ont01-link-"]',
          code: '[data-testid^="ont01-link-"] span:last-child',
          domain: '[data-testid^="ont01-card-domain-"]',
          description: '[data-testid^="ont01-card-description-"]',
          responsibility: '[data-testid^="ont01-card-responsibility-"]',
        })
      : null;

    const pubTag = statusTagOf("A01PUB");
    const longCard = cardByCode("A01LONG");
    const longAttached = pick('[data-testid="ont01-card-attached-A01LONG"]');

    return {
      viewport: {
        innerWidth: window.innerWidth,
        innerHeight: window.innerHeight,
        dpr: window.devicePixelRatio,
      },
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
        centers: railButtons.map((b) => ({
          code: b.getAttribute("data-rail-center"),
          active: b.getAttribute("data-active"),
          ariaCurrent: b.getAttribute("aria-current"),
          label: b.getAttribute("aria-label"),
        })),
        activeItem: {
          rect: rectOf(railActive),
          style: styleOf(railActive, ["backgroundColor", "color", "borderRadius", "width", "height"]),
          labelStyle: styleOf(railLabelOf(railActive), textProps),
        },
        normalItem: {
          style: styleOf(railNormal, ["backgroundColor", "color"]),
          labelStyle: styleOf(railLabelOf(railNormal), textProps),
        },
      },
      secondary: {
        rect: rectOf(secondary),
        dataCenter: secondary?.getAttribute("data-center") ?? null,
        style: styleOf(secondary, ["backgroundColor", "width"]),
        title: {
          text: secondaryTitle?.textContent?.trim() ?? null,
          style: styleOf(secondaryTitle, textProps),
        },
        groupLabelStyle: styleOf(groupLabel, textProps),
        activeLeaf: activeLeaf
          ? {
              code: activeLeaf.getAttribute("data-nav-item"),
              ariaCurrent: activeLeaf.getAttribute("aria-current"),
              text: activeLeaf.textContent?.trim(),
              style: styleOf(activeLeaf, textProps),
            }
          : null,
        groupCount: document.querySelectorAll("[data-nav-group]").length,
        leafCount: document.querySelectorAll("[data-nav-item]").length,
        groups: [...document.querySelectorAll("[data-nav-group]")].map((g) => ({
          code: g.getAttribute("data-nav-group"),
          expanded: g.getAttribute("aria-expanded"),
        })),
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
            ? Math.round((headerRect.top - workspace.getBoundingClientRect().top) * 100) / 100
            : null,
      },
      pageHeader: {
        title: {
          text: pageTitle?.textContent?.trim() ?? null,
          style: styleOf(pageTitle, textProps),
        },
        rect: rectOf(pageHeader),
      },
      perspectiveSwitch: {
        secondaryCount: document.querySelectorAll('[data-testid="perspective-switch"]').length,
        pageCount: document.querySelectorAll('[data-testid="nav05-perspective-switcher"]').length,
        secondaryRect: rectOf(perspectiveSwitch),
        buttons: [...document.querySelectorAll('[data-testid="perspective-switch"] button')].map(
          (b) => ({
            text: b.textContent?.trim(),
            pressed: b.getAttribute("aria-pressed"),
            disabled: b.hasAttribute("disabled"),
          }),
        ),
      },
      search: {
        toolbarWrapper: {
          rect: rectOf(searchWrapper),
          style: styleOf(searchWrapper, ["width", "borderRadius"]),
        },
        input: {
          rect: rectOf(searchInput),
          style: styleOf(searchInput, ["width", "borderRadius"]),
        },
        secondary: {
          rect: rectOf(secondarySearch),
          style: styleOf(secondarySearch, ["width", "borderRadius"]),
        },
      },
      toolbar: {
        rowCount: document.querySelectorAll('[data-testid="bizobj-toolbar-row"]').length,
        rect: rectOf(toolbarRow),
        style: styleOf(toolbarRow, ["height", "flexWrap", "flexDirection"]),
      },
      cards: {
        count: document.querySelectorAll('[data-testid^="ont01-card-item-"]').length,
        codes: listOf('[data-testid^="ont01-card-item-"]').map((el) =>
          el.getAttribute("data-testid")?.replace("ont01-card-item-", ""),
        ),
        gridGap: gridStyle ? gridStyle.gap : null,
        gridColumns: gridStyle ? gridStyle.gridTemplateColumns : null,
        gridColumnCount: gridStyle
          ? gridStyle.gridTemplateColumns.split(" ").filter(Boolean).length
          : null,
        first: {
          rect: rectOf(firstCard),
          border: cardStyle?.border ?? null,
          borderColor: cardStyle?.borderColor ?? null,
          borderRadius: cardStyle?.borderRadius ?? null,
          boxShadow: cardStyle?.boxShadow ?? null,
          backgroundColor: cardStyle?.backgroundColor ?? null,
          topViewport: firstCardRect === null ? null : Math.round(firstCardRect.top * 100) / 100,
        },
        typographyFirst: firstCardRoot ? cardTypography : null,
        published: {
          codePresent: Boolean(cardByCode("A01PUB")),
          statusText: statusTagOf("A01PUB")?.textContent?.trim() ?? null,
          statusStyle: styleOf(pubTag, ["color", "backgroundColor", "borderColor", "fontSize"]),
          responsibilityText:
            pick('[data-testid="ont01-card-responsibility-A01PUB"]')?.textContent?.trim() ?? null,
        },
        longName: {
          codePresent: Boolean(longCard),
          text: pick('[data-testid="ont01-link-A01LONG"]')?.textContent?.trim() ?? null,
          attachedText: longAttached?.textContent?.trim() ?? null,
          attachedCount: longAttached
            ? longAttached.querySelectorAll(".ant-tag").length
            : null,
          statusText: statusTagOf("A01LONG")?.textContent?.trim() ?? null,
        },
        pendingExample: {
          code: "SUPPLIER",
          statusText: statusTagOf("SUPPLIER")?.textContent?.trim() ?? null,
        },
      },
      toasts: {
        count: document.querySelectorAll(".ant-message-notice").length,
        texts: [...document.querySelectorAll(".ant-message-notice")].map((n) =>
          n.textContent?.trim(),
        ),
      },
      overflow: {
        docClientWidth: document.documentElement.clientWidth,
        docScrollWidth: document.documentElement.scrollWidth,
        bodyScrollWidth: document.body.scrollWidth,
        horizontalOverflow: document.documentElement.scrollWidth > window.innerWidth + 1,
      },
      sampleScope: {
        active: Boolean(scopeEl),
        headerHeight: scopeEl ? getComputedStyle(scopeEl).getPropertyValue("--header-height").trim() : "",
        topbarDividerColor: scopeEl ? getComputedStyle(scopeEl).getPropertyValue("--topbar-divider-color").trim() : "",
        navPanelTitleColor: scopeEl ? getComputedStyle(scopeEl).getPropertyValue("--nav-panel-title-color").trim() : "",
        cardNameColor: scopeEl ? getComputedStyle(scopeEl).getPropertyValue("--card-name-color").trim() : "",
        pageTitleColor: scopeEl ? getComputedStyle(scopeEl).getPropertyValue("--page-title-color").trim() : "",
      },
      breadcrumb: pick('[data-testid="center-breadcrumb"]')?.textContent?.replace(/\s+/g, " ").trim() ?? null,
      url: location.pathname + location.search,
    };
  });
}

function navSummary(nav) {
  const centers = nav?.centers ?? [];
  const groups = [];
  const pages = [];
  const walk = (node) => {
    for (const ch of node.children ?? []) {
      if (ch.kind === "group") {
        groups.push(ch);
        walk(ch);
      } else if (ch.kind === "page") {
        pages.push(ch);
      }
    }
  };
  for (const c of centers) walk(c);
  const uniquePageCodes = [...new Set(pages.map((p) => p.code))];
  const presentationIds = pages.map((p) => p.presentationId);
  const dupPresentationIds = presentationIds.filter((id, i) => presentationIds.indexOf(id) !== i);
  return {
    centerCount: centers.length,
    centerCodes: centers.map((c) => c.code),
    centers: centers.map((c) => ({
      code: c.code,
      labelKey: c.labelKey,
      perspectives: c.perspectives,
      defaultPerspective: c.defaultPerspective,
      groups: (c.children ?? []).filter((x) => x.kind === "group").length,
      pages: (c.children ?? [])
        .filter((x) => x.kind === "group")
        .flatMap((g) => (g.children ?? []).filter((p) => p.kind === "page")),
    })),
    groupCount: groups.length,
    pagePresentationCount: pages.length,
    uniquePageCodeCount: uniquePageCodes.length,
    utilityCount: (nav?.utilities ?? []).length,
    utilityCodes: (nav?.utilities ?? []).map((p) => p.code),
    warningCount: (nav?.warnings ?? []).length,
    warnings: nav?.warnings ?? [],
    duplicatePresentationIds: dupPresentationIds,
    multiPresentationPages: Object.entries(
      pages.reduce((acc, p) => {
        (acc[p.code] ??= []).push({
          presentationId: p.presentationId,
          perspective: p.presentations?.[0]?.perspective ?? null,
          canonical: p.canonical,
          path: p.path,
        });
        return acc;
      }, {}),
    )
      .filter(([, list]) => list.length > 1)
      .map(([code, list]) => ({ code, presentations: list })),
    pageCodes: uniquePageCodes.sort(),
    allPaths: [...new Set(pages.map((p) => p.path))].sort(),
  };
}

async function adminMainScenario(browser) {
  const context = await newContext(browser);
  const page = await context.newPage();
  const result = { steps: {}, metrics: null, nav: null };
  try {
    await uiLogin(page, ADMIN_USER, ADMIN_PW);
    await page.goto(`${BASE}/business-objects`, { waitUntil: "domcontentloaded" });
    await waitForShell(page);
    await waitForStable(page);

    const token = await tokenFromPage(page);
    const navRes = await api("GET", "/api/v1/menu-config/navigation", { token });
    check("nav", "导航接口 200", navRes.status === 200, { status: navRes.status });
    const nav = navSummary(navRes.json);
    result.nav = nav;

    const metrics = await measurePage(page);
    result.metrics = metrics;
    await shot(page, "1440x900_business_objects_admin", false);
    // 长页整页原图（真实滚动内容；1440×900 视口原图已另存）
    await shotAdminFull(page, "1440x900_business_objects_admin_full");

    // --- 视觉标准断言（已实现项） ---
    check("visual", "通栏高度 64±2px", metrics.topbar.rect?.height === 64, metrics.topbar.rect);
    check("visual", "通栏白底", metrics.topbar.style?.backgroundColor === "rgb(255, 255, 255)", metrics.topbar.style?.backgroundColor);
    check("visual", "通栏无圆角无投影", metrics.topbar.style?.borderRadius === "0px" && metrics.topbar.style?.boxShadow === "none", metrics.topbar.style);
    check("visual", "一级轨宽 88±2px", metrics.rail.rect?.width === 88, metrics.rail.rect);
    check("visual", "一级轨背景 #172C48", metrics.rail.style?.backgroundColor === "rgb(23, 44, 72)", metrics.rail.style?.backgroundColor);
    check("visual", "一级普通文字 #B8CBE0", metrics.rail.normalItem?.labelStyle?.color === "rgb(184, 203, 224)", metrics.rail.normalItem?.labelStyle);
    check("visual", "一级选中底 #3267A2", metrics.rail.activeItem?.style?.backgroundColor === "rgb(50, 103, 162)", metrics.rail.activeItem?.style);
    check("visual", "一级字号 12px", metrics.rail.activeItem?.labelStyle?.fontSize === "12px", metrics.rail.activeItem?.labelStyle);
    check("visual", "二级栏宽 236±2px", metrics.secondary.rect?.width === 236, metrics.secondary.rect);
    check("visual", "二级栏背景 #F4F8FC", metrics.secondary.style?.backgroundColor === "rgb(244, 248, 252)", metrics.secondary.style?.backgroundColor);
    check("visual", "二级中心标题 18px/600", metrics.secondary.title?.style?.fontSize === "18px" && metrics.secondary.title?.style?.fontWeight === "600", metrics.secondary.title?.style);
    check("visual", "二级分组 16px/500", metrics.secondary.groupLabelStyle?.fontSize === "16px" && metrics.secondary.groupLabelStyle?.fontWeight === "500", metrics.secondary.groupLabelStyle);
    check("visual", "叶字号 14px", metrics.secondary.activeLeaf?.style?.fontSize === "14px", metrics.secondary.activeLeaf?.style);
    check("visual", "叶选中底 #DCE9FA", metrics.secondary.activeLeaf?.style?.backgroundColor === "rgb(220, 233, 250)", metrics.secondary.activeLeaf?.style);
    check("visual", "叶选中文字 #2563C5", metrics.secondary.activeLeaf?.style?.color === "rgb(37, 99, 197)", metrics.secondary.activeLeaf?.style);
    check("visual", "双视角唯一入口（二级 1 / 页头 0）", metrics.perspectiveSwitch.secondaryCount === 1 && metrics.perspectiveSwitch.pageCount === 0, metrics.perspectiveSwitch);
    check("visual", "工作区左内边距 20~24px", metrics.workspace.contentLeftGap >= 20 && metrics.workspace.contentLeftGap <= 24, metrics.workspace.contentLeftGap);
    check("visual", "页标题 20px/600", metrics.pageHeader.title?.style?.fontSize === "20px" && metrics.pageHeader.title?.style?.fontWeight === "600", metrics.pageHeader.title?.style);
    check("visual", "页标题色 #161B22", metrics.pageHeader.title?.style?.color === "rgb(22, 27, 34)", metrics.pageHeader.title?.style?.color);
    check("visual", "宽搜索占剩余宽度（>300px）", (metrics.search.toolbarWrapper?.rect?.width ?? 0) > 300, metrics.search.toolbarWrapper);
    check("visual", "搜索圆角 8px", metrics.search.toolbarWrapper?.style?.borderRadius === "8px", metrics.search.toolbarWrapper?.style);
    check("visual", "工具栏单行", metrics.toolbar.rowCount === 1 && metrics.toolbar.style?.flexWrap === "nowrap", metrics.toolbar);
    check("visual", "首排卡片顶部 ≤260px", (metrics.cards.first.topViewport ?? 999) <= 260, { topViewport: metrics.cards.first.topViewport, expected: "≤260", baseline: 239 });
    check("visual", "卡片数量 7（真实隔离数据）", metrics.cards.count === 7, metrics.cards.codes);
    check("visual", "卡片网格 1440 三列", metrics.cards.gridColumnCount === 3, metrics.cards.gridColumns);
    check("visual", "卡片间距 14px", metrics.cards.gridGap === "14px", metrics.cards.gridGap);
    check("visual", "卡片白底 + 1px #DFE6EF", metrics.cards.first.backgroundColor === "rgb(255, 255, 255)" && metrics.cards.first.borderColor === "rgb(223, 230, 239)" && metrics.cards.first.border.includes("1px"), { border: metrics.cards.first.border, bg: metrics.cards.first.backgroundColor });
    check("visual", "卡片圆角 8~10px", parseFloat(metrics.cards.first.borderRadius) >= 8 && parseFloat(metrics.cards.first.borderRadius) <= 10, metrics.cards.first.borderRadius);
    check("visual", "卡片无抬升（box-shadow none）", metrics.cards.first.boxShadow === "none", metrics.cards.first.boxShadow);
    check("visual", "卡片名 16px/600", metrics.cards.typographyFirst?.name?.fontSize === "16px" && metrics.cards.typographyFirst?.name?.fontWeight === "600", metrics.cards.typographyFirst?.name);
    check("visual", "卡片域 14px", metrics.cards.typographyFirst?.domain?.fontSize === "14px", metrics.cards.typographyFirst?.domain);
    check("visual", "卡片描述辅助 13px", metrics.cards.typographyFirst?.description?.fontSize === "13px", metrics.cards.typographyFirst?.description);
    check("visual", "卡片责任辅助 13px", metrics.cards.typographyFirst?.responsibility?.fontSize === "13px", metrics.cards.typographyFirst?.responsibility);
    check("visual", "卡片编码辅助 13px", metrics.cards.typographyFirst?.code?.fontSize === "13px", metrics.cards.typographyFirst?.code);
    check("visual", "真实已发布绿 #21966A（A01PUB）", metrics.cards.published.statusText === "已发布" && metrics.cards.published.statusStyle?.color === "rgb(33, 150, 106)", metrics.cards.published);
    check("visual", "真实责任人显示（A01PUB）", (metrics.cards.published.responsibilityText ?? "").includes("D01 采购角色"), metrics.cards.published.responsibilityText);
    check("visual", "未发布对象不误标（SUPPLIER 待维护）", metrics.cards.pendingExample.statusText === "待维护", metrics.cards.pendingExample);
    check("visual", "长名对象与附域同屏", Boolean(metrics.cards.longName.codePresent) && (metrics.cards.longName.attachedText ?? "").includes("质量域") && (metrics.cards.longName.attachedText ?? "").includes("物流域"), metrics.cards.longName);
    check("visual", "无横向溢出", !metrics.overflow.horizontalOverflow, metrics.overflow);
    check("visual", "常态无重复弹窗 toast", metrics.toasts.count === 0, metrics.toasts);

    // 已知待合入 #381 的项：记录实际值（不计本包失败，阻塞标注）
    evidence.pendingExternal381 = {
      dev02TopbarBorderBottom: metrics.topbar.style?.borderBottom,
      dev02Expected: "1px solid rgba(0, 0, 0, 0)（#381）",
      dev15SecondaryTitleColor: metrics.secondary.title?.style?.color,
      dev15CardNameColor: metrics.cards.typographyFirst?.name?.color,
      dev15Expected: "rgb(22, 27, 34) = #161B22（#381）",
    };

    // --- 导航行为：高亮 / 折叠展开 / 刷新 / 返回 / 深链 / 无重复视角 ---
    const railCodes = metrics.rail.centers.map((c) => c.code);
    check("nav", "一级轨 7 中心注册与顺序", JSON.stringify(railCodes) === JSON.stringify(["center.qa", "center.app", "center.knowledge", "center.data", "center.ops", "center.security", "center.system"]), railCodes);
    check("nav", "当前中心高亮唯一（数据中心）", metrics.rail.centers.filter((c) => c.ariaCurrent === "page").length === 1 && metrics.rail.centers.find((c) => c.code === "center.data")?.active === "true", metrics.rail.centers);
    check("nav", "二级栏属当前中心", metrics.secondary.dataCenter === "center.data" && metrics.secondary.title.text === "数据中心", { dataCenter: metrics.secondary.dataCenter, title: metrics.secondary.title.text });
    check("nav", "当前叶高亮（业务对象）", metrics.secondary.activeLeaf?.code === "item.businessObjects" && metrics.secondary.activeLeaf?.ariaCurrent === "page", metrics.secondary.activeLeaf);
    check("nav", "服务端导航 7 中心 / 29 组 / 57 唯一页码（60 呈现）", nav.centerCount === 7 && nav.groupCount === 29 && nav.uniquePageCodeCount === 57 && nav.pagePresentationCount === 60, { centers: nav.centerCount, groups: nav.groupCount, uniquePages: nav.uniquePageCodeCount, presentations: nav.pagePresentationCount });
    check("nav", "无重复 presentationId", nav.duplicatePresentationIds.length === 0, nav.duplicatePresentationIds);
    check("nav", "数据中心双视角存在", JSON.stringify(metrics.perspectiveSwitch.buttons.map((b) => b.text)) === JSON.stringify(["业务视角", "技术视角"]), metrics.perspectiveSwitch.buttons);

    // 折叠 / 展开
    const groupSel = '[data-nav-group="group.data.business.architecture"]';
    const group = page.locator(groupSel);
    result.steps.collapse = {};
    await page.locator('[data-nav-item="item.businessObjects"]').waitFor({ state: "visible" });
    const beforeExpanded = await group.getAttribute("aria-expanded");
    const urlBefore = new URL(page.url()).pathname + new URL(page.url()).search;
    await group.click();
    await page.waitForTimeout(200);
    const afterCollapseExpanded = await group.getAttribute("aria-expanded");
    const leafCountCollapsed = await page.locator('[data-nav-item="item.businessObjects"]').count();
    const urlAfterCollapse = new URL(page.url()).pathname + new URL(page.url()).search;
    await group.click();
    await page.waitForTimeout(200);
    const afterReexpand = await group.getAttribute("aria-expanded");
    const leafVisibleAgain = await page.locator('[data-nav-item="item.businessObjects"]').isVisible();
    result.steps.collapse = { beforeExpanded, afterCollapseExpanded, leafCountCollapsed, urlBefore, urlAfterCollapse, afterReexpand, leafVisibleAgain };
    check("nav", "分组折叠/展开生效且不改变路由", beforeExpanded === "true" && afterCollapseExpanded === "false" && leafCountCollapsed === 0 && urlBefore === urlAfterCollapse && afterReexpand === "true" && leafVisibleAgain, result.steps.collapse);

    // 刷新保持
    await page.reload({ waitUntil: "domcontentloaded" });
    await waitForShell(page);
    await waitForStable(page);
    const afterReload = await measurePage(page);
    result.steps.reload = {
      url: afterReload.url,
      activeLeaf: afterReload.secondary.activeLeaf,
      activeCenter: afterReload.rail.centers.find((c) => c.ariaCurrent === "page")?.code,
      overflow: afterReload.overflow,
    };
    check("nav", "刷新后路由/高亮保持且无错链", afterReload.url === "/business-objects" && afterReload.secondary.activeLeaf?.code === "item.businessObjects" && afterReload.rail.centers.filter((c) => c.ariaCurrent === "page")[0]?.code === "center.data" && !afterReload.overflow.horizontalOverflow, result.steps.reload);

    // 返回（先经菜单切到数据域，再浏览器返回）
    await page.locator('[data-nav-item="item.dataDomains"]').click();
    await page.waitForURL("**/data-domains", { timeout: 10000 });
    await waitForStable(page);
    const dataDomainState = {
      url: new URL(page.url()).pathname,
      activeLeaf: await page.locator('[data-nav-item="item.dataDomains"]').getAttribute("aria-current"),
      centerActive: await page.locator('[data-rail-center="center.data"]').getAttribute("aria-current"),
    };
    await page.goBack();
    await page.waitForURL("**/business-objects", { timeout: 10000 });
    await waitForStable(page);
    const backState = await measurePage(page);
    result.steps.back = { dataDomainState, afterBack: { url: backState.url, activeLeaf: backState.secondary.activeLeaf?.code, activeCenter: backState.rail.centers.find((c) => c.ariaCurrent === "page")?.code } };
    check("nav", "菜单跳转与浏览器返回到正确叶/中心", dataDomainState.url === "/data-domains" && dataDomainState.activeLeaf === "page" && dataDomainState.centerActive === "page" && backState.url === "/business-objects" && backState.secondary.activeLeaf?.code === "item.businessObjects", result.steps.back);

    // 技术视角深链
    await page.goto(`${BASE}/business-objects?perspective=technical`, { waitUntil: "domcontentloaded" });
    await waitForShell(page);
    await waitForStable(page);
    const techState = await measurePage(page);
    result.steps.technicalDeepLink = {
      url: techState.url,
      perspectiveSwitch: techState.perspectiveSwitch,
      activeLeaf: techState.secondary.activeLeaf?.code,
      overflow: techState.overflow,
    };
    check("nav", "技术视角深链保留且视角开关唯一", techState.url.includes("perspective=technical") && techState.perspectiveSwitch.secondaryCount === 1 && techState.perspectiveSwitch.pageCount === 0 && !techState.overflow.horizontalOverflow, result.steps.technicalDeepLink);

    // 列表视图：业务视角不露技术字段
    await page.goto(`${BASE}/business-objects?view=list`, { waitUntil: "domcontentloaded" });
    await waitForShell(page);
    await waitForStable(page);
    const listState = await page.evaluate(() => {
      const table = document.querySelector(".ant-table");
      const headers = [...document.querySelectorAll(".ant-table-thead th")].map((th) =>
        th.textContent?.replace(/\s+/g, " ").trim(),
      );
      const firstRow = document.querySelector(".ant-table-tbody tr");
      return {
        tablePresent: Boolean(table),
        headers,
        firstRowTop: firstRow ? Math.round(firstRow.getBoundingClientRect().top * 100) / 100 : null,
        overflow: document.documentElement.scrollWidth > window.innerWidth + 1,
        bodyText: (document.querySelector('[data-testid="center-workspace"]')?.textContent ?? "").slice(0, 200),
      };
    });
    await shot(page, "1440x900_business_objects_list_admin", false);
    result.steps.listView = listState;
    check("visual", "业务视角列表无「对象代码」技术列", listState.tablePresent && !listState.headers.some((h) => (h ?? "").includes("对象代码")) && !listState.overflow, listState);

    // 其它样板相关路由：无重复透视入口 + 无横向溢出
    const otherRoutes = ["/data-domains", "/local-import?perspective=technical", "/object-workbench", "/ontology", "/kpi-catalog"];
    result.steps.otherRoutes = {};
    for (const route of otherRoutes) {
      await page.goto(`${BASE}${route}`, { waitUntil: "domcontentloaded" });
      await waitForShell(page);
      await waitForStable(page);
      const m = await page.evaluate(() => ({
        url: location.pathname + location.search,
        secondaryCount: document.querySelectorAll('[data-testid="perspective-switch"]').length,
        pageCount: document.querySelectorAll('[data-testid="nav05-perspective-switcher"]').length,
        overflow: document.documentElement.scrollWidth > window.innerWidth + 1,
        pageTitle: document.querySelector('[data-testid="page-header"] h1')?.textContent?.trim() ?? null,
        activeLeaf: document.querySelector('[data-nav-item][aria-current="page"]')?.getAttribute("data-nav-item") ?? null,
      }));
      result.steps.otherRoutes[route] = m;
      check("nav", `路由 ${route} 无重复透视入口且无横向溢出`, m.secondaryCount <= 1 && m.pageCount === 0 && !m.overflow, m);
    }
    await page.goto(`${BASE}/local-import?perspective=technical`, { waitUntil: "domcontentloaded" });
    await waitForShell(page);
    await waitForStable(page);
    await shot(page, "1440x900_local_import_technical_admin", false);
    return result;
  } finally {
    await context.close();
  }
}

async function permissionScenario(browser, { username, password, label, expectUnauthorizedRoute, expectModelingPage }) {
  const ctx = await newContext(browser);
  const page = await ctx.newPage();
  const out = { api: {}, ui: {}, apiProbes: {} };
  try {
    await uiLogin(page, username, password);
    const token = await tokenFromPage(page);
    const navRes = await api("GET", "/api/v1/menu-config/navigation", { token });
    out.api.navStatus = navRes.status;
    out.api.nav = navSummary(navRes.json);
    out.api.tokenPresent = Boolean(token);

    await page.goto(`${BASE}/business-objects`, { waitUntil: "domcontentloaded" });
    await waitForShell(page);
    await waitForStable(page);
    const uiState = await page.evaluate(() => ({
      url: location.pathname + location.search,
      railCenters: [...document.querySelectorAll("[data-rail-center]")].map((b) => ({
        code: b.getAttribute("data-rail-center"),
        active: b.getAttribute("data-active"),
        ariaCurrent: b.getAttribute("aria-current"),
      })),
      railActiveCount: document.querySelectorAll('[data-rail-center][aria-current="page"]').length,
      activeLeafCount: document.querySelectorAll('[data-nav-item][aria-current="page"]').length,
      newMenuPresent: Boolean(document.querySelector('[data-testid="bizobj-new-menu"]')),
      modelingButtonPresent: Boolean(document.querySelector('[data-testid="bizobj-modeling-button"]')),
      readonlyAlertPresent: Boolean(document.querySelector('[data-testid="nav05-business-object-readonly"]')),
      readonlyAlertText: document.querySelector('[data-testid="nav05-business-object-readonly"]')?.textContent?.trim() ?? null,
      overflow: document.documentElement.scrollWidth > window.innerWidth + 1,
      cardCount: document.querySelectorAll('[data-testid^="ont01-card-item-"]').length,
    }));
    out.ui.businessObjects = uiState;
    await shot(page, `1440x900_business_objects_${label}`, false);
    check("permission", `${label}：数据中心业务对象页不露写入口（新建/建模）`, !uiState.newMenuPresent && !uiState.modelingButtonPresent, uiState);

    // 建模入口可见性（/object-workbench）与服务端 403 验证
    if (expectModelingPage) {
      await page.goto(`${BASE}/object-workbench`, { waitUntil: "domcontentloaded" });
      await waitForShell(page);
      await waitForStable(page);
      const wb = await page.evaluate(() => {
        const buttons = [...document.querySelectorAll("button")].map((b) => b.textContent?.trim());
        return {
          url: location.pathname + location.search,
          buttons,
          modelingEntryVisible: buttons.some((t) => (t ?? "").includes("建模") || (t ?? "").includes("新建对象")),
          activeLeaf: document.querySelector('[data-nav-item][aria-current="page"]')?.getAttribute("data-nav-item") ?? null,
          overflow: document.documentElement.scrollWidth > window.innerWidth + 1,
        };
      });
      out.ui.objectWorkbench = wb;
      await shot(page, `1440x900_object_workbench_${label}`, false);

      // 服务端写面无权（用空/非法 body 避免任何写库；鉴权应先于业务校验返回 403）
      const probes = [
        ["POST", "/api/v1/business-objects", {}],
        ["POST", "/api/v1/ontology/classes", {}],
        ["POST", "/api/v1/ontology/properties", {}],
        ["PUT", "/api/v1/object-workbench/A01PUB/fields/1", {}],
        ["POST", "/api/v1/object-workbench/A01PUB/kpis", {}],
      ];
      for (const [method, path, body] of probes) {
        const r = await api(method, path, { token, body });
        out.apiProbes[`${method} ${path}`] = r.status;
        check("permission", `${label}：${method} ${path} 服务端 403`, r.status === 403, { status: r.status, body: r.text });
      }
      // AI 辅助建模面开关默认关（ENABLE_ONTOLOGY_MODELING）⇒ 整组路由不注册 404（fail-closed）；
      // 开关打开的 403 证据另由 legacy 后端（ENABLE_ONTOLOGY_MODELING=true）与 pytest 守卫覆盖。
      const om = await api("POST", "/api/v1/ontology-modeling/runs", { token, body: {} });
      out.apiProbes["POST /api/v1/ontology-modeling/runs"] = om.status;
      check("switch", `${label}：ENABLE_ONTOLOGY_MODELING 默认关 ⇒ 建模候选路由 404 fail-closed`, om.status === 404, { status: om.status });
      // 只读查重按契约允许登录用户（非写面）
      const dup = await api("GET", "/api/v1/object-workbench/modeling-check?code=A01X", { token });
      out.apiProbes["GET /api/v1/object-workbench/modeling-check"] = dup.status;
      check("permission", `${label}：GET modeling-check 为只读查询（200 或 4xx 非 5xx）`, dup.status >= 200 && dup.status < 500, { status: dup.status });
    }

    // 管理面 API 403（普通身份）
    for (const path of ["/api/v1/users", "/api/v1/roles", "/api/v1/menu-config/admin"]) {
      const r = await api("GET", path, { token });
      out.apiProbes[`GET ${path}`] = r.status;
      check("permission", `${label}：GET ${path} 非 admin 拒绝（403）`, r.status === 403, { status: r.status });
    }

    // 未授权路由：不高亮未授权叶
    if (expectUnauthorizedRoute) {
      await page.goto(`${BASE}${expectUnauthorizedRoute}`, { waitUntil: "domcontentloaded" });
      await waitForShell(page).catch(async () => {
        await waitForStable(page).catch(() => {});
      });
      await page.waitForTimeout(600);
      const unauth = await page.evaluate(() => ({
        url: location.pathname + location.search,
        activeRailCount: document.querySelectorAll('[data-rail-center][aria-current="page"]').length,
        activeLeafCount: document.querySelectorAll('[data-nav-item][aria-current="page"]').length,
        bodyError: document.querySelector(".ant-alert-error")?.textContent?.trim() ?? null,
        workspaceText: (document.querySelector('[data-testid="center-workspace"]')?.textContent ?? "").slice(0, 200),
      }));
      out.ui.unauthorizedRoute = { route: expectUnauthorizedRoute, ...unauth };
      check("permission", `${label}：未授权路由无菜单高亮`, unauth.activeRailCount === 0 && unauth.activeLeafCount === 0, unauth);
    }
    return out;
  } finally {
    await ctx.close();
  }
}

async function apiMatrixScenario() {
  const identities = [
    ["d01_admin_a", process.env.A01_PASSWORD],
    ["d01_admin_b", process.env.A01_ADMIN_B_PASSWORD],
    ["d01_buyer_proc", process.env.A01_BUYER_PROC_PASSWORD],
    ["d01_legal_proc", process.env.A01_LEGAL_PROC_PASSWORD],
    ["d01_user_plain", process.env.A01_USER_PLAIN_PASSWORD],
    ["d01_reviewer_b", process.env.A01_REVIEWER_B_PASSWORD],
  ];
  const out = {};
  for (const [username, password] of identities) {
    if (!password) {
      out[username] = { blocked: "缺少口令环境变量" };
      continue;
    }
    const token = await apiLogin(username, password);
    const navRes = await api("GET", "/api/v1/menu-config/navigation", { token });
    const nav = navSummary(navRes.json);
    const legacy = await api("GET", "/api/v1/menu-config", { token });
    const objects = await api("GET", "/api/v1/business-objects", { token });
    const usersAdmin = await api("GET", "/api/v1/users", { token });
    const counts = (legacy.json?.sections ?? []).reduce(
      (acc, s) => acc + 1 + (s.children ?? []).length,
      0,
    );
    const pageCodes = new Set(nav.pageCodes);
    out[username] = {
      navStatus: navRes.status,
      centers: nav.centerCount,
      centerCodes: nav.centerCodes,
      groups: nav.groupCount,
      pages: nav.pagePresentationCount,
      uniquePageCodes: nav.uniquePageCodeCount,
      utilities: nav.utilityCount,
      warnings: nav.warningCount,
      legacyMenuConfigCount: counts,
      businessObjectsStatus: objects.status,
      businessObjectCount: Array.isArray(objects.json) ? objects.json.length : null,
      adminUsersStatus: usersAdmin.status,
      has: {
        businessObjects: pageCodes.has("item.businessObjects"),
        objectWorkbench: pageCodes.has("item.objectWorkbench"),
        adminUsers: pageCodes.has("item.adminUsers"),
        adminMenus: pageCodes.has("item.adminMenus"),
        adminRoles: pageCodes.has("item.adminRoles"),
        ontology: pageCodes.has("item.ontology"),
        agentOrchestration: pageCodes.has("item.agentOrchestration"),
        aiApplications: pageCodes.has("item.aiApplications"),
      },
      pageCodes: nav.pageCodes,
    };
  }
  check("permission", "API 权限矩阵：admin 7 中心 / 29 组 / 57 页码", out.d01_admin_a?.centers === 7 && out.d01_admin_a?.groups === 29 && out.d01_admin_a?.uniquePageCodes === 57, { centers: out.d01_admin_a?.centers, groups: out.d01_admin_a?.groups, pages: out.d01_admin_a?.uniquePageCodes });
  check("permission", "API 权限矩阵：非 admin 无 adminUsers/adminMenus/adminRoles 叶码", ["d01_buyer_proc", "d01_legal_proc", "d01_user_plain", "d01_reviewer_b"].every((u) => out[u] && !out[u].has.adminUsers && !out[u].has.adminMenus && !out[u].has.adminRoles), Object.fromEntries(["d01_buyer_proc", "d01_legal_proc", "d01_user_plain", "d01_reviewer_b"].map((u) => [u, out[u]?.has])));
  check("permission", "API 权限矩阵：普通身份 admin 用户接口 403", ["d01_buyer_proc", "d01_legal_proc", "d01_user_plain", "d01_reviewer_b"].every((u) => out[u]?.adminUsersStatus === 403), Object.fromEntries(["d01_buyer_proc", "d01_legal_proc", "d01_user_plain", "d01_reviewer_b"].map((u) => [u, out[u]?.adminUsersStatus])));
  check("permission", "AI/编排开关缺省关闭（无 flag 叶码）", out.d01_admin_a && !out.d01_admin_a.has.aiApplications && !out.d01_admin_a.has.agentOrchestration, { aiApplications: out.d01_admin_a?.has.aiApplications, agentOrchestration: out.d01_admin_a?.has.agentOrchestration });
  return out;
}

async function legacySwitchScenario(browser) {
  const out = {};
  const ctx = await newContext(browser);
  const page = await ctx.newPage();
  try {
    await page.goto(`${LEGACY_BASE}/login`, { waitUntil: "domcontentloaded" });
    await page.locator('input[autocomplete="username"]').fill(ADMIN_USER);
    await page.locator('input[autocomplete="current-password"]').fill(ADMIN_PW);
    await page.locator('button[type="submit"]').click();
    await page.waitForURL((url) => !url.pathname.startsWith("/login"), { timeout: 20000 });
    await page.waitForTimeout(1500);
    const token = await tokenFromPage(page);
    const navRes = await api("GET", "/api/v1/menu-config/navigation", { token, base: LEGACY_BASE });
    out.navApiStatus = navRes.status;
    out.navApiBody = navRes.json;
    await page.goto(`${LEGACY_BASE}/business-objects`, { waitUntil: "domcontentloaded" });
    await page.waitForTimeout(2500);
    const shell = await page.evaluate(() => ({
      url: location.pathname + location.search,
      hasCenterRail: Boolean(document.querySelector('[data-testid="center-rail"]')),
      hasCenterSecondary: Boolean(document.querySelector('[data-testid="center-secondary"]')),
      hasCenterWorkspace: Boolean(document.querySelector('[data-testid="center-workspace"]')),
      hasCenterTopbar: Boolean(document.querySelector('[data-testid="center-topbar"]')),
      appShellPresent: Boolean(document.querySelector('[class*="appShell"]')),
      bodyText: document.body.innerText.slice(0, 120),
      overflow: document.documentElement.scrollWidth > window.innerWidth + 1,
    }));
    out.shell = shell;
    await shot(page, "1440x900_business_objects_legacy_switch_off", false);
    check("switch", "ENABLE_NAV_CENTERS=false：导航新接口 404", navRes.status === 404, { status: navRes.status, body: navRes.json });
    check("switch", "ENABLE_NAV_CENTERS=false：前端回退旧壳（无七中心壳）", !shell.hasCenterRail && !shell.hasCenterSecondary && !shell.hasCenterWorkspace && !shell.hasCenterTopbar && shell.appShellPresent, shell);
    // 开关打开（ENABLE_ONTOLOGY_MODELING=true）时非 admin 写面必须 403
    if (process.env.A01_BUYER_PROC_PASSWORD) {
      const buyerToken = await apiLogin("d01_buyer_proc", process.env.A01_BUYER_PROC_PASSWORD, LEGACY_BASE);
      const r = await api("POST", "/api/v1/ontology-modeling/runs", { token: buyerToken, body: {}, base: LEGACY_BASE });
      out.modelingEnabledProbe = { status: r.status, body: r.text };
      check("permission", "ENABLE_ONTOLOGY_MODELING=true 时 buyer_proc POST /ontology-modeling/runs 403", r.status === 403, out.modelingEnabledProbe);
    }
    return out;
  } finally {
    await ctx.close();
  }
}

async function main() {
  const browser = await chromium.launch();
  evidence.browser = { name: "chromium", version: browser.version() };
  try {
    evidence.scenarios.admin = await adminMainScenario(browser);
    evidence.scenarios.buyerProc = await permissionScenario(browser, {
      username: "d01_buyer_proc",
      password: process.env.A01_BUYER_PROC_PASSWORD ?? "",
      label: "buyer_proc",
      expectUnauthorizedRoute: "/admin/users",
      expectModelingPage: true,
    });
    evidence.scenarios.userPlain = await permissionScenario(browser, {
      username: "d01_user_plain",
      password: process.env.A01_USER_PLAIN_PASSWORD ?? "",
      label: "user_plain",
      expectUnauthorizedRoute: "/business-objects",
      expectModelingPage: false,
    });
    evidence.scenarios.apiMatrix = await apiMatrixScenario();
    if (LEGACY_BASE) {
      evidence.scenarios.legacySwitch = await legacySwitchScenario(browser);
    }
  } finally {
    await browser.close();
  }
  evidence.checks = checks;
  evidence.summary = {
    total: checks.length,
    pass: checks.filter((c) => c.pass).length,
    fail: checks.filter((c) => !c.pass).length,
    failed: checks.filter((c) => !c.pass),
  };
  evidence.finishedAt = new Date().toISOString();
  const outFile = resolve(OUT_DIR, `a01-nav-visual-metrics-${SHA}.json`);
  writeFileSync(outFile, `${JSON.stringify(evidence, null, 2)}\n`, "utf8");
  console.log(JSON.stringify({ outFile, summary: evidence.summary, browser: evidence.browser, screenshots: evidence.screenshots.map((s) => s.file) }, null, 2));
  process.exit(evidence.summary.fail === 0 ? 0 : 1);
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
