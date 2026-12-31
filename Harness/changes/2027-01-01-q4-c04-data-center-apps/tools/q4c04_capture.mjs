/**
 * Q4-C04 · UI-V14 第一轮（数据中心与应用中心）真实页面采集。
 *
 * 目标栈：vite dev 5211 → uvicorn 127.0.0.1:8061 → 5434/qa_metadata_test_q4c04（alembic 0235）。
 * 纪律：真实浏览器 + 真实后端 + 真实数据，禁止 mock / 禁止 page.route。
 * 截图：docs/nav/ui/shots/q4-c04/（新目录，不改写任何既有截图）
 * 证据：Harness/changes/2027-01-01-q4-c04-data-center-apps/evidence/
 *
 * 运行（cwd = frontend，以便加载 playwright-core）：
 *   Q4C04_BASE_URL=http://127.0.0.1:5211 \
 *   Q4C04_SHOTS_DIR=<abs>/docs/nav/ui/shots/q4-c04 \
 *   Q4C04_EVIDENCE_DIR=<abs>/Harness/changes/2027-01-01-q4-c04-data-center-apps/evidence \
 *   Q4C04_PASSWORD_FILE=/tmp/q4c04_pw \
 *     node <archive>/tools/q4c04_capture.mjs
 */
import fs from "node:fs";
import path from "node:path";

import { chromium } from "/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/q4-c04/frontend/node_modules/playwright-core/index.mjs";

const BASE = process.env.Q4C04_BASE_URL ?? "http://127.0.0.1:5211";
const SHOTS = process.env.Q4C04_SHOTS_DIR ?? "";
const EVID = process.env.Q4C04_EVIDENCE_DIR ?? "";
const PW = fs.readFileSync(process.env.Q4C04_PASSWORD_FILE ?? "/tmp/q4c04_pw", "utf8").trim();

if (!SHOTS || !EVID) throw new Error("缺少 Q4C04_SHOTS_DIR / Q4C04_EVIDENCE_DIR");
fs.mkdirSync(SHOTS, { recursive: true });
fs.mkdirSync(EVID, { recursive: true });

const shotsTaken = [];
const measurements = {};
const flows = {};
const consoleErrors = [];

function saveJson(name, data) {
  fs.writeFileSync(path.join(EVID, name), `${JSON.stringify(data, null, 2)}\n`, "utf8");
}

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
  page.on("pageerror", (err) => consoleErrors.push({ user: username, type: "pageerror", message: String(err) }));
  page.on("console", (msg) => {
    if (msg.type() === "error") consoleErrors.push({ user: username, type: "console", message: msg.text().slice(0, 200) });
  });
  await page.goto("/login", { waitUntil: "domcontentloaded" });
  await page.locator('input[autocomplete="username"]').fill(username);
  await page.locator('input[autocomplete="current-password"]').fill(PW);
  await page.locator('button[type="submit"]').click();
  await page.waitForURL((u) => !u.pathname.startsWith("/login"), { timeout: 25_000 });
  return { context, page };
}

async function waitShell(page) {
  await page
    .waitForFunction(() => !document.querySelector('[data-testid="center-loading"]'), undefined, {
      timeout: 25_000,
    })
    .catch(() => undefined);
  await page
    .waitForFunction(() => !document.querySelector(".ant-spin-spinning, .ant-skeleton-active"), undefined, {
      timeout: 15_000,
    })
    .catch(() => undefined);
  await page.waitForTimeout(700);
}

async function shoot(page, name, fullPage = false) {
  const file = `${name}.png`;
  await page.screenshot({ path: path.join(SHOTS, file), fullPage });
  shotsTaken.push({ file: `docs/nav/ui/shots/q4-c04/${file}`, fullPage, url: page.url(), viewport: page.viewportSize() });
  return file;
}

async function goto(page, route) {
  await page.goto(route, { waitUntil: "domcontentloaded" });
  await waitShell(page);
  await page.waitForTimeout(400);
}

async function measure(page) {
  return page.evaluate(() => {
    const rect = (el) => {
      if (!el) return null;
      const r = el.getBoundingClientRect();
      return { x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height) };
    };
    const style = (el) => {
      if (!el) return null;
      const s = getComputedStyle(el);
      return { fontSize: s.fontSize, fontWeight: s.fontWeight, color: s.color };
    };
    const h1 = document.querySelector('[data-testid="page-header"] h1');
    const scroll = document.querySelector('[data-testid="center-workspace-scroll"]');
    const navItems = Array.from(document.querySelectorAll('[data-testid="center-secondary"] [data-nav-item]')).map((e) =>
      e.getAttribute("data-nav-item"),
    );
    const wsNav = Array.from(document.querySelectorAll('[data-testid="procurement-workspace-nav"] [data-workspace-leaf]')).map((e) =>
      e.getAttribute("data-workspace-leaf"),
    );
    return {
      url: location.pathname + location.search,
      title: document.title,
      h1Text: h1 ? (h1.textContent ?? "").trim() : null,
      h1Style: style(h1),
      h1Count: document.querySelectorAll("h1").length,
      pageHeaderCount: document.querySelectorAll('[data-testid="page-header"]').length,
      secondaryTitle: (document.querySelector('[data-testid="center-secondary-title"]')?.textContent ?? "").trim() || null,
      secondaryNavItems: navItems,
      wsSlotCount: document.querySelectorAll('[data-testid="application-workspace-slot"]').length,
      wsSlotItems: Array.from(document.querySelectorAll('[data-testid="application-workspace-slot"] [data-nav-item]')).map((e) =>
        e.getAttribute("data-nav-item"),
      ),
      wsNavCount: document.querySelectorAll('[data-testid="procurement-workspace-nav"]').length,
      wsNavItems: wsNav,
      activeSecondaryLeaf: Array.from(document.querySelectorAll('[data-testid="center-secondary"] [data-nav-item][aria-current="page"]')).map((e) =>
        e.getAttribute("data-nav-item"),
      ),
      activeWorkspaceLeaf: Array.from(document.querySelectorAll('[data-testid="procurement-workspace-nav"] [aria-current="page"]')).map((e) =>
        e.getAttribute("data-workspace-leaf"),
      ),
      topbar: style(document.querySelector('[data-testid="center-topbar"]')),
      topbarRect: rect(document.querySelector('[data-testid="center-topbar"]')),
      workspaceRect: rect(document.querySelector('[data-testid="center-workspace"]')),
      workspaceScrollPad: scroll ? getComputedStyle(scroll).padding : null,
      scrollWidth: scroll ? scroll.scrollWidth : null,
      clientWidth: scroll ? scroll.clientWidth : null,
      docScrollWidth: document.documentElement.scrollWidth,
      innerWidth: window.innerWidth,
      alerts: Array.from(document.querySelectorAll(".ant-alert")).map((e) => (e.textContent ?? "").trim().slice(0, 160)),
      toasts: Array.from(document.querySelectorAll(".ant-message-notice")).map((e) => (e.textContent ?? "").trim()),
      cards: document.querySelectorAll("[data-card-surface]").length,
      appCards: Array.from(document.querySelectorAll('[data-testid^="ai-app-card-"]')).map((e) => e.getAttribute("data-testid")),
      procurementCards: document.querySelectorAll('[data-testid="application-directory-procurement-card"]').length,
      designEntries: document.querySelectorAll('[data-testid="application-directory-design"], [data-testid="application-directory-entry-item\\.aiApplications"]').length,
      authDenied: document.querySelector('[data-testid="ai-app-auth-denied"]') !== null,
      centerEmpty: document.querySelector('[data-testid="center-empty"]') !== null,
      noAccess: document.querySelector('[data-testid="procurement-workspace-no-access"]') !== null,
      outOfScope: document.querySelector('[data-testid="procurement-workspace-out-of-scope"]') !== null,
      redirectNoAccess: document.querySelector('[data-testid="procurement-workspace-redirect-no-access"]') !== null,
      designerOpen: document.querySelector('[data-testid="ai-app-designer"]') !== null,
      wizardOpen: document.querySelector('[data-testid="ai-designer-wizard"]') !== null,
      selectedTags: Array.from(document.querySelectorAll(".ant-tag")).filter((t) => (t.textContent ?? "").trim() === "已选中").length,
      detailOpen: document.querySelector('[data-testid="ai-app-detail"]') !== null,
      objectCards: document.querySelectorAll('[data-testid^="ont01-card-item-"]').length,
      objectCardCodes: Array.from(document.querySelectorAll('[data-testid^="ont01-card-item-"]')).map((e) =>
        (e.getAttribute("data-testid") ?? "").replace("ont01-card-item-", ""),
      ),
      mobileNav: document.querySelector('[data-testid="center-mobile-nav"]') !== null,
      desktopRail: document.querySelector('[data-testid="center-rail"]') !== null,
      secondaryVisible: (() => {
        const el = document.querySelector('[data-testid="center-secondary"]');
        if (!el) return false;
        const r = el.getBoundingClientRect();
        return r.width > 0 && r.height > 0;
      })(),
      tabs: Array.from(document.querySelectorAll('[role="tab"]')).map((e) => (e.textContent ?? "").trim()),
      activeTab: (document.querySelector('[role="tab"][aria-selected="true"]')?.textContent ?? "").trim() || null,
      bodyTextSample: (document.body.innerText ?? "").slice(0, 240).replace(/\s+/g, " "),
    };
  });
}

// ─── 1. 目标四条路由（V03–V06）1440 / 1920 ───────────────────────────────
const admin = await login("q4c04_admin");
for (const [route, name] of [
  ["/admin/ai-applications", "V03_ai_applications"],
  ["/procurement/copilot", "V04_procurement_copilot"],
  ["/procurement/agents", "V05_procurement_agents"],
  ["/procurement/pending-delivery", "V06_procurement_pending_delivery"],
]) {
  for (const vp of [
    { width: 1440, height: 900 },
    { width: 1920, height: 1080 },
  ]) {
    await admin.page.setViewportSize(vp);
    await goto(admin.page, route);
    await admin.page.waitForTimeout(600);
    measurements[`${name}_${vp.width}x${vp.height}`] = await measure(admin.page);
    await shoot(admin.page, `${name}_${vp.width}x${vp.height}`);
  }
}

// ─── 2. 暗色 / 英文（V03 / V04 / V05 / V06）──────────────────────────────
async function toggleDark(page) {
  await page.locator('[data-testid="user-menu-trigger"]').click();
  await page.locator('[data-testid="user-menu-theme-toggle"]').waitFor({ state: "visible", timeout: 10_000 });
  await page.locator('[data-testid="user-menu-theme-toggle"]').click();
  await page.waitForTimeout(900);
}
async function switchEnglish(page) {
  await page.locator('[data-testid="user-menu-trigger"]').click();
  const en = page.locator(".ant-dropdown-menu-item", { hasText: /^EN$/ }).first();
  await en.waitFor({ state: "visible", timeout: 10_000 });
  await en.click();
  await page.waitForTimeout(900);
}

const darkAdmin = await login("q4c04_admin");
for (const [route, name] of [
  ["/admin/ai-applications", "V03_ai_applications"],
  ["/procurement/copilot", "V04_procurement_copilot"],
  ["/procurement/agents", "V05_procurement_agents"],
  ["/procurement/pending-delivery", "V06_procurement_pending_delivery"],
]) {
  await darkAdmin.page.setViewportSize({ width: 1440, height: 900 });
  await goto(darkAdmin.page, route);
  await toggleDark(darkAdmin.page);
  measurements[`${name}_dark_1440x900`] = await measure(darkAdmin.page);
  await shoot(darkAdmin.page, `${name}_dark_1440x900`);
  // 切回浅色，避免影响下一条
  await toggleDark(darkAdmin.page);
}

const enAdmin = await login("q4c04_admin");
for (const [route, name] of [
  ["/admin/ai-applications", "V03_ai_applications"],
  ["/procurement/copilot", "V04_procurement_copilot"],
  ["/procurement/agents", "V05_procurement_agents"],
  ["/procurement/pending-delivery", "V06_procurement_pending_delivery"],
]) {
  await enAdmin.page.setViewportSize({ width: 1440, height: 900 });
  await goto(enAdmin.page, route);
  await switchEnglish(enAdmin.page);
  measurements[`${name}_en_1440x900`] = await measure(enAdmin.page);
  await shoot(enAdmin.page, `${name}_en_1440x900`);
}

// ─── 3. V76 设计器打开态（1440 / 1920）+ 返回保留状态 ───────────────────
const designerCtx = await login("q4c04_admin");
for (const vp of [
  { width: 1440, height: 900 },
  { width: 1920, height: 1080 },
]) {
  await designerCtx.page.setViewportSize(vp);
  await goto(designerCtx.page, "/admin/ai-applications");
  await designerCtx.page.locator('[data-testid^="ai-app-card-"] button:has-text("查看详情")').first().click();
  await designerCtx.page.waitForTimeout(900);
  await designerCtx.page.locator('[data-testid^="ai-app-open-designer-"]').first().click();
  await designerCtx.page.waitForFunction(() => document.querySelector('[data-testid="ai-designer-wizard"]') !== null, undefined, {
    timeout: 15_000,
  });
  await designerCtx.page.waitForTimeout(1200);
  const info = await designerCtx.page.evaluate(() => {
    const wiz = document.querySelector('[data-testid="ai-designer-wizard"]');
    const steps = document.querySelector('[data-testid="ai-designer-steps"]');
    const scroll = document.querySelector('[data-testid="center-workspace-scroll"]');
    const rect = (el) => {
      if (!el) return null;
      const r = el.getBoundingClientRect();
      return { x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height) };
    };
    return {
      wizardRect: rect(wiz),
      wizardScrollW: wiz ? wiz.scrollWidth : null,
      wizardClientW: wiz ? wiz.clientWidth : null,
      stepsScrollW: steps ? steps.scrollWidth : null,
      stepsClientW: steps ? steps.clientWidth : null,
      scrollW: scroll ? scroll.scrollWidth : null,
      clientW: scroll ? scroll.clientWidth : null,
      stepsLabels: Array.from(document.querySelectorAll('[data-testid="ai-designer-steps"] .ant-steps-item-title')).map((e) =>
        (e.textContent ?? "").trim(),
      ),
    };
  });
  measurements[`V76_designer_${vp.width}x${vp.height}`] = info;
  await designerCtx.page.locator('[data-testid="ai-designer-wizard"]').scrollIntoViewIfNeeded();
  await designerCtx.page.waitForTimeout(500);
  await shoot(designerCtx.page, `V76_designer_open_${vp.width}x${vp.height}`);
  await shoot(designerCtx.page, `V76_designer_open_${vp.width}x${vp.height}_full`, true);
}
// 关闭设计器 → 详情/选中保留（返回保留状态）
await designerCtx.page.setViewportSize({ width: 1440, height: 900 });
await goto(designerCtx.page, "/admin/ai-applications");
await designerCtx.page.locator('[data-testid^="ai-app-card-"] button:has-text("查看详情")').first().click();
await designerCtx.page.waitForTimeout(800);
await designerCtx.page.locator('[data-testid^="ai-app-open-designer-"]').first().click();
await designerCtx.page.waitForFunction(() => document.querySelector('[data-testid="ai-designer-wizard"]') !== null, undefined, {
  timeout: 15_000,
});
await designerCtx.page.locator('[data-testid="ai-designer-wizard"] button:has-text("取 消"), [data-testid="ai-designer-wizard"] button:has-text("取消")').first().click();
await designerCtx.page.waitForTimeout(700);
flows.v03_designer_close_state = await measure(designerCtx.page);

// ─── 4. V70 重定向（全权 / 仅催货）─────────────────────────────────────
await admin.page.setViewportSize({ width: 1440, height: 900 });
await goto(admin.page, "/procurement");
await admin.page.waitForTimeout(600);
measurements.V70_procurement_admin_1440 = await measure(admin.page);
await shoot(admin.page, "V70_procurement_redirect_admin_1440x900");

const chase = await login("q4c04_po_chase");
await goto(chase.page, "/procurement");
await chase.page.waitForTimeout(600);
measurements.V70_procurement_chase_only_1440 = await measure(chase.page);
await shoot(chase.page, "V70_procurement_chase_only_1440x900");

// ─── 5. 角色 / 权限 / 隐藏项 ───────────────────────────────────────────
// 运行者（仅 3 个运行子页）直达设计面 ⇒ 拒绝（不渲染新建/设计器）
const run = await login("q4c04_po_run");
await goto(run.page, "/admin/ai-applications");
measurements.role_po_run_ai_applications = await measure(run.page);
await shoot(run.page, "V03_run_designer_denied_1440x900");
for (const [route, name] of [
  ["/procurement/copilot", "V04_procurement_copilot"],
  ["/procurement/agents", "V05_procurement_agents"],
  ["/procurement/pending-delivery", "V06_procurement_pending_delivery"],
]) {
  await goto(run.page, route);
  measurements[`po_run_${name}_1440`] = await measure(run.page);
}

// 仅设计身份：目录只有设计入口、无采购卡（C07/C03 口径复核）
const design = await login("q4c04_po_design");
await goto(design.page, "/applications");
measurements.role_po_design_applications = await measure(design.page);
await shoot(design.page, "V69_applications_design_only_1440x900");
await goto(design.page, "/admin/ai-applications");
measurements.role_po_design_ai_applications = await measure(design.page);

// 无权身份：应用中心空态 / 采购工作区无权
const noauth = await login("q4c04_noauth");
await goto(noauth.page, "/procurement/copilot");
measurements.role_noauth_procurement = await measure(noauth.page);
await shoot(noauth.page, "V04_noauth_1440x900");
await goto(noauth.page, "/admin/ai-applications");
measurements.role_noauth_ai_applications = await measure(noauth.page);

// 隐藏项：V08 询价草稿 / V10 采购知识检索 不可见 + 直达（out-of-scope 提示）
await admin.page.setViewportSize({ width: 1440, height: 900 });
await goto(admin.page, "/procurement/rfq");
measurements.hidden_V08_rfq_direct = await measure(admin.page);
await shoot(admin.page, "V08_rfq_direct_1440x900");
await goto(admin.page, "/procurement/knowledge");
measurements.hidden_V10_knowledge_direct = await measure(admin.page);
await shoot(admin.page, "V10_knowledge_direct_1440x900");
await goto(admin.page, "/procurement/bindings");
measurements.V09_bindings_stock_visible = await measure(admin.page);

// ─── 6. V31 样板 + 8 项待复拍 ──────────────────────────────────────────
const data = await login("q4c04_data");
for (const vp of [
  { width: 1440, height: 900 },
  { width: 1920, height: 1080 },
  { width: 1280, height: 800 },
  { width: 1024, height: 768 },
  { width: 883, height: 912 },
]) {
  await data.page.setViewportSize(vp);
  await goto(data.page, "/business-objects");
  await data.page.waitForTimeout(600);
  measurements[`V31_business_${vp.width}x${vp.height}`] = await measure(data.page);
  await shoot(data.page, `V31_business_${vp.width}x${vp.height}`);
  if (vp.width <= 1024) {
    await shoot(data.page, `V31_business_${vp.width}x${vp.height}_full`, true);
  }
}
// 长名 / 多域 / 空态（1440）
await data.page.setViewportSize({ width: 1440, height: 900 });
await goto(data.page, "/business-objects");
const searchBox = data.page.locator('[data-testid="bizobj-search"]');
await searchBox.fill("Q4C04LONG");
await data.page.waitForTimeout(700);
measurements.V31_longname_1440 = await measure(data.page);
await shoot(data.page, "V31_business_longname_1440x900");
await searchBox.fill("Q4C04MULTI");
await data.page.waitForTimeout(700);
measurements.V31_multidomain_1440 = await measure(data.page);
await shoot(data.page, "V31_business_multidomain_1440x900");
await searchBox.fill("ZZ_NO_SUCH_OBJECT_999");
await data.page.waitForTimeout(700);
measurements.V31_empty_1440 = await measure(data.page);
await shoot(data.page, "V31_business_empty_1440x900");
await searchBox.fill("");

// 暗色（1440）
await toggleDark(data.page);
await data.page.waitForTimeout(700);
measurements.V31_dark_1440 = await measure(data.page);
await shoot(data.page, "V31_business_dark_1440x900");
await toggleDark(data.page);

// V73 详情 → 返回保留筛选（q=Q4C04LONG）
await goto(data.page, "/business-objects");
await data.page.locator('[data-testid="bizobj-search"]').fill("Q4C04LONG");
await data.page.waitForTimeout(700);
await data.page.locator('[data-testid="ont01-card-item-Q4C04LONG"]').first().click();
await data.page.waitForTimeout(1200);
await shoot(data.page, "V73_object_detail_Q4C04LONG_1440x900");
flows.V73_detail_url = data.page.url();
await data.page.goBack();
await data.page.waitForTimeout(1000);
await shoot(data.page, "V73_object_detail_back_1440x900");
flows.V73_back = await data.page.evaluate(() => ({
  url: location.pathname + location.search,
  searchValue: document.querySelector('[data-testid="bizobj-search"]')?.value ?? null,
  cards: document.querySelectorAll('[data-testid^="ont01-card-item-"]').length,
}));

// 390 默认态（V31）
const mobile = await login("q4c04_data", { width: 390, height: 844 }, { mobile: true });
await goto(mobile.page, "/business-objects");
measurements.V31_390_default = await measure(mobile.page);
await shoot(mobile.page, "V31_business_390x844");

// ─── 7. 回归：本体画布 / 草稿 / 指标 / 血缘 / 工作台 ─────────────────────
const tech = await login("q4c04_tech");
await tech.page.setViewportSize({ width: 1440, height: 900 });
await goto(tech.page, "/ontology?perspective=technical");
await tech.page.locator('[role="tab"]', { hasText: "多视图画布" }).click();
await tech.page.waitForTimeout(1500);
measurements.V36_ontology_canvas_1440 = await measure(tech.page);
await shoot(tech.page, "V36_ontology_canvas_technical_1440x900");
await goto(tech.page, "/ontology?tab=drafts&perspective=technical");
await tech.page.waitForTimeout(1200);
measurements.V74_ontology_drafts_1440 = await measure(tech.page);
await shoot(tech.page, "V74_ontology_drafts_technical_1440x900");

await data.page.setViewportSize({ width: 1440, height: 900 });
for (const [route, name] of [
  ["/kpi-catalog", "V32_kpi_catalog_1440"],
  ["/lineage", "V47_lineage_1440"],
  ["/object-workbench", "V34_object_workbench_1440"],
]) {
  await goto(data.page, route);
  await data.page.waitForTimeout(900);
  measurements[name] = await measure(data.page);
  await shoot(data.page, `${name}`);
}

// ─── 8. 窄屏菜单（390）V04 + V03 默认态 ───────────────────────────────
const mAdmin = await login("q4c04_admin", { width: 390, height: 844 }, { mobile: true });
await goto(mAdmin.page, "/procurement/copilot");
measurements.V04_390_default = await measure(mAdmin.page);
await shoot(mAdmin.page, "V04_procurement_copilot_390x844");
await mAdmin.page.locator('[data-testid="center-menu-button"]').click();
await mAdmin.page.locator('[data-testid="center-mobile-nav"]').waitFor({ state: "visible", timeout: 10_000 });
await mAdmin.page.waitForTimeout(600);
measurements.V04_390_menu = await measure(mAdmin.page);
await shoot(mAdmin.page, "V04_procurement_copilot_390x844_menu");
await goto(mAdmin.page, "/admin/ai-applications");
measurements.V03_390_default = await measure(mAdmin.page);
await shoot(mAdmin.page, "V03_ai_applications_390x844");

// ─── 9. 返回保留状态（V04 场景进入/返回）───────────────────────────────
await run.page.setViewportSize({ width: 1440, height: 900 });
await goto(run.page, "/procurement/copilot");
const scenCard = run.page.locator(".ant-card", { hasText: "待到货" }).first();
await scenCard.waitFor({ state: "visible", timeout: 10_000 });
await scenCard.click();
await run.page.waitForTimeout(1000);
const viewState = await run.page.evaluate(() => ({
  url: location.pathname + location.search,
  h1: (document.querySelector('[data-testid="page-header"] h1')?.textContent ?? "").trim(),
  backButtons: Array.from(document.querySelectorAll('[data-testid="page-header"] button')).map((b) =>
    (b.textContent ?? "").trim(),
  ),
  textareaCount: document.querySelectorAll("textarea").length,
}));
flows.v04_enter_scenario = viewState;
await shoot(run.page, "V04_procurement_copilot_scenario_1440x900");
const backBtn = run.page.locator('[data-testid="page-header"] button').first();
if (await backBtn.count()) {
  const backText = (await backBtn.textContent())?.trim() ?? null;
  await backBtn.click();
  await run.page.waitForTimeout(800);
  flows.v04_back_to_scenarios = { backButtonText: backText, h1After: (await measure(run.page)).h1Text, url: run.page.url() };
}

// V06 筛选 → 切页 → 浏览器后退（记录实际行为）
await goto(run.page, "/procurement/pending-delivery");
const inputsBefore = await run.page.locator('input.ant-input-number-input').count();
flows.v06_filter_then_back = { inputsBefore };
await run.page.locator('[data-testid="procurement-workspace-nav-item.procurementAgents"]').click();
await run.page.waitForTimeout(800);
await run.page.goBack();
await run.page.waitForTimeout(1000);
flows.v06_filter_then_back.backUrl = run.page.url();
flows.v06_filter_then_back.toasts = await run.page.locator(".ant-message-notice").count();

// ─── 10. 应用入口唯一（目录采购卡 ×1 / 导航叶 ×1 / 局部导航 ×1）─────────
await admin.page.setViewportSize({ width: 1440, height: 900 });
await goto(admin.page, "/applications");
measurements.V69_applications_admin_1440 = await measure(admin.page);
await shoot(admin.page, "V69_applications_admin_1440x900");

saveJson("03-capture.json", { capturedAt: new Date().toISOString(), measurements, flows, consoleErrors });
fs.writeFileSync(
  path.join(EVID, "04-shot-manifest.csv"),
  ["file,fullPage,url,viewport"].join(",") +
    "\n" +
    shotsTaken
      .map((s) =>
        [s.file, s.fullPage, `"${s.url.replace(/"/g, '""')}"`, s.viewport ? `${s.viewport.width}x${s.viewport.height}` : ""].join(","),
      )
      .join("\n") +
    "\n",
  "utf8",
);
console.log(`captured shots=${shotsTaken.length} measurements=${Object.keys(measurements).length} consoleErrors=${consoleErrors.length}`);
await browser.close();
