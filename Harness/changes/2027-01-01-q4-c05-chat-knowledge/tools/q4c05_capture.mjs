/**
 * Q4-C05 · UI-V14 第二轮（智能问答与企业知识）真实页面采集。
 *
 * 目标栈：vite dev 5212 → uvicorn 127.0.0.1:8062 → 5434/qa_metadata_test_q4c05（alembic 0235）。
 * 纪律：真实浏览器 + 真实后端 + 真实数据，禁止 mock / 禁止 page.route。
 * 截图：docs/nav/ui/shots/q4-c05/（新目录，不改写任何既有截图）
 * 证据：Harness/changes/2027-01-01-q4-c05-chat-knowledge/evidence/
 *
 * 运行（cwd = frontend，以便加载 playwright-core）：
 *   Q4C05_BASE_URL=http://127.0.0.1:5212 \
 *   Q4C05_SHOTS_DIR=<abs>/docs/nav/ui/shots/q4-c05 \
 *   Q4C05_EVIDENCE_DIR=<abs>/Harness/changes/2027-01-01-q4-c05-chat-knowledge/evidence \
 *   Q4C05_PASSWORD_FILE=/tmp/q4c05_pw \
 *     node <archive>/tools/q4c05_capture.mjs
 */
import fs from "node:fs";
import path from "node:path";

import { chromium } from "/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/q4-c05/frontend/node_modules/playwright-core/index.mjs";

const BASE = process.env.Q4C05_BASE_URL ?? "http://127.0.0.1:5212";
const SHOTS = process.env.Q4C05_SHOTS_DIR ?? "";
const EVID = process.env.Q4C05_EVIDENCE_DIR ?? "";
const PW = fs.readFileSync(process.env.Q4C05_PASSWORD_FILE ?? "/tmp/q4c05_pw", "utf8").trim();

if (!SHOTS || !EVID) throw new Error("缺少 Q4C05_SHOTS_DIR / Q4C05_EVIDENCE_DIR");
fs.mkdirSync(SHOTS, { recursive: true });
fs.mkdirSync(EVID, { recursive: true });

const shotsTaken = [];
const measurements = {};
const flows = {};
const consoleErrors = [];

function saveJson(name, data) {
  fs.writeFileSync(path.join(EVID, name), `${JSON.stringify(data, null, 2)}\n`, "utf8");
}

const browser = await chromium.launch({ headless: true });

async function login(username, viewport = { width: 1440, height: 900 }, opts = {}) {
  const context = await browser.newContext({
    baseURL: BASE,
    locale: "zh-CN",
    colorScheme: "light",
    deviceScaleFactor: 1,
    viewport,
    isMobile: opts.mobile ?? false,
    hasTouch: opts.mobile ?? false,
  });
  const page = await context.newPage();
  page.on("pageerror", (err) =>
    consoleErrors.push({ user: username, type: "pageerror", message: String(err).slice(0, 300) }),
  );
  page.on("console", (msg) => {
    if (msg.type() === "error") consoleErrors.push({ user: username, type: "console", message: msg.text().slice(0, 200) });
  });
  await page.goto("/login", { waitUntil: "domcontentloaded" });
  await page.locator('input[autocomplete="username"]').fill(username);
  await page.locator('input[autocomplete="current-password"]').fill(PW);
  await page.locator('button[type="submit"]').click();
  await page.waitForURL((u) => !u.pathname.startsWith("/login"), { timeout: 25000 });
  return { context, page };
}

async function waitShell(page) {
  await page
    .waitForFunction(() => !document.querySelector('[data-testid="center-loading"]'), undefined, { timeout: 25000 })
    .catch(() => undefined);
  await page
    .waitForFunction(() => !document.querySelector(".ant-spin-spinning, .ant-skeleton-active"), undefined, { timeout: 15000 })
    .catch(() => undefined);
  await page.waitForTimeout(700);
}

async function shoot(page, name, fullPage = false) {
  const file = `${name}.png`;
  await page.screenshot({ path: path.join(SHOTS, file), fullPage });
  shotsTaken.push({
    file: `docs/nav/ui/shots/q4-c05/${file}`,
    fullPage,
    url: page.url(),
    viewport: page.viewportSize(),
  });
  return file;
}

async function goto(page, route) {
  await page.goto(route, { waitUntil: "domcontentloaded" });
  await waitShell(page);
  await page.waitForTimeout(500);
}

async function measure(page) {
  return page.evaluate(() => {
    const rect = (el) => {
      if (!el) return null;
      const r = el.getBoundingClientRect();
      return { x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height), bottom: Math.round(r.bottom) };
    };
    const style = (el) => {
      if (!el) return null;
      const s = getComputedStyle(el);
      return { fontSize: s.fontSize, fontWeight: s.fontWeight, color: s.color };
    };
    const h1 = document.querySelector('[data-testid="page-header"] h1');
    const scroll = document.querySelector('[data-testid="center-workspace-scroll"]');
    const topbar = document.querySelector('[data-testid="center-topbar"]');
    return {
      url: location.pathname + location.search,
      title: document.title,
      h1Text: h1 ? (h1.textContent ?? "").trim() : null,
      h1Style: style(h1),
      h1Count: document.querySelectorAll("h1").length,
      h2Texts: Array.from(document.querySelectorAll("h2")).map((e) => (e.textContent ?? "").trim()),
      pageHeaderCount: document.querySelectorAll('[data-testid="page-header"]').length,
      topbar: style(topbar),
      topbarRect: rect(topbar),
      scrollWidth: scroll ? scroll.scrollWidth : null,
      clientWidth: scroll ? scroll.clientWidth : null,
      docScrollWidth: document.documentElement.scrollWidth,
      innerWidth: window.innerWidth,
      alerts: Array.from(document.querySelectorAll(".ant-alert")).map((e) => (e.textContent ?? "").trim().slice(0, 160)),
      toasts: Array.from(document.querySelectorAll(".ant-message-notice")).map((e) => (e.textContent ?? "").trim()),
      tables: document.querySelectorAll(".ant-table").length,
      tableRows: document.querySelectorAll(".ant-table-tbody tr.ant-table-row").length,
      cards: document.querySelectorAll("[data-card-surface]").length,
      tabs: Array.from(document.querySelectorAll('[role="tab"]')).map((e) => (e.textContent ?? "").trim()),
      activeTab: (document.querySelector('[role="tab"][aria-selected="true"]')?.textContent ?? "").trim() || null,
      mobileNav: document.querySelector('[data-testid="center-mobile-nav"]') !== null,
      desktopRail: document.querySelector('[data-testid="center-rail"]') !== null,
      secondaryNavLeafCodes: Array.from(document.querySelectorAll('[data-testid="center-secondary"] [data-nav-item]')).map((e) => e.getAttribute("data-nav-item")),
      bodyTextSample: (document.body.innerText ?? "").slice(0, 280).replace(/\s+/g, " "),
    };
  });
}

/** 聊天页布局量测：输入栏顶 vs 最后一条消息底（判定「输入栏不遮最后一条消息」）。 */
async function measureChatLayout(page) {
  return page.evaluate(() => {
    const rect = (el) => {
      if (!el) return null;
      const r = el.getBoundingClientRect();
      return { y: Math.round(r.y), bottom: Math.round(r.bottom), h: Math.round(r.height) };
    };
    const textarea = document.querySelector("textarea");
    // 输入面板 = textarea 的祖先（.ant-card 或容器）向上找一块带 padding 的容器
    let inputPanel = textarea ? textarea.parentElement : null;
    let cur = textarea;
    for (let i = 0; i < 6 && cur; i += 1) {
      cur = cur.parentElement;
      if (cur && cur.textContent && cur.textContent.includes("发送")) {
        inputPanel = cur;
        break;
      }
    }
    const allMessages = Array.from(document.querySelectorAll('[data-testid="chat-message"], .ant-card'));
    // 最后一条消息卡片（assistant 卡）
    const cards = Array.from(document.querySelectorAll(".ant-card")).filter((c) => c.textContent && c.textContent.trim().length > 0);
    const lastCard = cards.length ? cards[cards.length - 1] : null;
    // 消息列表滚动容器：overflowY auto 的祖先
    let listEl = lastCard;
    while (listEl && listEl !== document.body) {
      const st = getComputedStyle(listEl);
      if (st.overflowY === "auto" || st.overflowY === "scroll") break;
      listEl = listEl.parentElement;
    }
    return {
      textarea: rect(textarea),
      inputPanel: rect(inputPanel),
      lastMessage: rect(lastCard),
      messageList: rect(listEl),
      messageListScrollTop: listEl ? listEl.scrollTop : null,
      messageListScrollHeight: listEl ? listEl.scrollHeight : null,
      messageListClientHeight: listEl ? listEl.clientHeight : null,
      messageCount: cards.length,
      inputCoversLastMessage:
        rect(lastCard) && rect(inputPanel) ? rect(lastCard).bottom > rect(inputPanel).y : null,
    };
  });
}

async function toggleDark(page) {
  await page.locator('[data-testid="user-menu-trigger"]').click();
  await page.locator('[data-testid="user-menu-theme-toggle"]').waitFor({ state: "visible", timeout: 10000 });
  await page.locator('[data-testid="user-menu-theme-toggle"]').click();
  await page.waitForTimeout(900);
}

async function switchEnglish(page) {
  await page.locator('[data-testid="user-menu-trigger"]').click();
  const en = page.locator(".ant-dropdown-menu-item", { hasText: /^EN$/ }).first();
  await en.waitFor({ state: "visible", timeout: 10000 });
  await en.click();
  await page.waitForTimeout(900);
}

// ─── 1. 检查点路由（admin；矩阵视口）──────────────────────────────────────
const admin = await login("q4c05_admin");

const ROUTES = [
  { id: "V01", name: "chat", route: "/chat", viewports: [[1440, 900], [1920, 1080], [1280, 800], [1024, 768], [390, 844]] },
  { id: "V02", name: "home", route: "/home", viewports: [[1440, 900], [1920, 1080]] },
  { id: "V17", name: "documents", route: "/documents", viewports: [[1440, 900], [1920, 1080], [1280, 800], [1024, 768], [390, 844]] },
  { id: "V18", name: "wiki_pages", route: "/admin/wiki-pages", viewports: [[1440, 900], [1920, 1080]] },
  { id: "V19", name: "wiki_chat", route: "/wiki-chat", viewports: [[1440, 900], [1920, 1080]] },
  { id: "V20", name: "wiki_categories", route: "/admin/wiki-categories", viewports: [[1440, 900], [1920, 1080]] },
  { id: "V21", name: "wiki_links", route: "/admin/wiki-links", viewports: [[1440, 900], [1920, 1080]] },
  { id: "V22", name: "wiki_graph", route: "/admin/wiki-graph", viewports: [[1440, 900], [1920, 1080]] },
  { id: "V23", name: "document_relations_review", route: "/admin/document-relations-review", viewports: [[1440, 900], [1920, 1080]] },
  { id: "V24", name: "retrieval_evals", route: "/retrieval-evals", viewports: [[1440, 900], [1920, 1080]] },
  { id: "V28", name: "wiki_import", route: "/admin/wiki-import", viewports: [[1440, 900], [1920, 1080]] },
  { id: "V29", name: "contract_clauses", route: "/contract-clauses", viewports: [[1440, 900], [1920, 1080]] },
  { id: "V75", name: "preview", route: "/preview?documentKey=SAMPLE-EVAL-001&versionId=20", viewports: [[1440, 900], [1920, 1080]] },
];

for (const { id, name, route, viewports } of ROUTES) {
  for (const [w, h] of viewports) {
    const mobile = w <= 390;
    let ctx;
    if (mobile) {
      ctx = await login("q4c05_admin", { width: w, height: h }, { mobile: true });
    } else {
      ctx = admin;
      await admin.page.setViewportSize({ width: w, height: h });
    }
    try {
      await goto(ctx.page, route);
      measurements[`${id}_${name}_${w}x${h}`] = await measure(ctx.page);
      await shoot(ctx.page, `${id}_${name}_${w}x${h}`);
    } catch (err) {
      consoleErrors.push({ user: "q4c05_admin", type: "capture-error", message: `${id} ${route} ${w}x${h}: ${err}` });
    }
    if (mobile) await ctx.context.close();
  }
}

// ─── 2. V71：/chat 已返回的答案及授权引用区（合成会话，脱敏）───────────────
async function openChatSession(page) {
  await goto(page, "/chat");
  // 打开历史面板
  const toggle = page.locator('button[aria-label="展开历史"]').first();
  if (await toggle.count()) {
    await toggle.click();
    await page.waitForTimeout(600);
  }
  const item = page.locator(".ant-list-item", { hasText: "采购与供应商控制程序" }).first();
  if (await item.count()) {
    await item.click();
    await page.waitForTimeout(1500);
  }
}

for (const vp of [[1440, 900], [1920, 1080], [1280, 800], [1024, 768], [390, 844]]) {
  const [w, h] = vp;
  const mobile = w <= 390;
  const ctx = mobile
    ? await login("q4c05_admin", { width: w, height: h }, { mobile: true })
    : admin;
  if (!mobile) await admin.page.setViewportSize({ width: w, height: h });
  try {
    await openChatSession(ctx.page);
    measurements[`V71_answer_citations_${w}x${h}`] = await measure(ctx.page);
    flows[`V71_chatLayout_${w}x${h}`] = await measureChatLayout(ctx.page);
    await shoot(ctx.page, `V71_answer_citations_${w}x${h}`);
  } catch (err) {
    consoleErrors.push({ user: "q4c05_admin", type: "capture-error", message: `V71 ${w}x${h}: ${err}` });
  }
  if (mobile) await ctx.context.close();
}

// ─── 3. V17 知识问答（doc_qa 引用）→ V75 从测试文档进入 /preview ───────────
const docPage = await admin.page;
await admin.page.setViewportSize({ width: 1440, height: 900 });
await goto(docPage, "/documents");
// 切到「知识问答」Tab
const docQaTab = docPage.locator('[role="tab"]', { hasText: "知识问答" }).first();
if (await docQaTab.count()) {
  await docQaTab.click();
  await docPage.waitForTimeout(1200);
}
const docQaItem = docPage.locator(".ant-list-item", { hasText: "SAMPLE-EVAL-001" }).first();
if (await docQaItem.count()) {
  await docQaItem.click();
  await docPage.waitForTimeout(1500);
}
measurements.V17_docqa_citations_1440x900 = await measure(docPage);
await shoot(docPage, "V17_docqa_citations_1440x900");

// 点击引用链接 → 新窗口 /preview?documentKey=...&versionId=...#blk-...
let previewUrl = null;
try {
  const [popup] = await Promise.all([
    admin.context.waitForEvent("page", { timeout: 12000 }),
    docPage.locator(".doc-qa-citation-link").first().click(),
  ]);
  await popup.waitForLoadState("domcontentloaded").catch(() => undefined);
  await popup.waitForTimeout(1800);
  previewUrl = popup.url();
  flows.V75_preview_popup = { url: previewUrl, pathname: (() => { try { return new URL(previewUrl).pathname; } catch { return null; } })() };
  // /preview 内容量测
  flows.V75_preview_dom = await popup.evaluate(() => {
    const h1 = document.querySelector('[data-testid="page-header"] h1');
    const frame = document.querySelector("iframe");
    const doc = frame?.contentDocument;
    const highlighted = doc ? doc.querySelectorAll(".doc-anchor-highlight").length : null;
    const hasAnchor = doc ? doc.querySelector("#blk-0001") !== null || doc.querySelector("[id^='blk-']") !== null : null;
    return {
      url: location.pathname + location.search + location.hash,
      h1: h1 ? (h1.textContent ?? "").trim() : null,
      iframe: frame !== null,
      highlightedCount: highlighted,
      hasBlockAnchor: hasAnchor,
    };
  });
  await popup.setViewportSize({ width: 1440, height: 900 }).catch(() => undefined);
  await popup.screenshot({ path: path.join(SHOTS, "V75_preview_from_test_doc_1440x900.png") });
  shotsTaken.push({
    file: "docs/nav/ui/shots/q4-c05/V75_preview_from_test_doc_1440x900.png",
    fullPage: false,
    url: previewUrl,
    viewport: { width: 1440, height: 900 },
  });
  await popup.close();
} catch (err) {
  flows.V75_preview_popup = { error: String(err) };
  consoleErrors.push({ user: "q4c05_admin", type: "capture-error", message: `V75 popup: ${err}` });
}

// ─── 4. 文档：上传弹窗 / 解析状态（V17 复核：上传、解析状态）────────────────
await goto(docPage, "/documents");
try {
  const uploadBtn = docPage.locator("button", { hasText: "上传文档" }).first();
  if (await uploadBtn.count()) {
    await uploadBtn.click();
    await docPage.waitForTimeout(900);
    measurements.V17_documents_upload_modal_1440x900 = await measure(docPage);
    await shoot(docPage, "V17_documents_upload_modal_1440x900");
    // 关闭弹窗（footer 按钮文案「关闭」/右上角 close）
    const closeBtn = docPage.locator(".ant-modal-close").first();
    if (await closeBtn.count()) await closeBtn.click();
    else {
      const cancelBtn = docPage.locator('.ant-modal-footer button', { hasText: /关闭|取\s*消/ }).first();
      if (await cancelBtn.count()) await cancelBtn.click();
    }
    await docPage.waitForTimeout(700);
  }
} catch (err) {
  consoleErrors.push({ user: "q4c05_admin", type: "capture-error", message: `V17 upload modal: ${err}` });
}
try {
  const parseBtn = docPage.locator(".ant-table-tbody tr.ant-table-row button", { hasText: "解析块" }).first();
  if (await parseBtn.count()) {
    await parseBtn.click();
    await docPage.waitForTimeout(1400);
    measurements.V17_documents_parse_drawer_1440x900 = await measure(docPage);
    await shoot(docPage, "V17_documents_parse_drawer_1440x900");
    const closeBtn = docPage.locator(".ant-drawer .ant-drawer-close").first();
    if (await closeBtn.count()) await closeBtn.click();
    await docPage.waitForTimeout(500);
  }
} catch (err) {
  consoleErrors.push({ user: "q4c05_admin", type: "capture-error", message: `V17 parse drawer: ${err}` });
}

// ─── 5. 暗色 / 英文（关键路由）────────────────────────────────────────────
const darkAdmin = await login("q4c05_admin");
for (const [route, name] of [
  ["/chat", "V01_chat"],
  ["/documents", "V17_documents"],
  ["/admin/wiki-pages", "V18_wiki_pages"],
  ["/wiki-chat", "V19_wiki_chat"],
  ["/contract-clauses", "V29_contract_clauses"],
]) {
  await darkAdmin.page.setViewportSize({ width: 1440, height: 900 });
  await goto(darkAdmin.page, route);
  await toggleDark(darkAdmin.page);
  measurements[`${name}_dark_1440x900`] = await measure(darkAdmin.page);
  await shoot(darkAdmin.page, `${name}_dark_1440x900`);
  await toggleDark(darkAdmin.page);
}

const enAdmin = await login("q4c05_admin");
for (const [route, name] of [
  ["/chat", "V01_chat"],
  ["/documents", "V17_documents"],
  ["/admin/wiki-pages", "V18_wiki_pages"],
  ["/wiki-chat", "V19_wiki_chat"],
  ["/contract-clauses", "V29_contract_clauses"],
]) {
  await enAdmin.page.setViewportSize({ width: 1440, height: 900 });
  await goto(enAdmin.page, route);
  await switchEnglish(enAdmin.page);
  measurements[`${name}_en_1440x900`] = await measure(enAdmin.page);
  await shoot(enAdmin.page, `${name}_en_1440x900`);
}

// ─── 6. 390 窄屏菜单展开（V01）───────────────────────────────────────────
const mAdmin = await login("q4c05_admin", { width: 390, height: 844 }, { mobile: true });
await goto(mAdmin.page, "/chat");
const menuBtn = mAdmin.page.locator('[data-testid="center-menu-button"]').first();
if (await menuBtn.count()) {
  await menuBtn.click();
  await mAdmin.page.locator('[data-testid="center-mobile-nav"]').waitFor({ state: "visible", timeout: 10000 }).catch(() => undefined);
  await mAdmin.page.waitForTimeout(600);
  measurements.V01_390_menu = await measure(mAdmin.page);
  await shoot(mAdmin.page, "V01_chat_390x844_menu");
} else {
  consoleErrors.push({ user: "q4c05_admin", type: "capture-error", message: "390 菜单按钮未找到" });
}

// ─── 7. 隐藏项（V25/V26/V27）：库存隐藏 —— 不可见 + 直达页（不开放菜单）────
for (const [route, name] of [
  ["/admin/wiki-conflicts", "V25_wiki_conflicts_direct"],
  ["/admin/wiki-suggestions", "V26_wiki_suggestions_direct"],
  ["/admin/wiki-coverage", "V27_wiki_coverage_direct"],
]) {
  await admin.page.setViewportSize({ width: 1440, height: 900 });
  await goto(admin.page, route);
  measurements[`hidden_${name}_1440x900`] = await measure(admin.page);
  await shoot(admin.page, `hidden_${name}_1440x900`);
}

// ─── 8. 角色：授权用户 / 无授权 ───────────────────────────────────────────
const know = await login("q4c05_know");
await know.page.setViewportSize({ width: 1440, height: 900 });
await goto(know.page, "/chat");
measurements.role_know_chat_1440 = await measure(know.page);
await shoot(know.page, "role_know_chat_1440x900");
await goto(know.page, "/admin/wiki-links");
await know.page.waitForTimeout(1000);
measurements.role_know_wiki_links_1440 = await measure(know.page);
await shoot(know.page, "role_know_wiki_links_403_1440x900");

const noauth = await login("q4c05_noauth");
await noauth.page.setViewportSize({ width: 1440, height: 900 });
await goto(noauth.page, "/chat");
await noauth.page.waitForTimeout(800);
measurements.role_noauth_chat_1440 = await measure(noauth.page);
await shoot(noauth.page, "role_noauth_chat_1440x900");

saveJson("03-capture.json", {
  capturedAt: new Date().toISOString(),
  measurements,
  flows,
  consoleErrors,
});
fs.writeFileSync(
  path.join(EVID, "04-shot-manifest.csv"),
  ["file,fullPage,url,viewport"].join(",") +
    "\n" +
    shotsTaken
      .map((s) =>
        [s.file, s.fullPage, `"${String(s.url).replace(/"/g, '""')}"`, s.viewport ? `${s.viewport.width}x${s.viewport.height}` : ""].join(","),
      )
      .join("\n") +
    "\n",
  "utf8",
);
console.log(`captured shots=${shotsTaken.length} measurements=${Object.keys(measurements).length} consoleErrors=${consoleErrors.length}`);
await browser.close();
