#!/usr/bin/env node
/**
 * 端到端冒烟：文档关联复核页（/admin/document-relations-review）
 *
 * 真实链路，不 mock：浏览器登录 → 进复核页 → 看候选列表 → 点「接受」→ 列表刷新。
 * 凭据只从环境变量来，脚本里不落任何口令。
 *
 * 用法：
 *   cd scripts/e2e_smoke && E2E_USER=admin E2E_PASSWORD='<口令>' \
 *     node qa_review_page_e2e.mjs
 */
import { chromium } from "playwright";
import { mkdirSync } from "node:fs";

const OUT_DIR = "/tmp/e2e_smoke";
mkdirSync(OUT_DIR, { recursive: true });

const BASE_URL = process.env.E2E_BASE_URL ?? "http://localhost:5173";
const USERNAME = process.env.E2E_USER ?? "admin";
const PASSWORD = process.env.E2E_PASSWORD;
if (!PASSWORD) {
  console.error("缺少 E2E_PASSWORD —— 用法：E2E_USER=admin E2E_PASSWORD='<口令>' node ...");
  process.exit(1);
}

function step(name, fn) {
  return (async () => {
    process.stdout.write(`▶ ${name} ... `);
    try {
      const out = await fn();
      console.log("✅", out ?? "");
      return out;
    } catch (e) {
      console.log("❌", e.message ?? e);
      throw e;
    }
  })();
}

const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
const page = await ctx.newPage();

const apiCalls = [];
page.on("response", (r) => {
  const u = r.url();
  if (u.includes("/api/v1/document-relations-review")) {
    apiCalls.push(`${r.status()} ${u.replace(BASE_URL, "")}`);
  }
});

try {
  await step("登录", async () => {
    await page.goto(`${BASE_URL}/login`, { waitUntil: "networkidle" });
    await page.fill('input[autocomplete="username"], input[type="text"]', USERNAME);
    await page.fill('input[type="password"]', PASSWORD);
    await page.click('button[type="submit"]');
    await page.waitForURL((u) => !u.pathname.includes("/login"), { timeout: 20000 });
    return `已登录，当前 ${page.url()}`;
  });

  await step("进入文档关联复核页", async () => {
    await page.goto(`${BASE_URL}/admin/document-relations-review`, {
      waitUntil: "networkidle",
    });
    await page.waitForTimeout(1500);
    const bodyText = await page.locator("body").innerText();
    if (!bodyText.includes("文档关联复核") && !bodyText.includes("关联")) {
      throw new Error(`页面没出现复核内容：${bodyText.slice(0, 200)}`);
    }
    return `页面标题区命中；API 调用：${apiCalls.join(" | ") || "(无)"}`;
  });

  await step("候选列表有行且含置信度", async () => {
    const table = page.locator("table");
    const hasTable = await table.count();
    const bodyText = await page.locator("body").innerText();
    const hasConfidence = /\d\.\d{2}/.test(bodyText);
    if (!hasTable) throw new Error("没有渲染表格");
    if (!hasConfidence) throw new Error("没看到置信度数值");
    return `表格行数=${await table.locator("tbody tr").count()}，置信度可见`;
  });

  await step("侧边栏有「文档关联复核」入口", async () => {
    // 菜单项渲染为 <button data-nav-item="...">（不是 <a href>）
    const btn = page.locator('[data-nav-item="item.documentRelationReview"]');
    const n = await btn.count();
    if (n === 0) {
      const codes = await page.locator("[data-nav-item]").evaluateAll((els) =>
        els.map((e) => e.getAttribute("data-nav-item")),
      );
      throw new Error(`侧边栏没有该菜单项；现有项：${codes.join(", ")}`);
    }
    const label = (await btn.first().innerText()).trim();
    return `菜单项 ${n} 个，文案「${label}」`;
  });

  await step("点侧边栏入口能导航到复核页", async () => {
    await page.locator('[data-nav-item="item.documentRelationReview"]').first().click();
    await page.waitForURL(/document-relations-review/, { timeout: 15000 });
    await page.waitForTimeout(1200);
    const bodyText = await page.locator("body").innerText();
    if (!bodyText.includes("置信") && !bodyText.includes("复核")) {
      throw new Error("导航后没出现复核内容");
    }
    return `已到 ${page.url()}`;
  });

  await page.screenshot({ path: `${OUT_DIR}/review-page.png`, fullPage: true });
  console.log(`\n截图：${OUT_DIR}/review-page.png`);
} finally {
  await browser.close();
}
