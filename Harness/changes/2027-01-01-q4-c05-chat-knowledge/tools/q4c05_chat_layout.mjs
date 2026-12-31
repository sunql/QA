/**
 * Q4-C05 · 聊天布局专项量测（「输入栏不遮挡最后一条消息」）。
 *
 * 真实栈：登录 admin → /chat（空会话）→ 展开历史 → 载入合成会话 q4c05-chat-001
 * → 量测消息滚动容器 / 最后一条消息 / 输入面板几何关系 + 是否已滚到底。
 *
 * 输出：evidence/05-chat-layout.json（并入 03-capture.json 的 flows 摘要）
 */
import fs from "node:fs";
import path from "node:path";

import { chromium } from "/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/q4-c05/frontend/node_modules/playwright-core/index.mjs";

const BASE = process.env.Q4C05_BASE_URL ?? "http://127.0.0.1:5212";
const EVID = process.env.Q4C05_EVIDENCE_DIR ?? "";
const PW = fs.readFileSync(process.env.Q4C05_PASSWORD_FILE ?? "/tmp/q4c05_pw", "utf8").trim();
if (!EVID) throw new Error("缺少 Q4C05_EVIDENCE_DIR");

const browser = await chromium.launch({ headless: true });

async function login(viewport, mobile = false) {
  const ctx = await browser.newContext({
    baseURL: BASE,
    locale: "zh-CN",
    viewport,
    isMobile: mobile,
    hasTouch: mobile,
  });
  const page = await ctx.newPage();
  await page.goto("/login", { waitUntil: "domcontentloaded" });
  await page.locator('input[autocomplete="username"]').fill("q4c05_admin");
  await page.locator('input[autocomplete="current-password"]').fill(PW);
  await page.locator('button[type="submit"]').click();
  await page.waitForURL((u) => !u.pathname.startsWith("/login"), { timeout: 25000 });
  return { ctx, page };
}

async function measureChat(page, marker) {
  return page.evaluate((needle) => {
    const rect = (el) => {
      if (!el) return null;
      const r = el.getBoundingClientRect();
      return { y: Math.round(r.y), bottom: Math.round(r.bottom), h: Math.round(r.height) };
    };
    const ta = document.querySelector("textarea");
    // 输入面板 = 含「发送」按钮的最近祖先
    let panel = ta ? ta.parentElement : null;
    let cur = ta;
    for (let i = 0; i < 8 && cur; i += 1) {
      cur = cur.parentElement;
      if (cur && (cur.textContent || "").includes("发送")) {
        panel = cur;
        break;
      }
    }
    // 消息滚动容器：overflowY auto/scroll 且包含 marker 或消息文本
    let list = null;
    for (const el of document.querySelectorAll("div")) {
      const st = getComputedStyle(el);
      if ((st.overflowY === "auto" || st.overflowY === "scroll") && (el.textContent || "").includes(needle)) {
        if (!el.className.includes("workspaceScroll")) {
          list = el;
          break;
        }
      }
    }
    // 最后一条消息卡片 = 滚动容器内最后一个 .ant-card
    let last = null;
    if (list) {
      const cards = list.querySelectorAll(".ant-card");
      if (cards.length) last = cards[cards.length - 1];
    }
    const lr = rect(last);
    const pr = rect(panel);
    const lrList = rect(list);
    return {
      textarea: rect(ta),
      inputPanel: pr,
      messageList: lrList,
      lastMessage: lr,
      listScrollTop: list ? list.scrollTop : null,
      listScrollHeight: list ? list.scrollHeight : null,
      listClientHeight: list ? list.clientHeight : null,
      scrolledToBottom:
        list ? Math.abs(list.scrollHeight - list.clientHeight - list.scrollTop) <= 2 : null,
      inputCoversLastMessage:
        lr && pr ? lr.bottom > pr.y : lr && ta ? lr.bottom > rect(ta).y : null,
    };
  }, marker);
}

const out = { capturedAt: new Date().toISOString(), viewports: {} };

for (const [w, h, mobile] of [
  [1440, 900, false],
  [1920, 1080, false],
  [1280, 800, false],
  [1024, 768, false],
  [390, 844, true],
]) {
  const { ctx, page } = await login({ width: w, height: h }, mobile);
  await page.goto("/chat", { waitUntil: "domcontentloaded" });
  await page.waitForTimeout(1500);
  // 空会话态：输入栏在视口内
  const empty = await measureChat(page, "输入问题");
  // 载入合成会话
  const toggle = page.locator('button[aria-label="展开历史"]').first();
  if (await toggle.count()) {
    await toggle.click();
    await page.waitForTimeout(600);
  }
  const item = page.locator(".ant-list-item", { hasText: "采购与供应商控制程序" }).first();
  if (await item.count()) {
    await item.click();
    await page.waitForTimeout(1600);
  }
  const loaded = await measureChat(page, "供应商准入");
  out.viewports[`${w}x${h}`] = { empty, loaded };
  await ctx.close();
}

fs.writeFileSync(path.join(EVID, "05-chat-layout.json"), `${JSON.stringify(out, null, 2)}\n`, "utf8");
console.log(JSON.stringify(Object.fromEntries(Object.entries(out.viewports).map(([k, v]) => [k, { covers: v.loaded.inputCoversLastMessage, atBottom: v.loaded.scrolledToBottom, lastBottom: v.loaded.lastMessage?.bottom, panelTop: v.loaded.inputPanel?.y }])), null, 1));
await browser.close();
