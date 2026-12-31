/**
 * Q4-C05 · 临时探查（不入仓为最终脚本；先量当前候选页面状态）。
 */
import fs from "node:fs";

import { chromium } from "/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/q4-c05/frontend/node_modules/playwright-core/index.mjs";

const BASE = process.env.Q4C05_BASE_URL ?? "http://127.0.0.1:5212";
const PW = fs.readFileSync(process.env.Q4C05_PASSWORD_FILE ?? "/tmp/q4c05_pw", "utf8").trim();

const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({
  baseURL: BASE,
  locale: "zh-CN",
  colorScheme: "light",
  viewport: { width: 1440, height: 900 },
});
const page = await ctx.newPage();
page.on("pageerror", (e) => console.log("PAGEERROR", String(e).slice(0, 200)));
page.on("console", (m) => {
  if (m.type() === "error") console.log("CONSOLE-ERR", m.text().slice(0, 200));
});
await page.goto("/login", { waitUntil: "domcontentloaded" });
await page.locator('input[autocomplete="username"]').fill("q4c05_admin");
await page.locator('input[autocomplete="current-password"]').fill(PW);
await page.locator('button[type="submit"]').click();
await page.waitForURL((u) => !u.pathname.startsWith("/login"), { timeout: 25000 });

const routes = [
  "/chat",
  "/home",
  "/documents",
  "/wiki-chat",
  "/admin/wiki-pages",
  "/admin/wiki-categories",
  "/admin/wiki-links",
  "/admin/wiki-graph",
  "/admin/document-relations-review",
  "/retrieval-evals",
  "/admin/wiki-conflicts",
  "/admin/wiki-suggestions",
  "/admin/wiki-coverage",
  "/admin/wiki-import",
  "/contract-clauses",
  "/preview?documentKey=1",
];

for (const route of routes) {
  await page.goto(route, { waitUntil: "domcontentloaded" });
  await page.waitForTimeout(1800);
  const m = await page.evaluate(() => {
    const h1 = document.querySelector('[data-testid="page-header"] h1') || document.querySelector("h1");
    const h1All = Array.from(document.querySelectorAll("h1")).map((e) => (e.textContent ?? "").trim());
    const h2 = Array.from(document.querySelectorAll("h2")).map((e) => (e.textContent ?? "").trim());
    const scroll = document.querySelector('[data-testid="center-workspace-scroll"]');
    const st = h1 ? getComputedStyle(h1) : null;
    const firstContent = document.querySelector('[data-testid="center-workspace-scroll"] > *');
    const firstRect = firstContent ? firstContent.getBoundingClientRect() : null;
    const wsRect = scroll ? scroll.getBoundingClientRect() : null;
    return {
      url: location.pathname + location.search,
      title: document.title,
      h1All,
      h2,
      h1Style: st ? { fontSize: st.fontSize, fontWeight: st.fontWeight, color: st.color } : null,
      pageHeaderCount: document.querySelectorAll('[data-testid="page-header"]').length,
      contentLeft: firstRect && wsRect ? Math.round(firstRect.x - wsRect.x) : null,
      scrollWidth: scroll ? scroll.scrollWidth : null,
      clientWidth: scroll ? scroll.clientWidth : null,
      docScrollWidth: document.documentElement.scrollWidth,
      bodyText: (document.body.innerText ?? "").slice(0, 180).replace(/\s+/g, " "),
      alerts: Array.from(document.querySelectorAll(".ant-alert")).map((e) => (e.textContent ?? "").trim().slice(0, 120)),
      tables: document.querySelectorAll(".ant-table").length,
      rows: document.querySelectorAll(".ant-table-tbody tr.ant-table-row").length,
      cards: document.querySelectorAll("[data-card-surface]").length,
      toasts: Array.from(document.querySelectorAll(".ant-message-notice")).map((e) => (e.textContent ?? "").trim()),
    };
  });
  console.log(JSON.stringify({ route, ...m }));
}
await browser.close();
