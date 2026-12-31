#!/usr/bin/env node
/**
 * Q4-C07 · 双视角「同一资产切换」专项取证（NAV-05 §6/§7）。
 *
 * 目的：在一个**同时挂在业务与技术视角**的资产（item.ontology / item.ontologyProperties，
 * 即 byPerspective["business+technical"]）上做 business -> technical 切换，核对：
 *   1. 切换前后**同一对象 code 不变**（不复制实体）；
 *   2. URL 保留同对象 code + `perspective` 参数；
 *   3. 目标视角的授权叶确实切换到技术组。
 *
 * 用法： Q4C07_PASSWORD=... Q4C07_FRONTEND=http://127.0.0.1:5177 \
 *        node q4c07_browser_perspective.mjs <输出目录>
 */
import { mkdirSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

const PLAYWRIGHT_ENTRY = process.env.Q4C07_PLAYWRIGHT_ENTRY
  ?? "/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/frontend/node_modules/playwright/index.mjs";
const { chromium } = await import(pathToFileURL(PLAYWRIGHT_ENTRY).href);

const BASE = process.env.Q4C07_FRONTEND ?? "http://127.0.0.1:5177";
const PASSWORD = process.env.Q4C07_PASSWORD;
const OUT = resolve(process.argv[2] ?? ".");
const USER = process.env.Q4C07_PERSpective_USER ?? "q4c07_user_dual";
const START_PATH = process.env.Q4C07_PERSpective_PATH ?? "/ontology?perspective=business";
mkdirSync(OUT, { recursive: true });

if (!PASSWORD) {
  console.error("缺少 Q4C07_PASSWORD");
  process.exit(2);
}

async function snapshot(page) {
  return await page.evaluate(() => {
    const txt = (el) => (el?.textContent ?? "").trim().slice(0, 240);
    const list = (sel, attr) =>
      Array.from(document.querySelectorAll(sel)).map((el) => el.getAttribute(attr));
    const byTestId = (id) => {
      const el = document.querySelector(`[data-testid="${id}"]`);
      return el ? txt(el) : null;
    };
    return {
      url: location.pathname + location.search,
      secondaryNavItems: list("[data-nav-item]", "data-nav-item"),
      perspectiveButtons: list("[data-perspective]", "data-perspective"),
      activePerspective:
        document.querySelector("[data-perspective][data-active='true']")?.getAttribute("data-perspective") ?? null,
      nav05PerspectiveSwitcher: byTestId("nav05-perspective-switcher"),
      nav05DataCenterNav: byTestId("nav05-data-center-nav"),
      nav05NavEmpty: byTestId("nav05-nav-empty"),
      __title: document.title,
    };
  });
}

const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
const page = await ctx.newPage();
const out = { base: BASE, user: USER, startPath: START_PATH };

await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 45000 });
await page.fill("input#username", USER);
await page.fill("input#password", PASSWORD);
await page.click("button[type=submit]");
await page.waitForTimeout(2800);
out.__login = { url: page.url(), onLoginPage: page.url().includes("/login") };

await page.goto(`${BASE}${START_PATH}`, { waitUntil: "domcontentloaded", timeout: 45000 });
await page.waitForTimeout(3000);
out.before = await snapshot(page);
await page.screenshot({ path: resolve(OUT, `perspective__${USER}__before.png`), fullPage: true });

const techBtn = page.locator("[data-perspective='technical']");
out.techButtonFound = (await techBtn.count()) > 0;
if (out.techButtonFound) {
  await techBtn.first().click();
  await page.waitForTimeout(3000);
  out.after = await snapshot(page);
  await page.screenshot({ path: resolve(OUT, `perspective__${USER}__after.png`), fullPage: true });
}

await ctx.close();
await browser.close();
writeFileSync(resolve(OUT, "07-browser-perspective-switch.json"), JSON.stringify(out, null, 2));
console.log("perspective switch done ->", OUT);
