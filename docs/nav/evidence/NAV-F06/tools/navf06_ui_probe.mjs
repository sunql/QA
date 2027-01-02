/**
 * NAV-F06 · 四身份 + 优先身份 页面入口 / 深链 / 真实 API 响应探针（真实浏览器，禁止 mock）。
 *
 * 栈：frontend 5222 (vite dev) -> backend 8072 -> 5434/qa_metadata_test_navf06
 * 口令仅从 NAVF06_PASSWORD_FILE 读取，不落盘/不进证据。
 *
 * 用法：
 *   NAVF06_EVIDENCE_DIR=... NAVF06_SHOTS_DIR=... NAVF06_PASSWORD_FILE=/tmp/navf06_pw \
 *     node navf06_ui_probe.mjs
 */
import fs from "node:fs";
import path from "node:path";

const PLAYWRIGHT = path.resolve(
  process.env.NAVF06_PLAYWRIGHT ??
    "/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/nav-f01-f06/frontend/node_modules/playwright-core/index.mjs",
);
const { chromium } = await import(PLAYWRIGHT);

const BASE = process.env.NAVF06_BASE_URL ?? "http://127.0.0.1:5222";
const EVID = process.env.NAVF06_EVIDENCE_DIR ?? "";
const SHOTS = process.env.NAVF06_SHOTS_DIR ?? "";
const PW = fs.readFileSync(process.env.NAVF06_PASSWORD_FILE ?? "/tmp/navf06_pw", "utf8").trim();
if (!EVID || !SHOTS) throw new Error("缺少 NAVF06_EVIDENCE_DIR / NAVF06_SHOTS_DIR");
fs.mkdirSync(SHOTS, { recursive: true });

const CORE_TARGETS = [
  { id: "V01", code: "item.chat", path: "/chat" },
  { id: "V02", code: "item.home", path: "/home" },
  { id: "V03", code: "item.aiApplications", path: "/admin/ai-applications" },
  { id: "V07", code: "item.procurementChase", path: "/procurement/chase" },
  { id: "V08", code: "item.procurementRfq", path: "/procurement/rfq" },
  { id: "V09", code: "item.procurementBindings", path: "/procurement/bindings" },
  { id: "V10", code: "item.procurementKnowledge", path: "/procurement/knowledge" },
  { id: "V11", code: "item.agents", path: "/agents" },
  { id: "V12", code: "item.agentRuntime", path: "/agents/run" },
  { id: "V13", code: "item.agentOrchestration", path: "/agent-orchestrations" },
  { id: "V14", code: "item.agentTasks", path: "/agent-tasks" },
  { id: "V15", code: "item.researchSession", path: "/research" },
  { id: "V16", code: "item.researchCompare", path: "/research/compare" },
  { id: "V18", code: "item.wikiPages", path: "/admin/wiki-pages" },
  { id: "V22", code: "item.wikiGraph", path: "/admin/wiki-graph" },
  { id: "V24", code: "item.retrievalEval", path: "/retrieval-evals" },
  { id: "V25", code: "item.wikiConflicts", path: "/admin/wiki-conflicts" },
  { id: "V26", code: "item.wikiSuggestions", path: "/admin/wiki-suggestions" },
  { id: "V27", code: "item.wikiCoverage", path: "/admin/wiki-coverage" },
  { id: "V28", code: "item.wikiImport", path: "/admin/wiki-import" },
  { id: "V30", code: "item.dataDomains", path: "/data-domains" },
  { id: "V31", code: "item.businessObjects", path: "/business-objects" },
  { id: "V32", code: "item.kpiCatalog", path: "/kpi-catalog" },
  { id: "V33", code: "item.kpiGovernance", path: "/kpi-governance" },
  { id: "V34", code: "item.objectWorkbench", path: "/object-workbench" },
  { id: "V35", code: "item.localImport", path: "/local-import" },
  { id: "V36", code: "item.ontology", path: "/ontology" },
  { id: "V37", code: "item.ontologyProperties", path: "/ontology-properties" },
  { id: "V38", code: "item.discoveryReview", path: "/discovery-review" },
  { id: "V39", code: "item.semanticRelease", path: "/semantic-release" },
  { id: "V40", code: "item.features", path: "/features" },
  { id: "V41", code: "item.entityMapping", path: "/entity-mapping" },
  { id: "V42", code: "item.adminFeatureRules", path: "/admin/feature-rules" },
  { id: "V43", code: "item.dataQuality", path: "/data-quality" },
  { id: "V44", code: "item.dataQualityRuleParams", path: "/data-quality/rule-params" },
  { id: "V45", code: "item.dataQualityGenerate", path: "/data-quality/generate" },
  { id: "V46", code: "item.dataQualityReport", path: "/data-quality/reports" },
  { id: "V47", code: "item.lineage", path: "/lineage" },
  { id: "V61", code: "item.opsDashboard", path: "/ops-dashboard" },
  { id: "V63", code: "item.adminUsers", path: "/admin/users" },
  { id: "V66", code: "item.adminMenus", path: "/admin/menus" },
  { id: "V67", code: "item.profile", path: "/profile" },
  { id: "V68", code: "item.changePassword", path: "/change-password" },
  { id: "RET1", code: "item.supplier360", path: "/supplier-360" },
  { id: "RET2", code: "item.supplierRisk", path: "/supplier-risk" },
  { id: "RET3", code: "item.reports", path: "/reports" },
];

const EXTRA_TARGET_IDS = new Set([
  "V03", "V07", "V09", "V11", "V15", "V16", "V18", "V22", "V24", "V25", "V26",
  "V27", "V28", "V30", "V31", "V32", "V33", "V35", "V37", "V43", "V44", "V45",
  "V46", "V61", "V68", "RET1", "RET3",
]);
const EXTRA_TARGETS = CORE_TARGETS.filter((t) => EXTRA_TARGET_IDS.has(t.id));

const CORE_IDENTITIES = ["navf06_admin", "navf06_biz", "navf06_tech", "navf06_none"];
const EXTRA_IDENTITIES = ["navf06_dual", "navf06_po_chase", "navf06_po_design", "navf06_hidden_grant"];

// 选拍：优先项与关键身份（不拍全部，避免证据膨胀）
const SHOT_SET = new Set(
  [
    "navf06_admin:V03", "navf06_admin:V07", "navf06_admin:V09", "navf06_admin:V15",
    "navf06_admin:V25", "navf06_admin:V31", "navf06_admin:V33", "navf06_admin:RET1",
    "navf06_biz:V31", "navf06_biz:V30", "navf06_biz:V15",
    "navf06_tech:V43", "navf06_tech:V35", "navf06_tech:V33",
    "navf06_none:V31", "navf06_none:V30",
    "navf06_po_chase:V07", "navf06_po_design:V03",
    "navf06_hidden_grant:V09", "navf06_hidden_grant:V15",
  ].map((s) => s),
);

const browser = await chromium.launch({ headless: true });
const out = {
  schema: "navf06-ui-probe/v1",
  capturedAt: new Date().toISOString(),
  baseUrl: BASE,
  identities: {},
  screenshots: [],
};
let consoleErrorCount = 0;

async function login(username, viewport) {
  const context = await browser.newContext({
    baseURL: BASE,
    locale: "zh-CN",
    colorScheme: "light",
    deviceScaleFactor: 1,
    viewport,
  });
  const page = await context.newPage();
  page.on("pageerror", () => {
    consoleErrorCount += 1;
  });
  await page.goto("/login", { waitUntil: "domcontentloaded" });
  await page.locator('input[autocomplete="username"]').fill(username);
  await page.locator('input[autocomplete="current-password"]').fill(PW);
  await page.locator('button[type="submit"]').click();
  await page.waitForURL((u) => !u.pathname.startsWith("/login"), { timeout: 25000 });
  await page.waitForFunction(() => !document.querySelector('[data-testid="center-loading"]'), undefined, {
    timeout: 15000,
  }).catch(() => undefined);
  await page.waitForTimeout(600);
  return { context, page };
}

async function probeTarget(page, username, target) {
  let apiCalls = [];
  const onResponse = (resp) => {
    const url = resp.url();
    if (url.includes("/api/v1/")) {
      let p = url.split("/api/v1")[1] || "";
      p = p.split("?")[0];
      apiCalls.push({ method: resp.request().method(), path: p, status: resp.status() });
    }
  };
  page.on("response", onResponse);
  await page.goto(target.path, { waitUntil: "domcontentloaded" }).catch(() => undefined);
  await page.waitForFunction(() => !document.querySelector('[data-testid="center-loading"]'), undefined, {
    timeout: 10000,
  }).catch(() => undefined);
  await page
    .waitForFunction(() => !document.querySelector(".ant-spin-spinning, .ant-skeleton-active"), undefined, {
      timeout: 8000,
    })
    .catch(() => undefined);
  await page.waitForTimeout(500);
  const dom = await page.evaluate(() => {
    const text = (document.body?.innerText ?? "").slice(0, 4000);
    const navActive = Array.from(document.querySelectorAll('[data-nav-item][aria-current="page"]'))
      .map((el) => el.getAttribute("data-nav-item"))
      .slice(0, 4);
    const alerts = Array.from(document.querySelectorAll(".ant-alert"))
      .map((el) => (el.textContent ?? "").trim().slice(0, 160))
      .slice(0, 5);
    const h1 = Array.from(document.querySelectorAll("h1"))
      .map((el) => (el.textContent ?? "").trim().slice(0, 60))
      .slice(0, 3);
    return {
      url: location.pathname + location.search,
      title: document.title,
      h1,
      h1Count: document.querySelectorAll("h1").length,
      pageHeaderCount: document.querySelectorAll('[data-testid="page-header"]').length,
      centerEmpty: document.querySelector('[data-testid="center-empty"]') !== null,
      centerWorkspace: document.querySelector('[data-testid="center-workspace"]') !== null,
      navActive,
      alerts,
      tables: document.querySelectorAll("table").length,
      flags: {
        emptyMenu: text.includes("暂无授权菜单"),
        denied: text.includes("无权限") || text.includes("没有权限") || text.includes("禁止访问"),
        needAdmin: text.includes("需要管理员权限") || text.includes("需要 admin"),
        requestFailed: text.includes("请求失败"),
        forbidden403: text.includes("403") || text.includes("HTTP 403"),
        notFound: text.includes("404") || text.includes("页面不存在"),
      },
    };
  });
  page.off("response", onResponse);
  const apiDedup = [];
  const seen = new Set();
  for (const c of apiCalls) {
    const key = `${c.method} ${c.path} ${c.status}`;
    if (!seen.has(key)) {
      seen.add(key);
      apiDedup.push(c);
    }
  }
  let shot = false;
  if (SHOT_SET.has(`${username}:${target.id}`)) {
    const file = `${username}_${target.id}.png`;
    await page.screenshot({ path: path.join(SHOTS, file) });
    out.screenshots.push({ file, identity: username, target: target.id, url: dom.url });
    shot = true;
  }
  return {
    targetId: target.id,
    code: target.code,
    requestedPath: target.path,
    actualPath: dom.url,
    h1: dom.h1,
    h1Count: dom.h1Count,
    pageHeaderCount: dom.pageHeaderCount,
    centerEmpty: dom.centerEmpty,
    centerWorkspace: dom.centerWorkspace,
    navActive: dom.navActive,
    alerts: dom.alerts,
    tables: dom.tables,
    flags: dom.flags,
    apiCalls: apiDedup.slice(0, 20),
    screenshot: shot ? `shots/${username}_${target.id}.png` : null,
  };
}

for (const username of CORE_IDENTITIES) {
  const { context, page } = await login(username, { width: 1440, height: 900 });
  const landing = new URL(page.url());
  const results = [];
  for (const target of CORE_TARGETS) {
    results.push(await probeTarget(page, username, target));
  }
  out.identities[username] = {
    landing: landing.pathname + landing.search,
    targets: results,
  };
  await context.close();
  console.log(`done ${username}: ${results.length} targets`);
}

for (const username of EXTRA_IDENTITIES) {
  const { context, page } = await login(username, { width: 1440, height: 900 });
  const landing = new URL(page.url());
  const results = [];
  for (const target of EXTRA_TARGETS) {
    results.push(await probeTarget(page, username, target));
  }
  out.identities[username] = {
    landing: landing.pathname + landing.search,
    targets: results,
  };
  await context.close();
  console.log(`done ${username}: ${results.length} targets`);
}

out.consoleErrorCount = consoleErrorCount;
await browser.close();
fs.writeFileSync(path.join(EVID, "ui-probe.json"), JSON.stringify(out, null, 1) + "\n", "utf8");
console.log(`ok screenshots=${out.screenshots.length} consoleErrors=${consoleErrorCount}`);
