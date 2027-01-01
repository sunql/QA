/**
 * Q4-C06 · 图表缩放（不刷新页面的窗口 resize 实测）—— V60 /usage / V61 /ops-dashboard。
 *
 * 设计：同一页面实例先 1440 载入 → setViewportSize 1280 → 1024 → 390，
 * 每次读 canvas 实际像素尺寸，确认 echart autoResize 生效且页面无横滚。
 */
import fs from "node:fs";
import path from "node:path";
import { chromium } from "/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/q4-c06/frontend/node_modules/playwright-core/index.mjs";

const BASE = process.env.Q4C06_BASE_URL ?? "http://127.0.0.1:5213";
const EVID = process.env.Q4C06_EVIDENCE_DIR ?? "";
const PW = fs.readFileSync(process.env.Q4C06_PASSWORD_FILE ?? "/tmp/q4c06_pw", "utf8").trim();
if (!EVID) throw new Error("缺少 Q4C06_EVIDENCE_DIR");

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

async function goto(route) {
  await page.goto(route, { waitUntil: "domcontentloaded" });
  await page.waitForFunction(() => !document.querySelector('[data-testid="center-loading"]'), undefined, { timeout: 25000 }).catch(() => undefined);
  await page.waitForTimeout(1400);
}

async function read() {
  return page.evaluate(() => {
    const scroll = document.querySelector('[data-testid="center-workspace-scroll"]');
    return {
      viewport: { w: window.innerWidth, h: window.innerHeight },
      canvases: Array.from(document.querySelectorAll("canvas")).map((c) => {
        const r = c.getBoundingClientRect();
        return { w: Math.round(r.width), h: Math.round(r.height) };
      }),
      scrollWidth: scroll ? scroll.scrollWidth : null,
      clientWidth: scroll ? scroll.clientWidth : null,
      horizontalOverflow: scroll ? scroll.scrollWidth > scroll.clientWidth + 1 : null,
    };
  });
}

const out = {};
for (const [route, name] of [["/usage", "V60_usage"], ["/ops-dashboard", "V61_ops_dashboard"]]) {
  await page.setViewportSize({ width: 1440, height: 900 });
  await goto(route);
  const steps = [];
  for (const [w, h] of [[1440, 900], [1280, 800], [1024, 768], [390, 844]]) {
    await page.setViewportSize({ width: w, height: h });
    await page.waitForTimeout(900);
    steps.push({ at: `${w}x${h}`, ...(await read()) });
  }
  out[name] = steps;
}

fs.writeFileSync(path.join(EVID, "06-chart-resize.json"), `${JSON.stringify({ capturedAt: new Date().toISOString(), routes: out }, null, 2)}\n`, "utf8");
console.log(JSON.stringify(out));
await browser.close();
