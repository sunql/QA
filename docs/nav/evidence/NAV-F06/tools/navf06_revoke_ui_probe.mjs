/**
 * NAV-F06 · 撤权后前端刷新（真实浏览器 + 真实后端）。
 * 同一页面登录 navf06_revoke → 进入 /business-objects（数据中心，二级导航含 businessObjects/kpiCatalog）
 * → 记录导航接口响应与 DOM → 专用库删除 item.businessObjects 直授 → reload（同一会话 token）
 * → 记录导航接口响应与 DOM → 复原授权。仅写专用库。
 */
import fs from "node:fs";
import path from "node:path";
import { execSync } from "node:child_process";

const PLAYWRIGHT = path.resolve(
  process.env.NAVF06_PLAYWRIGHT ??
    "/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/nav-f01-f06/frontend/node_modules/playwright-core/index.mjs",
);
const { chromium } = await import(PLAYWRIGHT);
const BASE = process.env.NAVF06_BASE_URL ?? "http://127.0.0.1:5222";
const EVID = process.env.NAVF06_EVIDENCE_DIR ?? "";
const SHOTS = process.env.NAVF06_SHOTS_DIR ?? "";
const PW = fs.readFileSync(process.env.NAVF06_PASSWORD_FILE ?? "/tmp/navf06_pw", "utf8").trim();

const psql = (sql) =>
  execSync(`docker exec -i qa-pg-a1 psql -U qa_user -d qa_metadata_test_navf06 -Atc ${JSON.stringify(sql)}`, {
    encoding: "utf8",
  }).trim();

function navCodesFromJson(j) {
  const codes = new Set();
  for (const c of j.centers || []) for (const ch of c.children || []) {
    if (ch.kind === "page") codes.add(ch.code);
    else for (const p of ch.children || []) codes.add(p.code);
  }
  for (const p of j.utilities || []) codes.add(p.code);
  return Array.from(codes).sort();
}

const browser = await chromium.launch({ headless: true });
const context = await browser.newContext({ baseURL: BASE, locale: "zh-CN", viewport: { width: 1440, height: 900 } });
const page = await context.newPage();
let lastNav = null;
page.on("response", async (resp) => {
  if (resp.url().includes("/menu-config/navigation")) {
    try {
      lastNav = { status: resp.status(), codes: navCodesFromJson(await resp.json()) };
    } catch {}
  }
});

await page.goto("/login", { waitUntil: "domcontentloaded" });
await page.locator('input[autocomplete="username"]').fill("navf06_revoke");
await page.locator('input[autocomplete="current-password"]').fill(PW);
await page.locator('button[type="submit"]').click();
await page.waitForURL((u) => !u.pathname.startsWith("/login"), { timeout: 25000 });
await page.waitForFunction(() => !document.querySelector('[data-testid="center-loading"]'), undefined, { timeout: 15000 }).catch(() => undefined);
await page.waitForTimeout(500);
const landing = new URL(page.url()).pathname;

await page.goto("/business-objects", { waitUntil: "domcontentloaded" });
await page.waitForFunction(() => !document.querySelector('[data-testid="center-loading"]'), undefined, { timeout: 15000 }).catch(() => undefined);
await page.waitForTimeout(900);

const domMeta = () =>
  page.evaluate(() => ({
    url: location.pathname + location.search,
    navItems: Array.from(document.querySelectorAll("[data-nav-item]")).map((e) => e.getAttribute("data-nav-item")),
    railCenters: Array.from(document.querySelectorAll('[data-testid="center-rail"] [aria-current], [data-testid="center-rail"] button')).map((e) => (e.textContent || "").trim()).slice(0, 10),
    secondaryText: (document.querySelector('[data-testid="center-secondary"]')?.textContent ?? "").replace(/\s+/g, " ").slice(0, 240),
    alerts: Array.from(document.querySelectorAll(".ant-alert")).map((e) => (e.textContent ?? "").trim().slice(0, 120)),
    h1: Array.from(document.querySelectorAll("h1")).map((e) => (e.textContent ?? "").trim()),
    empty: document.querySelector('[data-testid="center-empty"]') !== null,
  }));

const beforeDom = await domMeta();
const beforeNav = lastNav;
await page.screenshot({ path: path.join(SHOTS, "revoke_before.png") });

const del = psql("delete from permission_grant where subject_type='USER' and subject_id=(select id from users where username='navf06_revoke') and menu_code='item.businessObjects' returning id");
lastNav = null;
await page.reload({ waitUntil: "domcontentloaded" });
await page.waitForFunction(() => !document.querySelector('[data-testid="center-loading"]'), undefined, { timeout: 15000 }).catch(() => undefined);
await page.waitForTimeout(900);
const afterDom = await domMeta();
const afterNav = lastNav;
await page.screenshot({ path: path.join(SHOTS, "revoke_after.png") });

psql("insert into permission_grant (subject_type, subject_id, menu_code) select 'USER', id, 'item.businessObjects' from users where username='navf06_revoke' on conflict do nothing");
const restored = psql("select count(*) from permission_grant where subject_type='USER' and subject_id=(select id from users where username='navf06_revoke') and menu_code='item.businessObjects'");

const out = {
  schema: "navf06-revoke-ui/v1",
  capturedAt: new Date().toISOString(),
  identity: "navf06_revoke",
  revokedMenuCode: "item.businessObjects",
  landingAfterLogin: landing,
  deleteReturned: del,
  beforeNavApi: beforeNav,
  beforeDom,
  afterNavApi: afterNav,
  afterDom,
  restoredGrantRows: Number(restored),
  verdict: Boolean(
    beforeNav?.codes?.includes("item.businessObjects") &&
      beforeDom.navItems.includes("item.businessObjects") &&
      afterNav?.codes && !afterNav.codes.includes("item.businessObjects") &&
      !afterDom.navItems.includes("item.businessObjects")
  ),
};
fs.writeFileSync(path.join(EVID, "revocation-ui.json"), JSON.stringify(out, null, 1) + "\n", "utf8");
await browser.close();
console.log(JSON.stringify({ landing, beforeNav: beforeNav?.codes, beforeDom: beforeDom.navItems, afterNav: afterNav?.codes, afterDom: afterDom.navItems, verdict: out.verdict }, null, 0));
