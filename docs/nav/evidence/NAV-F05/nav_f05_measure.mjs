/**
 * NAV-F05 · 样板页改后真实浏览器实测（Playwright 真实运行 + 真实隔离后端 + 真实数据，禁 mock/静态 HTML/改 DOM）。
 *
 * 目标栈：vite 5225 → uvicorn 127.0.0.1:8075 → 5434/qa_metadata_test_navf05（0235）。
 * 输出：docs/nav/evidence/NAV-F05/02_after_measure.json
 * 截图：docs/nav/ui/shots/nav-f05/
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, "../../../..");
const PLAYWRIGHT = process.env.NAVF05_PLAYWRIGHT ?? path.join(ROOT, "frontend/node_modules/playwright-core/index.mjs");
const { chromium } = await import(PLAYWRIGHT);

const BASE = process.env.NAVF05_BASE_URL ?? "http://127.0.0.1:5225";
const PW_FILE = process.env.NAVF05_PASSWORD_FILE ?? "/tmp/navf05_pw";
const USERNAME = "navf05_admin";
const PW = fs.readFileSync(PW_FILE, "utf8").trim();
const OUT_JSON = path.join(HERE, "02_after_measure.json");
const SHOTS_DIR = path.join(ROOT, "docs/nav/ui/shots/nav-f05");

const SAMPLES = [
  ["/agent-orchestrations", "agent_orchestrations"],
  ["/data-domains", "data_domains"],
];
const REGRESSION = ["/business-objects", "/object-workbench", "/applications", "/procurement/copilot", "/admin/ai-applications"];

const shots = [];
const results = {};

async function login(page) {
  await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded" });
  await page.locator('input[autocomplete="username"]').fill(USERNAME);
  await page.locator('input[autocomplete="current-password"]').fill(PW);
  await page.locator('button[type="submit"]').click();
  await page.waitForURL((u) => !u.pathname.startsWith("/login"), { timeout: 30000 });
  await page.waitForTimeout(500);
}

async function settle(page) {
  await page.waitForFunction(() => !document.querySelector('[data-testid="center-loading"]'), undefined, { timeout: 20000 }).catch(() => undefined);
  await page.waitForFunction(() => !document.querySelector(".ant-spin-spinning, .ant-skeleton-active"), undefined, { timeout: 12000 }).catch(() => undefined);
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
    const docScroll = document.scrollingElement ?? document.documentElement;
    const shellStyle = scroll ? getComputedStyle(scroll) : null;
    const shellPaddingLeft = shellStyle ? parseFloat(shellStyle.paddingLeft) || 0 : 0;
    const shellPaddingTop = shellStyle ? parseFloat(shellStyle.paddingTop) || 0 : 0;
    const rootNode = scroll ? scroll.firstElementChild : null;
    const rootStyle = rootNode ? getComputedStyle(rootNode) : null;
    const rootPaddingLeft = rootStyle ? parseFloat(rootStyle.paddingLeft) || 0 : 0;
    const rootPaddingTop = rootStyle ? parseFloat(rootStyle.paddingTop) || 0 : 0;
    let effectiveInset = null;
    let anchor = null;
    if (scroll) {
      const srect = scroll.getBoundingClientRect();
      const headings = Array.from(scroll.querySelectorAll("h1, h2, h3, h4")).filter((el) => vis(el) && (el.textContent ?? "").trim().length > 0);
      const heading = headings.sort((a, b) => a.getBoundingClientRect().left - b.getBoundingClientRect().left)[0];
      if (heading) {
        effectiveInset = Math.round(heading.getBoundingClientRect().left - srect.left);
        anchor = "heading:" + heading.tagName.toLowerCase() + ":" + (heading.textContent ?? "").trim().slice(0, 30);
      } else {
        const lefts = [];
        for (const el of Array.from(scroll.querySelectorAll("*"))) {
          const r = el.getBoundingClientRect();
          if (r.width <= 0 || r.height <= 0 || el.children.length > 0) continue;
          if (r.left < srect.left - 1 || r.width >= scroll.clientWidth - 2) continue;
          const txt = (el.textContent ?? "").trim();
          if (txt.length === 0 && !["input", "table", "button", "img", "svg", "canvas"].includes(el.tagName.toLowerCase())) continue;
          lefts.push(Math.round(r.left - srect.left));
        }
        if (lefts.length) { effectiveInset = Math.min(...lefts); anchor = "leaf"; }
      }
    }
    const h1s = Array.from(document.querySelectorAll("h1")).map((el) => ({
      text: (el.textContent ?? "").trim().slice(0, 80),
      visible: vis(el),
      inPageHeader: Boolean(el.closest('[data-testid="page-header"]')),
      ...styleOf(el),
    }));
    const headings = Array.from(document.querySelectorAll("h2, h3, h4"))
      .filter((el) => vis(el) && (el.textContent ?? "").trim().length > 0)
      .map((el) => ({ tag: el.tagName.toLowerCase(), text: (el.textContent ?? "").trim().slice(0, 60), ...styleOf(el) }))
      .slice(0, 8);
    const pageHeaders = Array.from(document.querySelectorAll('[data-testid="page-header"]')).map((el) => ({
      visible: vis(el),
      h1Text: (el.querySelector("h1")?.textContent ?? "").trim().slice(0, 80),
      hasActions: Boolean(el.querySelector('[data-slot="actions"]')),
      hasHelp: Boolean(el.querySelector('[data-slot="help"]')),
      hasToolbar: Boolean(el.querySelector('[data-slot="toolbar"]')),
    }));
    const sr = scroll ? scroll.getBoundingClientRect() : null;
    const overflowElements = scroll ? Array.from(scroll.querySelectorAll("*")).filter((el) => {
      const r = el.getBoundingClientRect();
      return r.width > 0 && r.right > sr.right + 1;
    }).map((el) => {
      const r = el.getBoundingClientRect();
      return { tag: el.tagName.toLowerCase(), cls: (el.className || "").toString().slice(0, 70), text: (el.textContent ?? "").trim().slice(0, 40), width: Math.round(r.width), overBy: Math.round(r.right - sr.right) };
    }).sort((a, b) => b.overBy - a.overBy).slice(0, 5) : [];
    return {
      url: location.pathname + location.search,
      h1s,
      visibleH1Count: h1s.filter((x) => x.visible).length,
      pageHeaderCount: pageHeaders.length,
      pageHeaders,
      headings,
      shellPaddingLeft,
      shellPaddingTop,
      rootPaddingLeft,
      rootPaddingTop,
      cumulativePaddingLeft: shellPaddingLeft + rootPaddingLeft,
      effectiveInset,
      contentAnchor: anchor,
      scrollWidth: scroll ? scroll.scrollWidth : null,
      clientWidth: scroll ? scroll.clientWidth : null,
      docScrollWidth: docScroll.scrollWidth,
      innerWidth: window.innerWidth,
      horizontalOverflow: scroll ? scroll.scrollWidth > scroll.clientWidth + 1 : docScroll.scrollWidth > window.innerWidth + 1,
      overflowElements,
      alerts: Array.from(document.querySelectorAll(".ant-alert")).filter(vis).map((e) => (e.textContent ?? "").trim().slice(0, 160)).slice(0, 5),
      toasts: Array.from(document.querySelectorAll(".ant-message-notice")).map((e) => (e.textContent ?? "").trim()).slice(0, 5),
      hasTable: document.querySelectorAll("table").length > 0,
      hasModalTriggerButtons: ["新建配置", "新建数据域"].filter((label) => Array.from(document.querySelectorAll("button")).some((b) => (b.textContent ?? "").replace(/\s+/g, "").includes(label))),
      bodyTextSample: (document.body.innerText ?? "").slice(0, 140).replace(/\s+/g, " "),
    };
  });
}

async function shoot(page, name) {
  fs.mkdirSync(SHOTS_DIR, { recursive: true });
  const file = `${name}.png`;
  await page.screenshot({ path: path.join(SHOTS_DIR, file) });
  shots.push({ file: `docs/nav/ui/shots/nav-f05/${file}`, url: page.url(), viewport: page.viewportSize() });
}

async function toggleDark(page) {
  await page.locator('[data-testid="user-menu-trigger"]').click();
  await page.locator('[data-testid="user-menu-theme-toggle"]').waitFor({ state: "visible", timeout: 10000 });
  await page.locator('[data-testid="user-menu-theme-toggle"]').click();
  await page.waitForTimeout(900);
}
async function switchEnglish(page) {
  await page.locator('[data-testid="user-menu-trigger"]').click();
  const en = page.locator(".ant-dropdown-menu-item", { hasText: /^EN$/ }).first();
  await en.waitFor({ state: "visible", timeout: 10000 });
  await en.click();
  await page.waitForTimeout(900);
}

const browser = await chromium.launch({ headless: true });
const startedAt = new Date().toISOString();
try {
  // 1) 浅色中文：1440 / 1920 / 1024 / 390 + 回归抽查
  const ctx = await browser.newContext({ baseURL: BASE, locale: "zh-CN", colorScheme: "light", deviceScaleFactor: 1, viewport: { width: 1440, height: 900 } });
  const page = await ctx.newPage();
  const consoleErrors = [];
  page.on("pageerror", (e) => consoleErrors.push(String(e).slice(0, 160)));
  await login(page);
  for (const [route, name] of SAMPLES) {
    for (const vp of [{ width: 1440, height: 900 }, { width: 1920, height: 1080 }, { width: 1024, height: 768 }, { width: 390, height: 844 }]) {
      const key = `${route}@${vp.width}x${vp.height}`;
      await page.setViewportSize(vp);
      const errBefore = consoleErrors.length;
      await page.goto(route, { waitUntil: "domcontentloaded" });
      await settle(page);
      const m = await measure(page);
      m.route = route;
      m.consoleErrorCount = consoleErrors.length - errBefore;
      results[key] = m;
      if (vp.width === 1440 || vp.width === 1920) await shoot(page, `${name}_after_${vp.width}x${vp.height}`);
    }
  }
  // 浏览器返回：data-domains → agent-orchestrations → 后退应回 data-domains 且标题复原
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/data-domains", { waitUntil: "domcontentloaded" });
  await settle(page);
  await page.goto("/agent-orchestrations", { waitUntil: "domcontentloaded" });
  await settle(page);
  await page.goBack();
  await settle(page);
  const flowBack = await measure(page);
  flowBack.route = "flow:back";
  results["flow:data-domains->agent-orchestrations->back"] = flowBack;

  for (const route of REGRESSION) {
    const key = `${route}@1440x900`;
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(route, { waitUntil: "domcontentloaded" });
    await settle(page);
    const m = await measure(page);
    m.route = route;
    results[key] = m;
  }
  await ctx.close();

  // 2) 暗色（1440）：两个样板页
  const darkCtx = await browser.newContext({ baseURL: BASE, locale: "zh-CN", colorScheme: "light", deviceScaleFactor: 1, viewport: { width: 1440, height: 900 } });
  const darkPage = await darkCtx.newPage();
  await login(darkPage);
  await darkPage.goto(SAMPLES[0][0], { waitUntil: "domcontentloaded" });
  await settle(darkPage);
  await toggleDark(darkPage);
  for (const [route, name] of SAMPLES) {
    await darkPage.goto(route, { waitUntil: "domcontentloaded" });
    await settle(darkPage);
    const m = await measure(darkPage);
    m.route = route;
    results[`${route}@dark_1440x900`] = m;
    await shoot(darkPage, `${name}_after_dark_1440x900`);
  }
  await darkCtx.close();

  // 3) 英文（1440）：两个样板页（语言仅内存态，须先进入路由再切换，避免整页重载重置）
  for (const [route, name] of SAMPLES) {
    const enCtx = await browser.newContext({ baseURL: BASE, locale: "zh-CN", colorScheme: "light", deviceScaleFactor: 1, viewport: { width: 1440, height: 900 } });
    const enPage = await enCtx.newPage();
    await login(enPage);
    await enPage.goto(route, { waitUntil: "domcontentloaded" });
    await settle(enPage);
    await switchEnglish(enPage);
    const m = await measure(enPage);
    m.route = route;
    results[`${route}@en_1440x900`] = m;
    await shoot(enPage, `${name}_after_en_1440x900`);
    await enCtx.close();
  }
} finally {
  await browser.close();
}

const payload = {
  meta: {
    task: "NAV-F05",
    date: "2027-01-02",
    baseUrl: BASE,
    identity: "合成 admin（navf05_admin，专用隔离库 qa_metadata_test_navf05）",
    startedAt,
    finishedAt: new Date().toISOString(),
    samples: SAMPLES.map(([r]) => r),
    regression: REGRESSION,
    shotCount: shots.length,
  },
  shots,
  measurements: results,
};
fs.writeFileSync(OUT_JSON, JSON.stringify(payload, null, 2));
console.log(JSON.stringify({ measured: Object.keys(results).length, shots: shots.length, out: OUT_JSON }));
