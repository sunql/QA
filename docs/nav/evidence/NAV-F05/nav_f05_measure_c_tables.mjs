/**
 * NAV-F05 · C 线 6 个原横滚路由的表内局部横滚确认（表内可滚至末列，页面不横滚）。
 * 输出：docs/nav/evidence/NAV-F05/03_c_table_scroll.json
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
const PW = fs.readFileSync(process.env.NAVF05_PASSWORD_FILE ?? "/tmp/navf05_pw", "utf8").trim();

const ROUTES = [
  ["/agents", 1440],
  ["/features", 1440],
  ["/kpi-catalog", 1440],
  ["/kpi-catalog", 1920],
  ["/data-quality", 1440],
  ["/data-quality/rule-params", 1440],
  ["/data-quality/reports", 1440],
];

const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ baseURL: BASE, locale: "zh-CN", colorScheme: "light", deviceScaleFactor: 1, viewport: { width: 1440, height: 900 } });
const page = await ctx.newPage();
await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded" });
await page.locator('input[autocomplete="username"]').fill("navf05_admin");
await page.locator('input[autocomplete="current-password"]').fill(PW);
await page.locator('button[type="submit"]').click();
await page.waitForURL((u) => !u.pathname.startsWith("/login"), { timeout: 30000 });
await page.waitForTimeout(500);

const results = {};
for (const [route, width] of ROUTES) {
  await page.setViewportSize({ width, height: width === 1920 ? 1080 : 900 });
  await page.goto(route, { waitUntil: "domcontentloaded" });
  await page
    .waitForFunction(() => !document.querySelector('[data-testid="center-loading"]'), undefined, { timeout: 20000 })
    .catch(() => undefined);
  await page
    .waitForFunction(() => !document.querySelector(".ant-spin-spinning, .ant-skeleton-active"), undefined, { timeout: 12000 })
    .catch(() => undefined);
  await page.waitForLoadState("networkidle", { timeout: 5000 }).catch(() => undefined);
  await page.waitForTimeout(500);
  const m = await page.evaluate(() => {
    const scroll = document.querySelector('[data-testid="center-workspace-scroll"]');
    const contents = Array.from(scroll.querySelectorAll(".ant-table-content"));
    return {
      pageScrollWidth: scroll.scrollWidth,
      pageClientWidth: scroll.clientWidth,
      tables: contents.map((c) => {
        const style = getComputedStyle(c);
        const saved = c.scrollLeft;
        c.scrollLeft = c.scrollWidth;
        const scrolledTo = c.scrollLeft;
        const cr = c.getBoundingClientRect();
        const headers = Array.from(c.querySelectorAll("thead th"));
        const lastHeader = headers.at(-1);
        const lr = lastHeader ? lastHeader.getBoundingClientRect() : null;
        const lastVisible = lr ? lr.right <= cr.right + 1 && lr.left >= cr.left - 1 : null;
        const result = {
          overflowX: style.overflowX,
          clientWidth: c.clientWidth,
          scrollWidth: c.scrollWidth,
          maxScrollLeft: c.scrollWidth - c.clientWidth,
          scrolledTo: Math.round(scrolledTo),
          lastHeaderText: lastHeader ? (lastHeader.textContent ?? "").trim() : null,
          lastHeaderReachable: c.scrollWidth <= c.clientWidth + 1 ? true : Boolean(lastVisible),
        };
        c.scrollLeft = saved;
        return result;
      }),
    };
  });
  results[`${route}@${width}`] = m;
}
await browser.close();
const out = {
  schema: "navf05-c-table-scroll/v1",
  date: "2027-01-02",
  baseUrl: BASE,
  results,
};
const outFile = path.join(HERE, "03_c_table_scroll.json");
fs.writeFileSync(outFile, JSON.stringify(out, null, 2));
const bad = Object.entries(results).filter(
  ([, v]) => v.pageScrollWidth > v.pageClientWidth + 1 || v.tables.some((t) => !t.lastHeaderReachable),
);
console.log(JSON.stringify({ out: outFile, routes: Object.keys(results).length, bad: bad.map(([k]) => k) }));
process.exit(bad.length ? 1 : 0);
