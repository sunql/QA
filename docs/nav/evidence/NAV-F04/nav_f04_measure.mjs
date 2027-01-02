/**
 * NAV-F04 · 真实浏览器布局实测（Playwright 真实运行 + 真实隔离后端 + 真实数据，禁 mock/静态 HTML/改 DOM）。
 *
 * 输入：docs/nav/evidence/NAV-F04/01_routes_scan.json（静态路由全集）
 * 输出：docs/nav/evidence/NAV-F04/02_browser_measure.json
 * 截图：docs/nav/ui/shots/nav-f04/（仅问题/重点路由，控制体积）
 *
 * 环境变量：
 *   NAVF04_BASE_URL（默认 http://127.0.0.1:5221）
 *   NAVF04_PASSWORD_FILE（默认 /tmp/navf04_pw）
 *   NAVF04_ONLY（逗号分隔路由，调试用）
 *   NAVF04_VIEWPORTS_1920（逗号分隔路由，额外跑 1920×1080；默认六个横滚关注路由）
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, "../../../..");
const PLAYWRIGHT =
  process.env.NAVF04_PLAYWRIGHT ??
  path.join(ROOT, "frontend/node_modules/playwright-core/index.mjs");
const { chromium } = await import(PLAYWRIGHT);

const BASE = process.env.NAVF04_BASE_URL ?? "http://127.0.0.1:5221";
const PW_FILE = process.env.NAVF04_PASSWORD_FILE ?? "/tmp/navf04_pw";
const USERNAME = "navf04_admin";
const PW = fs.readFileSync(PW_FILE, "utf8").trim();
const OUT_JSON = path.join(HERE, "02_browser_measure.json");
const SHOTS_DIR = path.join(ROOT, "docs/nav/ui/shots/nav-f04");

const DYNAMIC = {
  "/business-objects/:code": "/business-objects/QUOT",
  "/research/:id": "/research/2488dab8-12ab-48c5-96c2-98f96318165e",
  "/research/:id/report": "/research/2488dab8-12ab-48c5-96c2-98f96318165e/report",
  "/data-quality/reports/:id": "/data-quality/reports/2",
  "/data-quality/reports/share/:token": "/data-quality/reports/share/nav-f04-no-token",
  "/documents/workbook-review/:catalogId": "/documents/workbook-review/303",
};

const KEY_ROUTES = [
  "/object-workbench",
  "/data-domains",
  "/semantic-release",
  "/ontology-properties",
  "/discovery-review",
  "/admin/feature-rules",
  "/procurement/bindings",
  "/kpi-catalog",
  "/agents",
  "/features",
  "/data-quality",
  "/data-quality/rule-params",
  "/data-quality/reports",
  "/applications",
  "/business-objects",
];

const scan = JSON.parse(
  fs.readFileSync(path.join(HERE, "01_routes_scan.json"), "utf8"),
);
const ONLY = (process.env.NAVF04_ONLY ?? "").split(",").filter(Boolean);
const VP1920 = (
  process.env.NAVF04_VIEWPORTS_1920 ??
  "/kpi-catalog,/agents,/features,/data-quality,/data-quality/rule-params,/data-quality/reports,/procurement/bindings"
)
  .split(",")
  .filter(Boolean);

function buildRoutes() {
  const out = [];
  for (const r of scan.routes ?? []) {
    if (!["page", "alias-redirect", "redirect"].includes(r.kind)) continue;
    if (r.route === "/login") continue;
    const url = DYNAMIC[r.route] ?? r.route;
    out.push({ route: r.route, url, kind: r.kind, component: r.component });
  }
  return out;
}

const allRoutes = buildRoutes();
const routes1440 = ONLY.length
  ? allRoutes.filter((r) => ONLY.includes(r.route) || ONLY.includes(r.url))
  : allRoutes;
const routes1920 = allRoutes.filter(
  (r) => VP1920.includes(r.route) || ONLY.includes(r.route),
);

async function login(context) {
  const page = await context.newPage();
  await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded" });
  await page.locator('input[autocomplete="username"]').fill(USERNAME);
  await page.locator('input[autocomplete="current-password"]').fill(PW);
  await page.locator('button[type="submit"]').click();
  await page.waitForURL((u) => !u.pathname.startsWith("/login"), {
    timeout: 30000,
  });
  await page.waitForTimeout(500);
  return page;
}

async function settle(page) {
  await page
    .waitForFunction(() => !document.querySelector('[data-testid="center-loading"]'), undefined, { timeout: 20000 })
    .catch(() => undefined);
  await page
    .waitForFunction(() => !document.querySelector(".ant-spin-spinning, .ant-skeleton-active"), undefined, { timeout: 12000 })
    .catch(() => undefined);
  await page.waitForLoadState("networkidle", { timeout: 5000 }).catch(() => undefined);
  await page.waitForTimeout(450);
}

async function measure(page) {
  return page.evaluate(() => {
    const vis = (el) => {
      if (!el) return false;
      const r = el.getBoundingClientRect();
      const s = getComputedStyle(el);
      return r.width > 0 && r.height > 0 && s.display !== "none" && s.visibility !== "hidden" && s.opacity !== "0";
    };
    const styleOf = (el) => {
      const s = getComputedStyle(el);
      return { fontSize: s.fontSize, fontWeight: s.fontWeight, color: s.color };
    };
    const scroll = document.querySelector('[data-testid="center-workspace-scroll"]');
    const ws = document.querySelector('[data-testid="center-workspace"]');
    const docScroll = document.scrollingElement ?? document.documentElement;

    // 页面根链（scroll.children[0] 起最多 3 层单链）的 padding
    const chain = [];
    let node = scroll ? scroll.firstElementChild : null;
    for (let i = 0; i < 3 && node; i += 1) {
      const s = getComputedStyle(node);
      chain.push({
        tag: node.tagName.toLowerCase(),
        cls: (node.className || "").toString().slice(0, 80),
        paddingTop: parseFloat(s.paddingTop) || 0,
        paddingLeft: parseFloat(s.paddingLeft) || 0,
        paddingRight: parseFloat(s.paddingRight) || 0,
        rectLeft: Math.round(node.getBoundingClientRect().left),
        rectRight: Math.round(node.getBoundingClientRect().right),
      });
      node = node.children.length === 1 ? node.firstElementChild : null;
    }
    const shellStyle = scroll ? getComputedStyle(scroll) : null;
    const shellPaddingTop = shellStyle ? parseFloat(shellStyle.paddingTop) || 0 : 0;
    const shellPaddingLeft = shellStyle ? parseFloat(shellStyle.paddingLeft) || 0 : 0;
    const rootNode = scroll ? scroll.firstElementChild : null;
    const rootStyle = rootNode ? getComputedStyle(rootNode) : null;
    const rootPaddingTop = rootStyle ? parseFloat(rootStyle.paddingTop) || 0 : 0;
    const rootPaddingLeft = rootStyle ? parseFloat(rootStyle.paddingLeft) || 0 : 0;

    // 实际内容左内缩（经验值）：标题锚点 / 首个内容叶节点的 left 相对工作区左边缘
    let contentLeftDelta = null;
    let contentAnchor = null;
    let contentTopDelta = null;
    if (scroll) {
      const srect = scroll.getBoundingClientRect();
      const headingsVisible = Array.from(scroll.querySelectorAll("h1, h2, h3, h4")).filter(
        (el) => vis(el) && (el.textContent ?? "").trim().length > 0,
      );
      const heading = headingsVisible.sort(
        (a, b) => a.getBoundingClientRect().left - b.getBoundingClientRect().left,
      )[0];
      if (heading) {
        contentLeftDelta = Math.round(heading.getBoundingClientRect().left - srect.left);
        contentAnchor = "heading:" + heading.tagName.toLowerCase() + ":" + (heading.textContent ?? "").trim().slice(0, 30);
      } else {
        const lefts = [];
        for (const el of Array.from(scroll.querySelectorAll("*"))) {
          const r = el.getBoundingClientRect();
          if (r.width <= 0 || r.height <= 0) continue;
          if (r.left < srect.left - 1) continue;
          if (r.width >= scroll.clientWidth - 2) continue;
          if (el.children.length > 0) continue;
          const tag = el.tagName.toLowerCase();
          const txt = (el.textContent ?? "").trim();
          if (txt.length === 0 && !["input", "table", "button", "img", "svg", "canvas"].includes(tag)) continue;
          lefts.push(Math.round(r.left - srect.left));
        }
        if (lefts.length) {
          contentLeftDelta = Math.min(...lefts);
          contentAnchor = "leaf";
        }
      }
      const ph = document.querySelector('[data-testid="page-header"]');
      if (ph) contentTopDelta = Math.round(ph.getBoundingClientRect().top - srect.top + scroll.scrollTop);
    }

    const h1s = Array.from(document.querySelectorAll("h1")).map((el) => ({
      text: (el.textContent ?? "").trim().slice(0, 80),
      visible: vis(el),
      inPageHeader: Boolean(el.closest('[data-testid="page-header"]')),
      ...styleOf(el),
    }));
    const headings = Array.from(document.querySelectorAll("h2, h3, h4, .ant-typography"))
      .filter((el) => vis(el) && (el.textContent ?? "").trim().length > 0)
      .map((el) => ({
        tag: el.tagName.toLowerCase(),
        text: (el.textContent ?? "").trim().slice(0, 60),
        ...styleOf(el),
      }))
      .slice(0, 8);
    const pageHeaders = Array.from(document.querySelectorAll('[data-testid="page-header"]')).map((el) => ({
      visible: vis(el),
      h1Text: (el.querySelector("h1")?.textContent ?? "").trim().slice(0, 80),
    }));

    const sr = scroll ? scroll.getBoundingClientRect() : null;
    let overflowElements = [];
    if (scroll) {
      overflowElements = Array.from(scroll.querySelectorAll("*"))
        .filter((el) => {
          const r = el.getBoundingClientRect();
          return r.width > 0 && r.right > sr.right + 1;
        })
        .map((el) => {
          const r = el.getBoundingClientRect();
          return {
            tag: el.tagName.toLowerCase(),
            cls: (el.className || "").toString().slice(0, 80),
            text: (el.textContent ?? "").trim().slice(0, 40),
            width: Math.round(r.width),
            right: Math.round(r.right),
            overBy: Math.round(r.right - sr.right),
          };
        })
        .sort((a, b) => b.overBy - a.overBy)
        .slice(0, 6);
    }

    const alertTexts = Array.from(document.querySelectorAll(".ant-alert"))
      .filter(vis)
      .map((e) => (e.textContent ?? "").trim().slice(0, 160))
      .slice(0, 6);
    const toastTexts = Array.from(document.querySelectorAll(".ant-message-notice"))
      .map((e) => (e.textContent ?? "").trim())
      .slice(0, 6);

    return {
      url: location.pathname + location.search,
      title: document.title,
      h1s,
      visibleH1Count: h1s.filter((x) => x.visible).length,
      pageHeaderCount: pageHeaders.length,
      pageHeaders,
      headings,
      shellPaddingTop,
      shellPaddingLeft,
      rootPaddingTop,
      rootPaddingLeft,
      cumulativePaddingTop: shellPaddingTop + rootPaddingTop,
      cumulativePaddingLeft: shellPaddingLeft + rootPaddingLeft,
      chain,
      contentLeftDelta,
      contentAnchor,
      contentTopDelta,
      scrollWidth: scroll ? scroll.scrollWidth : null,
      clientWidth: scroll ? scroll.clientWidth : null,
      docScrollWidth: docScroll.scrollWidth,
      innerWidth: window.innerWidth,
      horizontalOverflow: scroll
        ? scroll.scrollWidth > scroll.clientWidth + 1
        : docScroll.scrollWidth > window.innerWidth + 1,
      overflowElements,
      alerts: alertTexts,
      toasts: toastTexts,
      centerEmpty: Boolean(document.querySelector('[data-testid="center-empty"]')),
      outOfScope: Boolean(document.querySelector('[data-testid="procurement-workspace-out-of-scope"]')),
      authDenied: Boolean(document.querySelector('[data-testid="ai-app-auth-denied"]')),
      workspaceTitleText: (() => {
        const t = document.querySelector('[data-testid="procurement-workspace-back"]');
        return t ? "workspace(layout)" : null;
      })(),
      bodyTextSample: (document.body.innerText ?? "").slice(0, 160).replace(/\s+/g, " "),
    };
  });
}

async function runViewport(browser, vp, routeList, results, shots) {
  const context = await browser.newContext({
    baseURL: BASE,
    locale: "zh-CN",
    colorScheme: "light",
    deviceScaleFactor: 1,
    viewport: vp,
  });
  const page = await login(context);
  const consoleErrors = [];
  page.on("pageerror", (e) => consoleErrors.push({ type: "pageerror", msg: String(e).slice(0, 200) }));
  page.on("console", (m) => {
    if (m.type() === "error") consoleErrors.push({ type: "console", msg: m.text().slice(0, 160) });
  });
  await page.setViewportSize(vp);
  for (const r of routeList) {
    const key = `${r.route}@${vp.width}x${vp.height}`;
    const errBefore = consoleErrors.length;
    try {
      await page.goto(r.url, { waitUntil: "domcontentloaded" });
      await settle(page);
      const m = await measure(page);
      m.route = r.route;
      m.requestedUrl = r.url;
      m.viewport = `${vp.width}x${vp.height}`;
      m.component = r.component;
      m.kind = r.kind;
      m.consoleErrorCount = consoleErrors.length - errBefore;
      results[key] = m;

      const needsShot =
        vp.width === 1440 &&
        (m.rootPaddingLeft > 0 ||
          m.visibleH1Count !== 1 ||
          m.horizontalOverflow ||
          KEY_ROUTES.includes(r.route) ||
          m.rootPaddingTop > 0);
      const shot1920 = vp.width === 1920 && r.route === "/kpi-catalog";
      if (needsShot || shot1920) {
        fs.mkdirSync(SHOTS_DIR, { recursive: true });
        const file = `${r.route.replace(/[^a-zA-Z0-9]+/g, "_").replace(/^_|_$/g, "")}_${vp.width}x${vp.height}.png`;
        await page.screenshot({ path: path.join(SHOTS_DIR, file) });
        shots.push({
          file: `docs/nav/ui/shots/nav-f04/${file}`,
          route: r.route,
          viewport: `${vp.width}x${vp.height}`,
        });
      }
    } catch (e) {
      results[key] = {
        route: r.route,
        requestedUrl: r.url,
        viewport: `${vp.width}x${vp.height}`,
        error: String(e).slice(0, 300),
      };
    }
  }
  await context.close();
}

const browser = await chromium.launch({ headless: true });
const results = {};
const shots = [];
const startedAt = new Date().toISOString();
try {
  await runViewport(browser, { width: 1440, height: 900 }, routes1440, results, shots);
  await runViewport(browser, { width: 1920, height: 1080 }, routes1920, results, shots);
} finally {
  await browser.close();
}

const payload = {
  meta: {
    task: "NAV-F04",
    date: "2027-01-02",
    baseUrl: BASE,
    identity: "合成 admin（navf04_admin，专用隔离库 qa_metadata_test_navf04）",
    startedAt,
    finishedAt: new Date().toISOString(),
    routes1440: routes1440.length,
    routes1920: routes1920.map((r) => r.route),
    shotCount: shots.length,
  },
  shots,
  measurements: results,
};
fs.writeFileSync(OUT_JSON, JSON.stringify(payload, null, 2));
console.log(
  JSON.stringify({
    measured: Object.keys(results).length,
    shots: shots.length,
    errors: Object.values(results).filter((r) => r.error).length,
    out: OUT_JSON,
  }),
);
