/**
 * Q4-D04 · 全站回归缺口视口补证采集（真实浏览器 + 真实后端 + 真实数据，禁止 mock）。
 *
 * 目标栈：vite dev 5214 → uvicorn 127.0.0.1:8064 → 5434/qa_metadata_test_q4d04（alembic 0235）。
 * 只补 10_UI逐视口取证.csv 中「原有三轮证据未覆盖」的场景×视口（66 行）：
 *   - A 组（20 场景 × 1440/1920）：V09、V11–V16、V30、V33、V35、V37–V46
 *   - B 组（14 场景）：V07/V34/V69/V70 缺 1920/1280/1024/390；
 *     V08/V10/V25/V26/V27/V32/V36/V47/V73/V74 缺 1920
 *
 * 截图：docs/nav/ui/shots/q4-d04/（新目录，不改写任何既有截图）
 * 证据：Harness/changes/2027-01-01-q4-d04-full-site-regression/evidence/q4d04-capture.json
 *
 * 环境变量：
 *   Q4D04_BASE_URL / Q4D04_SHOTS_DIR / Q4D04_EVIDENCE_DIR / Q4D04_PASSWORD_FILE
 */
import fs from "node:fs";
import path from "node:path";

const PLAYWRIGHT =
  process.env.Q4D04_PLAYWRIGHT ??
  "/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/q4-d04/frontend/node_modules/playwright-core/index.mjs";
const { chromium } = await import(PLAYWRIGHT);

const BASE = process.env.Q4D04_BASE_URL ?? "http://127.0.0.1:5214";
const SHOTS = process.env.Q4D04_SHOTS_DIR ?? "";
const EVID = process.env.Q4D04_EVIDENCE_DIR ?? "";
const PW = fs.readFileSync(process.env.Q4D04_PASSWORD_FILE ?? "/tmp/q4d04_pw", "utf8").trim();

if (!SHOTS || !EVID) throw new Error("缺少 Q4D04_SHOTS_DIR / Q4D04_EVIDENCE_DIR");
fs.mkdirSync(SHOTS, { recursive: true });
fs.mkdirSync(EVID, { recursive: true });

const shotsTaken = [];
const measurements = {};
const flows = {};
const consoleErrors = [];

const browser = await chromium.launch({ headless: true });

async function login(username, viewport = { width: 1440, height: 900 }, opts = {}) {
  const context = await browser.newContext({
    baseURL: BASE,
    locale: "zh-CN",
    colorScheme: "light",
    deviceScaleFactor: 1,
    viewport,
    isMobile: opts.mobile ?? false,
    hasTouch: opts.mobile ?? false,
  });
  const page = await context.newPage();
  page.on("pageerror", (err) =>
    consoleErrors.push({ user: username, type: "pageerror", message: String(err).slice(0, 300) }),
  );
  page.on("console", (msg) => {
    if (msg.type() === "error") consoleErrors.push({ user: username, type: "console", message: msg.text().slice(0, 220) });
  });
  await page.goto("/login", { waitUntil: "domcontentloaded" });
  await page.locator('input[autocomplete="username"]').fill(username);
  await page.locator('input[autocomplete="current-password"]').fill(PW);
  await page.locator('button[type="submit"]').click();
  await page.waitForURL((u) => !u.pathname.startsWith("/login"), { timeout: 25000 });
  return { context, page };
}

async function waitShell(page) {
  await page
    .waitForFunction(() => !document.querySelector('[data-testid="center-loading"]'), undefined, { timeout: 25000 })
    .catch(() => undefined);
  await page
    .waitForFunction(() => !document.querySelector(".ant-spin-spinning, .ant-skeleton-active"), undefined, { timeout: 12000 })
    .catch(() => undefined);
  await page.waitForTimeout(700);
}

async function goto(page, route) {
  await page.goto(route, { waitUntil: "domcontentloaded" });
  await waitShell(page);
  await page.waitForTimeout(400);
}

async function shoot(page, name) {
  const file = `${name}.png`;
  await page.screenshot({ path: path.join(SHOTS, file) });
  shotsTaken.push({ file: `docs/nav/ui/shots/q4-d04/${file}`, url: page.url(), viewport: page.viewportSize() });
  return file;
}

async function measure(page) {
  return page.evaluate(() => {
    const style = (el) => {
      if (!el) return null;
      const s = getComputedStyle(el);
      return { fontSize: s.fontSize, fontWeight: s.fontWeight, color: s.color };
    };
    const h1 = document.querySelector('[data-testid="page-header"] h1');
    const scroll = document.querySelector('[data-testid="center-workspace-scroll"]');
    const el = scroll ?? document.scrollingElement;
    return {
      url: location.pathname + location.search,
      title: document.title,
      h1Text: h1 ? (h1.textContent ?? "").trim() : null,
      h1Style: style(h1),
      h1Count: document.querySelectorAll("h1").length,
      h2Count: document.querySelectorAll("h2").length,
      pageHeaderCount: document.querySelectorAll('[data-testid="page-header"]').length,
      scrollWidth: scroll ? scroll.scrollWidth : null,
      clientWidth: scroll ? scroll.clientWidth : null,
      docScrollWidth: document.documentElement.scrollWidth,
      innerWidth: window.innerWidth,
      horizontalOverflow:
        scroll != null && scroll.scrollWidth > scroll.clientWidth + 1
          ? true
          : document.documentElement.scrollWidth > window.innerWidth + 1,
      alerts: Array.from(document.querySelectorAll(".ant-alert"))
        .map((e) => (e.textContent ?? "").trim().slice(0, 160))
        .slice(0, 6),
      toasts: Array.from(document.querySelectorAll(".ant-message-notice"))
        .map((e) => (e.textContent ?? "").trim())
        .slice(0, 6),
      tables: document.querySelectorAll("table").length,
      tableRows: document.querySelectorAll("tbody tr").length,
      cards: document.querySelectorAll("[data-card-surface]").length,
      tabs: Array.from(document.querySelectorAll('[role="tab"]'))
        .map((e) => (e.textContent ?? "").trim())
        .slice(0, 12),
      activeTab: (document.querySelector('[role="tab"][aria-selected="true"]')?.textContent ?? "").trim() || null,
      mobileNav: document.querySelector('[data-testid="center-mobile-nav"]') !== null,
      desktopRail: document.querySelector('[data-testid="center-rail"]') !== null,
      secondaryVisible: (() => {
        const e = document.querySelector('[data-testid="center-secondary"]');
        if (!e) return false;
        const r = e.getBoundingClientRect();
        return r.width > 0 && r.height > 0;
      })(),
      topbarH: (() => {
        const e = document.querySelector('[data-testid="center-topbar"]');
        return e ? Math.round(e.getBoundingClientRect().height) : null;
      })(),
      outOfScope: document.querySelector('[data-testid="procurement-workspace-out-of-scope"]') !== null,
      centerEmpty: document.querySelector('[data-testid="center-empty"]') !== null,
      authDenied: document.querySelector('[data-testid="ai-app-auth-denied"]') !== null,
      rawKeyLike: Array.from(document.querySelectorAll("body *"))
        .map((e) => (e.childElementCount === 0 ? (e.textContent ?? "").trim() : ""))
        .filter((t) => /^[a-z]+\.[a-zA-Z0-9_.]+$/.test(t))
        .slice(0, 5),
      bodyTextSample: (document.body.innerText ?? "").slice(0, 200).replace(/\s+/g, " "),
    };
  });
}

async function captureRow(page, scenario, name, route, vpName, opts = {}) {
  await goto(page, route);
  const m = await measure(page);
  measurements[`${scenario}_${name}_${vpName}`] = m;
  await shoot(page, `${scenario}_${name}_${vpName}`);
  if (opts.menu) {
    const btn = page.locator('[data-testid="center-menu-button"]');
    if (await btn.count()) {
      await btn.first().click();
      await page.locator('[data-testid="center-mobile-nav"]').waitFor({ state: "visible", timeout: 8000 }).catch(() => undefined);
      measurements[`${scenario}_${name}_${vpName}_menu`] = await measure(page);
      await shoot(page, `${scenario}_${name}_${vpName}_menu`);
    }
  }
}

// ─── A 组：20 场景 × 1440/1920 ──────────────────────────────────────────
const A = [
  ["V09", "procurement_bindings", "/procurement/bindings"],
  ["V11", "agents", "/agents"],
  ["V12", "agents_run", "/agents/run"],
  ["V13", "agent_orchestrations", "/agent-orchestrations"],
  ["V14", "agent_tasks", "/agent-tasks"],
  ["V15", "research", "/research"],
  ["V16", "research_compare", "/research/compare"],
  ["V30", "data_domains", "/data-domains"],
  ["V33", "kpi_governance", "/kpi-governance"],
  ["V35", "local_import", "/local-import"],
  ["V37", "ontology_properties", "/ontology-properties"],
  ["V38", "discovery_review", "/discovery-review"],
  ["V39", "semantic_release", "/semantic-release"],
  ["V40", "features", "/features"],
  ["V41", "entity_mapping", "/entity-mapping"],
  ["V42", "admin_feature_rules", "/admin/feature-rules"],
  ["V43", "data_quality", "/data-quality"],
  ["V44", "data_quality_rule_params", "/data-quality/rule-params"],
  ["V45", "data_quality_generate", "/data-quality/generate"],
  ["V46", "data_quality_reports", "/data-quality/reports"],
];

const admin = await login("q4d04_admin");
for (const [scenario, name, route] of A) {
  for (const vp of [
    { width: 1440, height: 900 },
    { width: 1920, height: 1080 },
  ]) {
    await admin.page.setViewportSize(vp);
    await captureRow(admin.page, scenario, name, route, `${vp.width}x${vp.height}`);
  }
}

// ─── B 组：缺 1920（单视口） ─────────────────────────────────────────────
const B1920 = [
  ["V08", "procurement_rfq", "/procurement/rfq"],
  ["V10", "procurement_knowledge", "/procurement/knowledge"],
  ["V25", "wiki_conflicts", "/admin/wiki-conflicts"],
  ["V26", "wiki_suggestions", "/admin/wiki-suggestions"],
  ["V27", "wiki_coverage", "/admin/wiki-coverage"],
  ["V32", "kpi_catalog", "/kpi-catalog"],
  ["V36", "ontology", "/ontology?perspective=technical"],
  ["V47", "lineage", "/lineage"],
  ["V73", "object_detail", "/business-objects/AR"],
  ["V74", "ontology_drafts", "/ontology?tab=drafts&perspective=technical"],
];
await admin.page.setViewportSize({ width: 1920, height: 1080 });
for (const [scenario, name, route] of B1920) {
  await captureRow(admin.page, scenario, name, route, "1920x1080");
}
await admin.context.close();

// ─── B 组：V07 / V34 / V69 / V70 缺 1920、1280、1024、390 ─────────────────
const B4 = [
  ["V07", "procurement_chase", "/procurement/chase"],
  ["V34", "object_workbench", "/object-workbench"],
  ["V69", "applications", "/applications"],
  ["V70", "procurement", "/procurement"],
];
const adminDesktop = await login("q4d04_admin");
for (const [scenario, name, route] of B4) {
  for (const vp of [
    { width: 1920, height: 1080 },
    { width: 1280, height: 800 },
    { width: 1024, height: 768 },
  ]) {
    await adminDesktop.page.setViewportSize(vp);
    await captureRow(adminDesktop.page, scenario, name, route, `${vp.width}x${vp.height}`);
  }
}
await adminDesktop.context.close();

const adminMobile = await login("q4d04_admin", { width: 390, height: 844 }, { mobile: true });
for (const [scenario, name, route] of B4) {
  await captureRow(adminMobile.page, scenario, name, route, "390x844", { menu: true });
}
await adminMobile.context.close();

// ─── 附加：V36 画布子视图（1920）与 V73 返回列表（1920） ──────────────────
const extra = await login("q4d04_admin");
await extra.page.setViewportSize({ width: 1920, height: 1080 });
await goto(extra.page, "/ontology?perspective=technical&tab=canvas");
measurements.V36_ontology_canvas_1920x1080 = await measure(extra.page);
await shoot(extra.page, "V36_ontology_canvas_1920x1080");
await extra.context.close();

await browser.close();

const out = {
  schema: "q4d04-capture/v1",
  capturedAt: new Date().toISOString(),
  baseUrl: BASE,
  shotCount: shotsTaken.length,
  shots: shotsTaken,
  measurements,
  flows,
  consoleErrors,
};
fs.writeFileSync(path.join(EVID, "q4d04-capture.json"), `${JSON.stringify(out, null, 2)}\n`, "utf8");
console.log(`captured ${shotsTaken.length} shots, ${Object.keys(measurements).length} measurements`);
