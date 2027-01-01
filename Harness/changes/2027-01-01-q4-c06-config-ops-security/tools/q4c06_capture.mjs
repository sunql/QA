/**
 * Q4-C06 · UI-V14 第三轮（配置运维、安全与系统管理）真实页面采集。
 *
 * 目标栈：vite dev 5213 → uvicorn 127.0.0.1:8063 → 5434/qa_metadata_test_q4c06（alembic 0235）。
 * 纪律：真实浏览器 + 真实后端 + 真实数据，禁止 mock / 禁止 page.route。
 * 截图：docs/nav/ui/shots/q4-c06/（新目录，不改写任何既有截图）
 * 证据：Harness/changes/2027-01-01-q4-c06-config-ops-security/evidence/
 *
 * 环境变量：
 *   Q4C06_MODE=before|after  （截图前缀与证据文件名；默认 after）
 *   Q4C06_BASE_URL / Q4C06_SHOTS_DIR / Q4C06_EVIDENCE_DIR / Q4C06_PASSWORD_FILE
 */
import fs from "node:fs";
import path from "node:path";

import { chromium } from "/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/q4-c06/frontend/node_modules/playwright-core/index.mjs";

const BASE = process.env.Q4C06_BASE_URL ?? "http://127.0.0.1:5213";
const SHOTS = process.env.Q4C06_SHOTS_DIR ?? "";
const EVID = process.env.Q4C06_EVIDENCE_DIR ?? "";
const PW = fs.readFileSync(process.env.Q4C06_PASSWORD_FILE ?? "/tmp/q4c06_pw", "utf8").trim();
const MODE = process.env.Q4C06_MODE ?? "after";

if (!SHOTS || !EVID) throw new Error("缺少 Q4C06_SHOTS_DIR / Q4C06_EVIDENCE_DIR");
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

async function shoot(page, name, fullPage = false) {
  const file = `${MODE === "before" ? "before_" : ""}${name}.png`;
  await page.screenshot({ path: path.join(SHOTS, file), fullPage });
  shotsTaken.push({
    file: `docs/nav/ui/shots/q4-c06/${file}`,
    fullPage,
    url: page.url(),
    viewport: page.viewportSize(),
  });
  return file;
}

async function goto(page, route) {
  await page.goto(route, { waitUntil: "domcontentloaded" });
  await waitShell(page);
  await page.waitForTimeout(500);
}

async function measure(page) {
  return page.evaluate((secret) => {
    const rect = (el) => {
      if (!el) return null;
      const r = el.getBoundingClientRect();
      return { x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height), bottom: Math.round(r.bottom) };
    };
    const style = (el) => {
      if (!el) return null;
      const s = getComputedStyle(el);
      return { fontSize: s.fontSize, fontWeight: s.fontWeight, color: s.color };
    };
    const h1 = document.querySelector('[data-testid="page-header"] h1') ?? document.querySelector("h1");
    const scroll = document.querySelector('[data-testid="center-workspace-scroll"]');
    const topbar = document.querySelector('[data-testid="center-topbar"]');
    const bodyText = (document.body.innerText ?? "").replace(/\s+/g, " ");
    return {
      url: location.pathname + location.search,
      title: document.title,
      h1Text: h1 ? (h1.textContent ?? "").trim() : null,
      h1Style: style(h1),
      h1Count: document.querySelectorAll("h1").length,
      h2Texts: Array.from(document.querySelectorAll("h2")).map((e) => (e.textContent ?? "").trim()),
      pageHeaderCount: document.querySelectorAll('[data-testid="page-header"]').length,
      topbarRect: rect(topbar),
      scrollWidth: scroll ? scroll.scrollWidth : null,
      clientWidth: scroll ? scroll.clientWidth : null,
      docScrollWidth: document.documentElement.scrollWidth,
      innerWidth: window.innerWidth,
      horizontalOverflow:
        scroll != null ? scroll.scrollWidth > scroll.clientWidth + 1 : null,
      alerts: Array.from(document.querySelectorAll(".ant-alert")).map((e) => (e.textContent ?? "").trim().slice(0, 160)),
      toasts: Array.from(document.querySelectorAll(".ant-message-notice")).map((e) => (e.textContent ?? "").trim()),
      tables: document.querySelectorAll(".ant-table").length,
      tableRows: document.querySelectorAll(".ant-table-tbody tr.ant-table-row").length,
      tableScrollX: Array.from(document.querySelectorAll(".ant-table-content, .ant-table-body"))
        .map((e) => ({ sw: e.scrollWidth, cw: e.clientWidth }))
        .filter((x) => x.sw > x.cw + 1).length,
      cards: document.querySelectorAll("[data-card-surface]").length,
      canvases: Array.from(document.querySelectorAll("canvas")).map((c) => rect(c)),
      tabs: Array.from(document.querySelectorAll('[role="tab"]')).map((e) => (e.textContent ?? "").trim()),
      formInputs: document.querySelectorAll("input, textarea, select").length,
      passwordInputs: document.querySelectorAll('input[type="password"]').length,
      mobileNav: document.querySelector('[data-testid="center-mobile-nav"]') !== null,
      desktopRail: document.querySelector('[data-testid="center-rail"]') !== null,
      navLeafCodes: Array.from(document.querySelectorAll('[data-testid="center-secondary"] [data-nav-item]')).map((e) => e.getAttribute("data-nav-item")),
      bodyContainsSecret: secret.length > 0 && (document.body.innerText ?? "").includes(secret),
      bodyTextSample: bodyText.slice(0, 240),
    };
  }, PW);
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

// ─── 1. 检查点路由（admin；矩阵视口）──────────────────────────────────────
const admin = await login("q4c06_admin");

const ROUTES = [
  { id: "V48", name: "workflow_definitions", route: "/workflow/definitions", viewports: [[1440, 900], [1920, 1080]] },
  { id: "V49", name: "workflow_instances", route: "/workflow", viewports: [[1440, 900], [1920, 1080]] },
  { id: "V50", name: "workflow_approvals", route: "/workflow/approvals", viewports: [[1440, 900], [1920, 1080]] },
  { id: "V51", name: "datasource", route: "/datasource", viewports: [[1440, 900], [1920, 1080], [1280, 800], [1024, 768], [390, 844]] },
  { id: "V52", name: "dictionaries", route: "/dictionaries", viewports: [[1440, 900], [1920, 1080]] },
  { id: "V53", name: "admin_system_config", route: "/admin/system-config", viewports: [[1440, 900], [1920, 1080]] },
  { id: "V54", name: "models", route: "/models", viewports: [[1440, 900], [1920, 1080]] },
  { id: "V55", name: "embeddings", route: "/embeddings", viewports: [[1440, 900], [1920, 1080]] },
  { id: "V56", name: "admin_tools", route: "/admin/tools", viewports: [[1440, 900], [1920, 1080]] },
  { id: "V57", name: "graph", route: "/graph", viewports: [[1440, 900], [1920, 1080]] },
  { id: "V58", name: "vectors", route: "/vectors", viewports: [[1440, 900], [1920, 1080]] },
  { id: "V59", name: "status", route: "/status", viewports: [[1440, 900], [1920, 1080]] },
  { id: "V60", name: "usage", route: "/usage", viewports: [[1440, 900], [1920, 1080]] },
  { id: "V61", name: "ops_dashboard", route: "/ops-dashboard", viewports: [[1440, 900], [1920, 1080]] },
  { id: "V62", name: "admin_audit", route: "/admin/audit", viewports: [[1440, 900], [1920, 1080], [1280, 800], [1024, 768], [390, 844]] },
  { id: "V63", name: "admin_organizations", route: "/admin/organizations", viewports: [[1440, 900], [1920, 1080]] },
  { id: "V64", name: "admin_users", route: "/admin/users", viewports: [[1440, 900], [1920, 1080]] },
  { id: "V65", name: "admin_roles", route: "/admin/roles", viewports: [[1440, 900], [1920, 1080]] },
  { id: "V66", name: "admin_menus", route: "/admin/menus", viewports: [[1440, 900], [1920, 1080], [1280, 800], [1024, 768], [390, 844]] },
  { id: "V67", name: "profile", route: "/profile", viewports: [[1440, 900], [1920, 1080]] },
  { id: "V68", name: "change_password", route: "/change-password", viewports: [[1440, 900], [1920, 1080]] },
];

for (const { id, name, route, viewports } of ROUTES) {
  for (const [w, h] of viewports) {
    const mobile = w <= 390;
    let ctx;
    if (mobile) {
      ctx = await login("q4c06_admin", { width: w, height: h }, { mobile: true });
    } else {
      ctx = admin;
      await admin.page.setViewportSize({ width: w, height: h });
    }
    try {
      await goto(ctx.page, route);
      measurements[`${id}_${name}_${w}x${h}`] = await measure(ctx.page);
      await shoot(ctx.page, `${id}_${name}_${w}x${h}`);
    } catch (err) {
      consoleErrors.push({ user: "q4c06_admin", type: "capture-error", message: `${id} ${route} ${w}x${h}: ${err}` });
    }
    if (mobile) await ctx.context.close();
  }
}

// ─── 2. V72 授权弹窗（/admin/roles → 授权）：半选 / 树可滚动 / 不暴露真实账号 ────
await admin.page.setViewportSize({ width: 1440, height: 900 });
await goto(admin.page, "/admin/roles");
try {
  await admin.page.locator(".ant-table-tbody tr.ant-table-row").first().waitFor({ timeout: 15000 }).catch(() => undefined);
  // 合成角色行（部分菜单授权 ⇒ 父节点半选）；antd 中文两字按钮会自动插空格（「授 权」）⇒ 用正则
  const demoRow = admin.page.locator(".ant-table-tbody tr.ant-table-row", { hasText: "q4c06_grantdemo" }).first();
  const targetRow = (await demoRow.count()) ? demoRow : admin.page.locator(".ant-table-tbody tr.ant-table-row").first();
  const grantBtn = targetRow.locator("button", { hasText: /授\s*权/ }).first();
  if (await grantBtn.count()) {
    await grantBtn.click();
    await admin.page.locator(".ant-modal .ant-tree").waitFor({ state: "visible", timeout: 15000 }).catch(() => undefined);
    await admin.page.waitForTimeout(1200);
    const modalInfo = await admin.page.evaluate(() => {
      const modal = document.querySelector(".ant-modal-content");
      const text = modal ? (modal.innerText ?? "") : "";
      const checkboxes = modal ? Array.from(modal.querySelectorAll(".ant-tree-checkbox")) : [];
      const indeterminate = checkboxes.filter((c) => c.classList.contains("ant-tree-checkbox-indeterminate")).length;
      const checked = checkboxes.filter((c) => c.classList.contains("ant-tree-checkbox-checked")).length;
      const treeWrap = modal ? modal.querySelector(".ant-tree")?.parentElement : null;
      const wrapStyle = treeWrap ? getComputedStyle(treeWrap) : null;
      return {
        modalOpen: !!modal,
        title: modal ? (modal.querySelector(".ant-modal-title")?.textContent ?? "").trim() : null,
        textLength: text.length,
        checkboxCount: checkboxes.length,
        indeterminate,
        checked,
        treeScrollable:
          treeWrap != null
            ? {
                overflowY: wrapStyle.overflowY,
                maxHeight: wrapStyle.maxHeight,
                scrollHeight: treeWrap.scrollHeight,
                clientHeight: treeWrap.clientHeight,
                canScroll: treeWrap.scrollHeight > treeWrap.clientHeight,
              }
            : null,
        bodyOverflow: document.documentElement.scrollWidth > window.innerWidth + 1,
        containsRealAccount: /q4c06_admin|q4c06_ops|q4c06_noauth/.test(text),
        textSample: text.replace(/\s+/g, " ").slice(0, 260),
      };
    });
    flows.V72_grant_modal_1440 = modalInfo;
    await shoot(admin.page, "V72_grant_modal_1440x900");
    await admin.page.setViewportSize({ width: 1920, height: 1080 });
    await admin.page.waitForTimeout(400);
    flows.V72_grant_modal_1920_overflow = await admin.page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
    await shoot(admin.page, "V72_grant_modal_1920x1080");
    await admin.page.setViewportSize({ width: 1440, height: 900 });
    await admin.page.waitForTimeout(300);
    // 保存反馈：勾选第一项未选叶子 → 保存 → toast（真实写入隔离库）
    try {
      const unchecked = admin.page.locator(".ant-modal .ant-tree-checkbox:not(.ant-tree-checkbox-checked):not(.ant-tree-checkbox-indeterminate)").first();
      if (await unchecked.count()) {
        await unchecked.click();
        await admin.page.waitForTimeout(300);
        const saveBtn = admin.page.locator(".ant-modal-footer .ant-btn-primary").last();
        await saveBtn.click();
        await admin.page.waitForTimeout(1200);
        flows.V72_save_feedback = await admin.page.evaluate(() => ({
          toasts: Array.from(document.querySelectorAll(".ant-message-notice")).map((e) => (e.textContent ?? "").trim()),
          modalStillOpen: !!document.querySelector(".ant-modal-content .ant-tree"),
        }));
        await shoot(admin.page, "V72_grant_saved_1440x900");
        const closeBtn = admin.page.locator(".ant-modal-close").first();
        if (await closeBtn.count()) await closeBtn.click();
        await admin.page.waitForTimeout(400);
      } else {
        flows.V72_save_feedback = { error: "未找到未选叶子" };
      }
    } catch (e) {
      flows.V72_save_feedback = { error: String(e) };
      const closeBtn = admin.page.locator(".ant-modal-close").first();
      if (await closeBtn.count()) await closeBtn.click().catch(() => undefined);
      await admin.page.waitForTimeout(400);
    }
  } else {
    flows.V72_grant_modal_1440 = { error: "未找到授权按钮" };
  }
} catch (err) {
  consoleErrors.push({ user: "q4c06_admin", type: "capture-error", message: `V72 grant modal: ${err}` });
}

// ─── 2b. 个人资料 / 修改密码 表单不溢出（附加窄屏与 1024 读数）───────────────
for (const [route, name] of [["/profile", "V67_profile"], ["/change-password", "V68_change_password"]]) {
  for (const [w, h] of [[1024, 768], [390, 844]]) {
    const mobile = w <= 390;
    const ctx = mobile ? await login("q4c06_admin", { width: w, height: h }, { mobile: true }) : admin;
    if (!mobile) await admin.page.setViewportSize({ width: w, height: h });
    try {
      await goto(ctx.page, route);
      measurements[`${name}_form_${w}x${h}`] = await measure(ctx.page);
      await shoot(ctx.page, `${name}_form_${w}x${h}`);
    } catch (err) {
      consoleErrors.push({ user: "q4c06_admin", type: "capture-error", message: `${route} form ${w}x${h}: ${err}` });
    }
    if (mobile) await ctx.context.close();
  }
}

// ─── 3. 图表缩放（V60 /usage）：多视口 canvas 尺寸 + 无横滚 ────────────────────
for (const [w, h] of [[1440, 900], [1280, 800], [1024, 768], [390, 844]]) {
  const mobile = w <= 390;
  const ctx = mobile ? await login("q4c06_admin", { width: w, height: h }, { mobile: true }) : admin;
  if (!mobile) await admin.page.setViewportSize({ width: w, height: h });
  try {
    await goto(ctx.page, "/usage");
    // 等图表渲染
    await ctx.page.waitForTimeout(1200);
    measurements[`V60_usage_chart_${w}x${h}`] = await measure(ctx.page);
    await shoot(ctx.page, `V60_usage_${w}x${h}`);
  } catch (err) {
    consoleErrors.push({ user: "q4c06_admin", type: "capture-error", message: `V60 chart ${w}x${h}: ${err}` });
  }
  if (mobile) await ctx.context.close();
}

// ─── 4. 暗色 / 英文（关键路由：配置运维 / 安全 / 系统管理代表页）─────────────────
const darkAdmin = await login("q4c06_admin");
for (const [route, name] of [
  ["/datasource", "V51_datasource"],
  ["/models", "V54_models"],
  ["/status", "V59_status"],
  ["/usage", "V60_usage"],
  ["/admin/audit", "V62_admin_audit"],
  ["/admin/users", "V64_admin_users"],
  ["/admin/roles", "V65_admin_roles"],
  ["/admin/menus", "V66_admin_menus"],
]) {
  await darkAdmin.page.setViewportSize({ width: 1440, height: 900 });
  await goto(darkAdmin.page, route);
  await toggleDark(darkAdmin.page);
  measurements[`${name}_dark_1440x900`] = await measure(darkAdmin.page);
  await shoot(darkAdmin.page, `${name}_dark_1440x900`);
  await toggleDark(darkAdmin.page);
}

const enAdmin = await login("q4c06_admin");
for (const [route, name] of [
  ["/datasource", "V51_datasource"],
  ["/workflow/definitions", "V48_workflow_definitions"],
  ["/admin/audit", "V62_admin_audit"],
  ["/admin/users", "V64_admin_users"],
  ["/admin/roles", "V65_admin_roles"],
  ["/profile", "V67_profile"],
  ["/change-password", "V68_change_password"],
]) {
  await enAdmin.page.setViewportSize({ width: 1440, height: 900 });
  await goto(enAdmin.page, route);
  await switchEnglish(enAdmin.page);
  measurements[`${name}_en_1440x900`] = await measure(enAdmin.page);
  await shoot(enAdmin.page, `${name}_en_1440x900`);
}

// ─── 5. 390 窄屏菜单展开（V51 / V62 / V66）─────────────────────────────────
for (const [route, name] of [["/datasource", "V51_datasource"], ["/admin/audit", "V62_admin_audit"], ["/admin/menus", "V66_admin_menus"]]) {
  const mAdmin = await login("q4c06_admin", { width: 390, height: 844 }, { mobile: true });
  await goto(mAdmin.page, route);
  const menuBtn = mAdmin.page.locator('[data-testid="center-menu-button"]').first();
  if (await menuBtn.count()) {
    await menuBtn.click();
    await mAdmin.page.locator('[data-testid="center-mobile-nav"]').waitFor({ state: "visible", timeout: 10000 }).catch(() => undefined);
    await mAdmin.page.waitForTimeout(600);
    measurements[`${name}_390_menu`] = await measure(mAdmin.page);
    await shoot(mAdmin.page, `${name}_390x844_menu`);
  } else {
    consoleErrors.push({ user: "q4c06_admin", type: "capture-error", message: `390 菜单按钮未找到 (${route})` });
  }
  await mAdmin.context.close();
}

// ─── 6. 隐藏项：changePassword(V68) / opsDashboard(V61) 导航不可见 + 直达 ──────
const hiddenFlows = {};
const mAdmin = await login("q4c06_admin");
await mAdmin.page.setViewportSize({ width: 1440, height: 900 });
await goto(mAdmin.page, "/datasource");
hiddenFlows.changePasswordInNav = await mAdmin.page.evaluate(() =>
  Array.from(document.querySelectorAll('[data-testid="center-secondary"] [data-nav-item]')).some((e) => e.getAttribute("data-nav-item") === "item.changePassword"),
);
hiddenFlows.opsDashboardInNav = await mAdmin.page.evaluate(() =>
  Array.from(document.querySelectorAll('[data-testid="center-secondary"] [data-nav-item]')).some((e) => e.getAttribute("data-nav-item") === "item.opsDashboard"),
);
flows.hidden_nav = hiddenFlows;
for (const [route, name] of [["/change-password", "V68_change_password_direct"], ["/ops-dashboard", "V61_ops_dashboard_direct"]]) {
  await goto(mAdmin.page, route);
  measurements[`hidden_${name}_1440x900`] = await measure(mAdmin.page);
  await shoot(mAdmin.page, `hidden_${name}_1440x900`);
}
await mAdmin.context.close();

// ─── 7. 角色：q4c06_ops（授权测试角色）与 q4c06_noauth（普通无授权）───────────
const ops = await login("q4c06_ops");
await ops.page.setViewportSize({ width: 1440, height: 900 });
await goto(ops.page, "/datasource");
measurements.role_ops_datasource_1440 = await measure(ops.page);
await shoot(ops.page, "role_ops_datasource_1440x900");
await goto(ops.page, "/admin/audit");
await ops.page.waitForTimeout(900);
measurements.role_ops_audit_403_1440 = await measure(ops.page);
await shoot(ops.page, "role_ops_audit_403_1440x900");
await goto(ops.page, "/admin/users");
await ops.page.waitForTimeout(900);
measurements.role_ops_users_403_1440 = await measure(ops.page);
await shoot(ops.page, "role_ops_users_403_1440x900");
await goto(ops.page, "/ops-dashboard");
await ops.page.waitForTimeout(900);
measurements.role_ops_ops_dashboard_403_1440 = await measure(ops.page);
await shoot(ops.page, "role_ops_ops_dashboard_403_1440x900");

const noauth = await login("q4c06_noauth");
await noauth.page.setViewportSize({ width: 1440, height: 900 });
await goto(noauth.page, "/datasource");
measurements.role_noauth_datasource_1440 = await measure(noauth.page);
await shoot(noauth.page, "role_noauth_datasource_1440x900");
// 普通用户直达管理入口：确认无数据/被拒（不伪造成功）
for (const [route, name] of [["/admin/users", "role_noauth_users_1440"], ["/admin/audit", "role_noauth_audit_1440"], ["/admin/menus", "role_noauth_menus_1440"]]) {
  await goto(noauth.page, route);
  await noauth.page.waitForTimeout(900);
  measurements[name] = await measure(noauth.page);
  await shoot(noauth.page, `${name}_1440x900`);
}

saveJson(
  MODE === "before" ? "03-capture-before.json" : "03-capture.json",
  { mode: MODE, capturedAt: new Date().toISOString(), measurements, flows, consoleErrors },
);
fs.writeFileSync(
  path.join(EVID, MODE === "before" ? "04-shot-manifest-before.csv" : "04-shot-manifest.csv"),
  ["file,fullPage,url,viewport"].join(",") +
    "\n" +
    shotsTaken
      .map((s) =>
        [s.file, s.fullPage, `"${String(s.url).replace(/"/g, '""')}"`, s.viewport ? `${s.viewport.width}x${s.viewport.height}` : ""].join(","),
      )
      .join("\n") +
    "\n",
  "utf8",
);
console.log(`[${MODE}] captured shots=${shotsTaken.length} measurements=${Object.keys(measurements).length} consoleErrors=${consoleErrors.length}`);
await browser.close();
