#!/usr/bin/env node
/**
 * Q4-C07 · 真实浏览器取证 v2（壳层导航 + 视角切换 + 撤权场景）。
 *
 * 与 v1 的差别：
 * - 采集**七中心壳层**观测点（中心栏 / 二级栏叶码 / 收藏 / 视角切换器）；
 * - 采集**视角切换**前后同一资产的 URL 与可见性（perspective=business|technical）；
 * - 追加**撤权场景**（外部撤销授权后刷新页面，验证 out-of-scope / 无残留入口）。
 *
 * 撤权由外部脚本（q4c07_revoke.py）在本脚本之外执行；本脚本只负责「撤权后」的观察。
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
const MODE = process.argv[3] ?? "shell";
mkdirSync(OUT, { recursive: true });

if (!PASSWORD) {
  console.error("缺少 Q4C07_PASSWORD");
  process.exit(2);
}

async function snapshot(page) {
  return await page.evaluate(() => {
    const txt = (el) => (el?.textContent ?? "").trim().slice(0, 200);
    const list = (sel, attr) =>
      Array.from(document.querySelectorAll(sel)).map((el) => el.getAttribute(attr));
    const byTestId = (id) => {
      const el = document.querySelector(`[data-testid="${id}"]`);
      return el ? txt(el) : null;
    };
    return {
      url: location.pathname + location.search,
      centers: list("[data-rail-center]", "data-rail-center"),
      activeCenter: (document.querySelector("[data-rail-center][data-active='true']") ?? {})
        .getAttribute?.("data-rail-center") ?? null,
      secondaryNavItems: list("[data-nav-item]", "data-nav-item"),
      favoriteItems: list("[data-nav-favorite]", "data-nav-favorite"),
      perspectiveButtons: list("[data-perspective]", "data-perspective"),
      activePerspective:
        document.querySelector("[data-perspective][data-active='true']")?.getAttribute("data-perspective")
        ?? null,
      perspectiveSwitchVisible: byTestId("perspective-switch") !== null,
      centerSecondary: byTestId("center-secondary-title"),
      tests: {
        perspectiveSwitch: byTestId("perspective-switch"),
        nav05PerspectiveSwitcher: byTestId("nav05-perspective-switcher"),
        nav05DataCenterNav: byTestId("nav05-data-center-nav"),
        nav05NavEmpty: byTestId("nav05-nav-empty"),
        businessObjectReadonly: byTestId("nav05-business-object-readonly"),
        cardGrid: byTestId("ont01-card-grid"),
        appDirectory: byTestId("application-directory-page"),
        appDirectoryEmpty: byTestId("application-directory-empty"),
        procurementCard: byTestId("application-directory-procurement-card"),
        procurementWorkspace: byTestId("procurement-workspace"),
        procurementNoAccess: byTestId("procurement-workspace-no-access"),
        procurementOutOfScope: byTestId("procurement-workspace-out-of-scope"),
        procurementRedirectNoAccess: byTestId("procurement-workspace-redirect-no-access"),
        procurementRedirect: byTestId("procurement-workspace-redirect"),
      },
      dynamicTestIds: Array.from(
        new Set(
          Array.from(document.querySelectorAll("[data-testid]"))
            .map((el) => el.getAttribute("data-testid"))
            .filter((v) => v && /^(application-directory-(procurement-leaf|entry)-|procurement-workspace-(nav|favorite)-)/.test(v)),
        ),
      ).sort(),
    };
  });
}

async function goto(page, path, name, result, shot = true) {
  const errors = [];
  const handler = (msg) => {
    if (msg.type() === "error") errors.push(String(msg.text()).slice(0, 180));
  };
  page.on("console", handler);
  try {
    const resp = await page.goto(`${BASE}${path}`, { waitUntil: "domcontentloaded", timeout: 45000 });
    await page.waitForTimeout(2600);
    const snap = await snapshot(page);
    if (shot) await page.screenshot({ path: resolve(OUT, `${name}.png`), fullPage: true });
    result[name] = { path, httpStatus: resp ? resp.status() : null, ...snap, consoleErrors: errors.slice(0, 6) };
  } catch (err) {
    result[name] = { path, error: String(err).slice(0, 260), consoleErrors: errors.slice(0, 6) };
  } finally {
    page.off("console", handler);
  }
}

async function login(page, username) {
  await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 45000 });
  await page.fill("input#username", username);
  await page.fill("input#password", PASSWORD);
  await page.click("button[type=submit]");
  await page.waitForTimeout(2800);
  return { url: page.url(), onLoginPage: page.url().includes("/login") };
}

const browser = await chromium.launch({ headless: true });
const out = { mode: MODE, base: BASE, identities: {} };

if (MODE === "shell") {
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
  for (const username of IDENTITIES) {
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const page = await ctx.newPage();
    const result = {};
    result.__login = await login(page, username);
    await goto(page, "/home", `${username}__home`, result);
    await goto(page, "/business-objects", `${username}__business-objects`, result);
    await goto(page, "/business-objects/SUPPLIER", `${username}__business-object-SUPPLIER`, result);
    // 视角切换：点 technical 按钮 → 同资产换视角（记录 URL 与可见性）
    const before = await snapshot(page);
    let after = null;
    const techBtn = page.locator("[data-perspective='technical']");
    if (await techBtn.count()) {
      await techBtn.first().click();
      await page.waitForTimeout(2600);
      after = await snapshot(page);
      await page.screenshot({ path: resolve(OUT, `${username}__perspective-technical.png`), fullPage: true });
    }
    result.__perspectiveSwitch = { before: { url: before.url, perspective: before.activePerspective }, after: after ? { url: after.url, perspective: after.activePerspective, navItems: after.secondaryNavItems } : null };
    out.identities[username] = result;
    await ctx.close();
  }
} else if (MODE === "revoked") {
  // 撤权后观察：身份与观察路径可由环境变量给出（撤权由外部脚本执行）
  const user = process.env.Q4C07_REVOKE_USER ?? "q4c07_po_chase";
  const paths = (process.env.Q4C07_REVOKE_PATHS ?? "/applications,/procurement,/procurement/chase,/home")
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await ctx.newPage();
  const result = {};
  result.__login = await login(page, user);
  for (const p of paths) {
    const slug = p.replace(/^\//, "").replace(/[/.]/g, "-") || "root";
    await goto(page, p, `revoked__${slug}`, result);
  }
  out.identities[user] = result;
  await ctx.close();
} else if (MODE === "navcenters-off") {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await ctx.newPage();
  const result = {};
  result.__login = await login(page, "q4c07_admin");
  await goto(page, "/home", "navcenters-off__home", result);
  await goto(page, "/applications", "navcenters-off__applications", result);
  out.identities.q4c07_admin = result;
  await ctx.close();
}

await browser.close();
writeFileSync(resolve(OUT, `06-browser-${MODE}.json`), JSON.stringify(out, null, 2));
console.log("browser", MODE, "done ->", OUT);
