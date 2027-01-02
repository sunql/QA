/**
 * NAV-F05 · C 线批次 1 余 24 页 + 批次 2 5 页 改后真实浏览器实测
 * （Playwright 真实运行 + 真实隔离后端 + 真实数据，禁 mock/静态 HTML/改 DOM）。
 *
 * 目标栈：vite 5225 → uvicorn 127.0.0.1:8075 → 5434/qa_metadata_test_navf05（0235）。
 * 输出：docs/nav/evidence/NAV-F05/03_c_batch_measure.json
 * 截图：docs/nav/ui/shots/nav-f05/（追加，不覆盖 A 的 10 张）
 *
 * 环境变量：NAVF05_BASE_URL / NAVF05_PASSWORD_FILE（默认 /tmp/navf05_pw）
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, "../../../..");
const PLAYWRIGHT =
  process.env.NAVF05_PLAYWRIGHT ?? path.join(ROOT, "frontend/node_modules/playwright-core/index.mjs");
const { chromium } = await import(PLAYWRIGHT);

const BASE = process.env.NAVF05_BASE_URL ?? "http://127.0.0.1:5225";
const PW_FILE = process.env.NAVF05_PASSWORD_FILE ?? "/tmp/navf05_pw";
const USERNAME = "navf05_admin";
const PW = fs.readFileSync(PW_FILE, "utf8").trim();
const OUT_JSON = path.join(HERE, "03_c_batch_measure.json");
const SHOTS_DIR = path.join(ROOT, "docs/nav/ui/shots/nav-f05");

/** 批次 1 余 24 页（含 DataQualityPage 一文三路由）。 */
const BATCH1 = [
  ["/admin/feature-rules", "admin_feature_rules", "V42"],
  ["/agent-tasks", "agent_tasks", "V14"],
  ["/agents", "agents", "V11"],
  ["/agents/run", "agents_run", "V12"],
  ["/business-objects/QUOT", "business_object_detail", "V73"],
  ["/data-quality", "data_quality", "V43"],
  ["/data-quality/generate", "data_quality_generate", "V45"],
  ["/data-quality/reports", "data_quality_reports", "V46"],
  ["/data-quality/reports/compare", "data_quality_report_compare", "V46-sub"],
  ["/data-quality/reports/new", "data_quality_report_new", "V46-sub"],
  ["/data-quality/rule-params", "data_quality_rule_params", "V44"],
  ["/data-quality/rules/batch-create", "data_quality_rule_batch_create", "V44-sub"],
  ["/discovery-review", "discovery_review", "V38"],
  ["/entity-mapping", "entity_mapping", "V41"],
  ["/features", "features", "V40"],
  ["/kpi-catalog", "kpi_catalog", "V32"],
  ["/kpi-governance", "kpi_governance", "V33"],
  ["/local-import", "local_import", "V35"],
  ["/object-workbench", "object_workbench", "V34"],
  ["/ontology-properties", "ontology_properties", "V37"],
  ["/procurement/bindings", "procurement_bindings", "V09"],
  ["/research", "research_list", "V15"],
  ["/research/history", "research_history", "V15-sub"],
  ["/semantic-release", "semantic_release", "V39"],
];

/** 批次 2 5 页。 */
const BATCH2 = [
  ["/home", "home", "V02"],
  ["/admin/wiki-conflicts", "admin_wiki_conflicts", "V25"],
  ["/admin/wiki-suggestions", "admin_wiki_suggestions", "V26"],
  ["/admin/wiki-coverage", "admin_wiki_coverage", "V27"],
  ["/documents/workbook-review/303", "workbook_review_303", "workbook"],
];

const ALL = [...BATCH1, ...BATCH2].map(([route, slug, scene]) => ({ route, slug, scene }));

/** 1920 观察 + 覆盖敏感路由（此前横滚的 6 页等）。 */
const SHOT_1920_SLUGS = new Set([
  "agents",
  "features",
  "kpi_catalog",
  "data_quality",
  "data_quality_rule_params",
  "data_quality_reports",
  "home",
]);

/** 暗色 / 英文 / 窄屏 抽查路由。 */
const SUB_SET = [
  "/home",
  "/features",
  "/kpi-catalog",
  "/data-quality",
  "/agents",
  "/business-objects/QUOT",
  "/documents/workbook-review/303",
];
const SUB_META = new Map(ALL.map((x) => [x.route, x]));

const shots = [];
const measurements = {};
const assertions = { failures: [], checked: 0 };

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
      alerts: Array.from(document.querySelectorAll(".ant-alert")).filter(vis).map((e) => (e.textContent ?? "").trim().slice(0, 160)).slice(0, 6),
      toasts: Array.from(document.querySelectorAll(".ant-message-notice")).map((e) => (e.textContent ?? "").trim()).slice(0, 5),
      hasTable: document.querySelectorAll("table").length > 0,
      tableCount: document.querySelectorAll("table").length,
      hasEmpty: Boolean(document.querySelector(".ant-empty")),
      greetingBar: Boolean(document.querySelector('[data-testid="home-greeting-bar"]')),
      homeMetrics: document.querySelectorAll('[data-testid="home-metrics-row"], .home-metrics-row, [data-testid^="home-metric"]').length,
      featureAccessDenied: Boolean(document.querySelector('[data-testid="feature-access-denied"]')),
      centerEmpty: Boolean(document.querySelector('[data-testid="center-empty"]')),
      bodyTextSample: (document.body.innerText ?? "").slice(0, 220).replace(/\s+/g, " "),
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

function checkRoute(key, m, meta, opts = {}) {
  const { route, scene } = meta;
  const isHome = route === "/home";
  const dark = Boolean(opts.dark);
  const issues = [];
  assertions.checked += 1;
  if (m.visibleH1Count !== 1) {
    issues.push(`可见 h1 数量=${m.visibleH1Count}（期望 1）`);
  } else if (!isHome) {
    if (!m.h1s[0]?.inPageHeader) issues.push("h1 不在 PageHeader 内");
    if (!dark) {
      if (m.h1s[0]?.fontSize !== "20px") issues.push(`h1 字号=${m.h1s[0]?.fontSize}（期望 20px）`);
      if (m.h1s[0]?.fontWeight !== "600") issues.push(`h1 字重=${m.h1s[0]?.fontWeight}（期望 600）`);
    }
  } else {
    if (!dark) {
      if (m.h1s[0]?.fontSize !== "20px") issues.push(`/home h1 字号=${m.h1s[0]?.fontSize}（期望 20px）`);
      if (m.h1s[0]?.fontWeight !== "600") issues.push(`/home h1 字重=${m.h1s[0]?.fontWeight}（期望 600）`);
    }
    if (m.pageHeaderCount !== 0) issues.push(`/home 不应改 PageHeader（pageHeaderCount=${m.pageHeaderCount}）`);
    if (!m.greetingBar) issues.push("/home 问候条缺失");
  }
  if (m.effectiveInset !== 24) issues.push(`effectiveInset=${m.effectiveInset}（期望 24）`);
  if (!dark && m.shellPaddingLeft !== 24) issues.push(`壳 paddingLeft=${m.shellPaddingLeft}（期望 24）`);
  if (!dark && m.rootPaddingLeft !== 0) issues.push(`页根 paddingLeft=${m.rootPaddingLeft}（期望 0）`);
  if (m.horizontalOverflow) {
    issues.push(`页面横滚 scrollWidth=${m.scrollWidth} > clientWidth=${m.clientWidth}`);
  }
  if (issues.length > 0) {
    assertions.failures.push({ key, route, scene, issues });
  }
}

const browser = await chromium.launch({ headless: true });
const startedAt = new Date().toISOString();
try {
  // 1) 浅色中文：全部路由 × 1440 / 1920
  const ctx = await browser.newContext({ baseURL: BASE, locale: "zh-CN", colorScheme: "light", deviceScaleFactor: 1, viewport: { width: 1440, height: 900 } });
  const page = await ctx.newPage();
  const consoleErrors = [];
  page.on("pageerror", (e) => consoleErrors.push(String(e).slice(0, 160)));
  await login(page);
  for (const meta of ALL) {
    for (const vp of [{ width: 1440, height: 900 }, { width: 1920, height: 1080 }]) {
      const key = `${meta.route}@${vp.width}x${vp.height}`;
      await page.setViewportSize(vp);
      const errBefore = consoleErrors.length;
      await page.goto(meta.route, { waitUntil: "domcontentloaded" });
      await settle(page);
      const m = await measure(page);
      m.route = meta.route;
      m.scene = meta.scene;
      m.batch = BATCH1.some((r) => r[0] === meta.route) ? 1 : 2;
      m.consoleErrorCount = consoleErrors.length - errBefore;
      measurements[key] = m;
      if (vp.width === 1440) {
        await shoot(page, `c_${meta.slug}_after_1440x900`);
      } else if (SHOT_1920_SLUGS.has(meta.slug)) {
        await shoot(page, `c_${meta.slug}_after_1920x1080`);
      }
      checkRoute(key, m, meta);
    }
  }

  // 2) 返回状态抽查：/features → /data-quality → 后退回 /features
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/features", { waitUntil: "domcontentloaded" });
  await settle(page);
  await page.goto("/data-quality", { waitUntil: "domcontentloaded" });
  await settle(page);
  await page.goBack();
  await settle(page);
  const flowBack = await measure(page);
  flowBack.route = "flow:features->data-quality->back";
  measurements["flow:features->data-quality->back"] = flowBack;
  const flowMeta = { route: "/features", scene: "flow" };
  checkRoute("flow:features->data-quality->back", flowBack, flowMeta);
  if (!flowBack.url.startsWith("/features")) {
    assertions.failures.push({ key: "flow:back", route: "/features", scene: "flow", issues: [`后退落地 ${flowBack.url}（期望 /features）`] });
  }
  await ctx.close();

  // 3) 暗色 1440（抽查）
  const darkCtx = await browser.newContext({ baseURL: BASE, locale: "zh-CN", colorScheme: "light", deviceScaleFactor: 1, viewport: { width: 1440, height: 900 } });
  const darkPage = await darkCtx.newPage();
  await login(darkPage);
  await darkPage.goto(SUB_SET[0], { waitUntil: "domcontentloaded" });
  await settle(darkPage);
  await toggleDark(darkPage);
  for (const route of SUB_SET) {
    const meta = SUB_META.get(route);
    if (!meta) continue;
    await darkPage.goto(route, { waitUntil: "domcontentloaded" });
    await settle(darkPage);
    const m = await measure(darkPage);
    m.route = route;
    const key = `${route}@dark_1440x900`;
    measurements[key] = m;
    await shoot(darkPage, `c_${meta.slug}_after_dark_1440x900`);
    checkRoute(key, m, meta, { dark: true });
  }
  await darkCtx.close();

  // 4) 英文 1440（抽查；语言仅内存态，进路由后再切换）
  for (const route of SUB_SET) {
    const meta = SUB_META.get(route);
    if (!meta) continue;
    const enCtx = await browser.newContext({ baseURL: BASE, locale: "zh-CN", colorScheme: "light", deviceScaleFactor: 1, viewport: { width: 1440, height: 900 } });
    const enPage = await enCtx.newPage();
    await login(enPage);
    await enPage.goto(route, { waitUntil: "domcontentloaded" });
    await settle(enPage);
    await switchEnglish(enPage);
    await settle(enPage);
    const m = await measure(enPage);
    m.route = route;
    const key = `${route}@en_1440x900`;
    measurements[key] = m;
    await shoot(enPage, `c_${meta.slug}_after_en_1440x900`);
    checkRoute(key, m, meta);
    await enCtx.close();
  }

  // 5) 窄屏 1024 抽查（桌面上下文 1024×768）
  const narrowCtx = await browser.newContext({ baseURL: BASE, locale: "zh-CN", colorScheme: "light", deviceScaleFactor: 1, viewport: { width: 1024, height: 768 } });
  const narrowPage = await narrowCtx.newPage();
  await login(narrowPage);
  for (const route of SUB_SET) {
    const meta = SUB_META.get(route);
    if (!meta) continue;
    await narrowPage.goto(route, { waitUntil: "domcontentloaded" });
    await settle(narrowPage);
    const m = await measure(narrowPage);
    m.route = route;
    const key = `${route}@1024x768`;
    measurements[key] = m;
    await shoot(narrowPage, `c_${meta.slug}_after_1024x768`);
    checkRoute(key, m, meta);
  }
  await narrowCtx.close();

  // 6) 关键回归：A 样板页未被 C 改动破坏（1440 抽查）
  const regCtx = await browser.newContext({ baseURL: BASE, locale: "zh-CN", colorScheme: "light", deviceScaleFactor: 1, viewport: { width: 1440, height: 900 } });
  const regPage = await regCtx.newPage();
  await login(regPage);
  for (const route of ["/agent-orchestrations", "/data-domains", "/business-objects", "/applications"]) {
    await regPage.goto(route, { waitUntil: "domcontentloaded" });
    await settle(regPage);
    const m = await measure(regPage);
    m.route = route;
    measurements[`${route}@1440x900`] = m;
    const meta = { route, scene: "regression" };
    checkRoute(`${route}@1440x900`, m, meta);
  }
  await regCtx.close();
} finally {
  await browser.close();
}

const payload = {
  meta: {
    task: "NAV-F05-C",
    date: "2027-01-02",
    baseUrl: BASE,
    identity: "合成 admin（navf05_admin，专用隔离库 qa_metadata_test_navf05）",
    startedAt,
    finishedAt: new Date().toISOString(),
    routesBatch1: BATCH1.map(([route]) => route),
    routesBatch2: BATCH2.map(([route]) => route),
    subSet: SUB_SET,
    shotCount: shots.length,
    assertionsChecked: assertions.checked,
    assertionFailureCount: assertions.failures.length,
  },
  assertions,
  shots,
  measurements,
};
fs.writeFileSync(OUT_JSON, JSON.stringify(payload, null, 2));
console.log(JSON.stringify({ measured: Object.keys(measurements).length, shots: shots.length, checked: assertions.checked, failures: assertions.failures.length, out: OUT_JSON }, null, 2));
if (assertions.failures.length > 0) console.log(JSON.stringify(assertions.failures.slice(0, 10), null, 2));
process.exit(assertions.failures.length > 0 ? 1 : 0);
