#!/usr/bin/env node
/**
 * Q4-C07 · 真实浏览器取证（Playwright + Chromium）。
 *
 * 做什么
 * ------
 * 1. 以**真实登录页**逐身份登录（不注入 token、不 mock 接口）；
 * 2. 走查应用目录 `/applications`、采购工作区 `/procurement`、各采购子页直达；
 * 3. 走查数据中心 `/business-objects`、`/object-workbench/SUPPLIER`（双视角切换器）；
 * 4. 采集 data-testid 观测点 + 截图（PNG 落 evidence/）。
 *
 * 纪律：口令只从环境变量 Q4C07_PASSWORD 读；脚本与产物不含口令/令牌。
 */
import { mkdirSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

// playwright 解析：脚本在 Harness/ 下，node_modules 在 frontend/ ⇒ 用绝对路径动态 import
const PLAYWRIGHT_ENTRY = process.env.Q4C07_PLAYWRIGHT_ENTRY
  ?? "/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/frontend/node_modules/playwright/index.mjs";
const { chromium } = await import(pathToFileURL(PLAYWRIGHT_ENTRY).href);

const BASE = process.env.Q4C07_FRONTEND ?? "http://127.0.0.1:5177";
const PASSWORD = process.env.Q4C07_PASSWORD;
const OUT = resolve(process.argv[2] ?? ".");
mkdirSync(OUT, { recursive: true });

if (!PASSWORD) {
  console.error("缺少 Q4C07_PASSWORD");
  process.exit(2);
}

const IDENTITIES = [
  "q4c07_admin",
  "q4c07_user_biz",
  "q4c07_user_tech",
  "q4c07_user_dual",
  "q4c07_noauth",
  "q4c07_po_chase",
  "q4c07_po_run",
  "q4c07_po_design",
];

const PROBE_IDS = [
  "application-directory-page",
  "application-directory-empty",
  "application-directory-loading",
  "application-directory-leaves-loading",
  "application-directory-leaves-error",
  "application-directory-menu-error",
  "application-directory-procurement-card",
  "application-directory-procurement-enter",
  "application-directory-published",
  "application-directory-agents",
  "procurement-workspace",
  "procurement-workspace-nav",
  "procurement-workspace-no-access",
  "procurement-workspace-out-of-scope",
  "procurement-workspace-loading",
  "procurement-workspace-error",
  "procurement-workspace-redirect",
  "procurement-workspace-redirect-no-access",
  "procurement-workspace-redirect-loading",
  "procurement-workspace-redirect-error",
  "nav05-perspective-switcher",
  "nav05-data-center-nav",
  "nav05-nav-empty",
  "nav05-business-object-readonly",
  "ont01-card-grid",
  "ont01-card-pagination",
];

async function collect(page) {
  const ids = await page.evaluate((probeIds) => {
    const found = {};
    for (const id of probeIds) {
      const el = document.querySelector(`[data-testid="${id}"]`);
      if (el) found[id] = (el.textContent ?? "").trim().slice(0, 220);
    }
    const dynamic = Array.from(document.querySelectorAll("[data-testid]"))
      .map((el) => el.getAttribute("data-testid"))
      .filter((v) => v && /^(application-directory-(procurement-leaf|entry)-|procurement-workspace-(nav|favorite)-)/.test(v));
    found.__dynamic = Array.from(new Set(dynamic)).sort();
    found.__title = document.title;
    found.__url = location.pathname + location.search;
    return found;
  }, PROBE_IDS);
  return ids;
}

async function gotoAndShoot(page, path, name, result) {
  const errors = [];
  const handler = (msg) => {
    if (msg.type() === "error") errors.push(String(msg.text()).slice(0, 200));
  };
  page.on("console", handler);
  try {
    const resp = await page.goto(`${BASE}${path}`, { waitUntil: "domcontentloaded", timeout: 45000 });
    await page.waitForTimeout(2500);
    const probed = await collect(page);
    await page.screenshot({ path: resolve(OUT, `${name}.png`), fullPage: true });
    result[name] = {
      path,
      httpStatus: resp ? resp.status() : null,
      finalUrl: probed.__url,
      probes: Object.fromEntries(Object.entries(probed).filter(([k]) => k !== "__dynamic")),
      dynamicTestIds: probed.__dynamic,
      consoleErrors: errors.slice(0, 8),
    };
  } catch (err) {
    result[name] = { path, error: String(err).slice(0, 300), consoleErrors: errors.slice(0, 8) };
  } finally {
    page.off("console", handler);
  }
}

const browser = await chromium.launch({ headless: true });
const all = {};

for (const username of IDENTITIES) {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await ctx.newPage();
  const result = {};
  await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 45000 });
  await page.fill("input#username", username);
  await page.fill("input#password", PASSWORD);
  await page.click("button[type=submit]");
  await page.waitForTimeout(3000);
  result.__login = {
    url: page.url(),
    onLoginPage: page.url().includes("/login"),
    storageKeys: await page.evaluate(() => Object.keys(localStorage)),
  };
  await gotoAndShoot(page, "/applications", `${username}__applications`, result);
  await gotoAndShoot(page, "/procurement", `${username}__procurement-root`, result);
  await gotoAndShoot(page, "/procurement/chase", `${username}__procurement-chase`, result);
  await gotoAndShoot(page, "/procurement/copilot", `${username}__procurement-copilot`, result);
  await gotoAndShoot(page, "/business-objects", `${username}__business-objects`, result);
  await gotoAndShoot(page, "/business-objects/SUPPLIER", `${username}__business-object-SUPPLIER`, result);
  await gotoAndShoot(page, "/object-workbench/SUPPLIER", `${username}__workbench-SUPPLIER`, result);
  all[username] = result;
  await ctx.close();
}

await browser.close();
writeFileSync(resolve(OUT, "05-browser-walkthrough.json"), JSON.stringify(all, null, 2));
console.log("browser walkthrough done ->", OUT);
