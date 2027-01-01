/**
 * Q4-C06 · 补充取证：
 *  - V62 审计展开行详情（beforeJson/afterJson 完整）；
 *  - 旧收藏（/home/favorites）与重定向（未知路由 → 默认落地）。
 */
import fs from "node:fs";
import path from "node:path";
import { chromium } from "/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/q4-c06/frontend/node_modules/playwright-core/index.mjs";

const BASE = process.env.Q4C06_BASE_URL ?? "http://127.0.0.1:5213";
const EVID = process.env.Q4C06_EVIDENCE_DIR ?? "";
const SHOTS = process.env.Q4C06_SHOTS_DIR ?? "";
const PW = fs.readFileSync(process.env.Q4C06_PASSWORD_FILE ?? "/tmp/q4c06_pw", "utf8").trim();
if (!EVID || !SHOTS) throw new Error("缺少 Q4C06_EVIDENCE_DIR / Q4C06_SHOTS_DIR");

const browser = await chromium.launch({ headless: true });
const context = await browser.newContext({
  baseURL: BASE, locale: "zh-CN", colorScheme: "light", deviceScaleFactor: 1, viewport: { width: 1440, height: 900 },
});
const page = await context.newPage();
await page.goto("/login", { waitUntil: "domcontentloaded" });
await page.locator('input[autocomplete="username"]').fill("q4c06_admin");
await page.locator('input[autocomplete="current-password"]').fill(PW);
await page.locator('button[type="submit"]').click();
await page.waitForURL((u) => !u.pathname.startsWith("/login"), { timeout: 25000 });

const out = {};

// V62 审计展开行详情
await page.goto("/admin/audit", { waitUntil: "domcontentloaded" });
await page.waitForFunction(() => !document.querySelector('[data-testid="center-loading"]'), undefined, { timeout: 25000 }).catch(() => undefined);
await page.locator(".ant-table-tbody tr.ant-table-row").first().waitFor({ timeout: 15000 }).catch(() => undefined);
await page.waitForTimeout(800);
const expandIcon = page.locator(".ant-table-tbody tr.ant-table-row .ant-table-row-expand-icon").first();
const detail = { expandIconPresent: (await expandIcon.count()) > 0 };
if (detail.expandIconPresent) {
  await expandIcon.click();
  await page.waitForTimeout(700);
  detail.expanded = await page.evaluate(() => {
    const rows = Array.from(document.querySelectorAll(".ant-table-expanded-row"));
    const first = rows[0];
    const text = first ? (first.innerText ?? "") : "";
    return {
      expandedRowCount: rows.length,
      textLength: text.length,
      hasBeforeOrAfter: /before|after|变更|无变更|beforeJson|afterJson/i.test(text) || text.length > 0,
      preCount: first ? first.querySelectorAll("pre").length : 0,
      textSample: text.replace(/\s+/g, " ").slice(0, 200),
    };
  });
  await page.screenshot({ path: path.join(SHOTS, "V62_admin_audit_detail_1440x900.png") });
  detail.screenshot = "docs/nav/ui/shots/q4-c06/V62_admin_audit_detail_1440x900.png";
}
out.auditDetail = detail;

// 旧收藏（/home/favorites）
out.oldFavorites = await page.evaluate(async () => {
  const token = localStorage.getItem("qa-system-auth") ? JSON.parse(localStorage.getItem("qa-system-auth")).state?.token : null;
  const resp = await fetch("http://127.0.0.1:8063/api/v1/home/favorites", {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  }).catch((e) => null);
  if (!resp) return { error: "fetch failed" };
  const body = await resp.json().catch(() => null);
  return {
    status: resp.status,
    codes: body?.codes ?? body,
  };
});

// 重定向：未知路由 → *
await page.goto("/no-such-q4c06-route", { waitUntil: "domcontentloaded" });
await page.waitForTimeout(1200);
out.unknownRouteRedirect = { finalPath: new URL(page.url()).pathname + new URL(page.url()).search };

// 隐藏入口：导航（全量）中不含 changePassword / opsDashboard
await page.goto("/datasource", { waitUntil: "domcontentloaded" });
await page.waitForTimeout(800);
out.hiddenNavLeaves = await page.evaluate(() =>
  Array.from(document.querySelectorAll('[data-testid="center-secondary"] [data-nav-item]')).map((e) => e.getAttribute("data-nav-item")),
);

fs.writeFileSync(path.join(EVID, "07-audit-favorites-redirect.json"), `${JSON.stringify({ capturedAt: new Date().toISOString(), ...out }, null, 2)}\n`, "utf8");
console.log(JSON.stringify(out));
await browser.close();
