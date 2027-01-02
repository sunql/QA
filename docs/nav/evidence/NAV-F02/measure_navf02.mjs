/**
 * NAV-F02 · V07 催货管理 真实浏览器测量与断言（禁止 mock / page.route / 改 DOM）。
 *
 * 目标：
 *  - 五档视口（1440×900 / 1920×1080 / 1280×800 / 1024×768 / 390×844）真实登录
 *    隔离栈，记录根节点 / 工作区 / 筛选栏 / 三张表（ChaseDraft / ChaseLine /
 *    ChaseDecision）各自 clientWidth 与 scrollWidth，定位最宽子元素；
 *  - 改前断言应失败（390 复现 823 > 390），改后断言应通过；
 *  - 输出全屏 PNG + 宽度读数 JSON + 断言结果；不发送催货、不做任何写操作。
 *
 * 环境变量（口令只经环境/临时文件传入，不写盘）：
 *   NAVF02_BASE_URL      默认 http://127.0.0.1:5223
 *   NAVF02_USERNAME      默认 navf02_admin
 *   NAVF02_PASSWORD 或 NAVF02_PASSWORD_FILE（默认 /tmp/navf02_pw）
 *   NAVF02_PHASE         before | after（默认 before）
 *   NAVF02_SHA           候选短 SHA（文件名/JSON 用）
 *   NAVF02_OUT_DIR       证据目录（默认 docs/nav/evidence/NAV-F02）
 *
 * 用法：
 *   node docs/nav/evidence/NAV-F02/measure_navf02.mjs baseline [--mobile-only]
 *   node docs/nav/evidence/NAV-F02/measure_navf02.mjs scenarios
 *   node docs/nav/evidence/NAV-F02/measure_navf02.mjs empty
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(HERE, "..", "..", "..", "..");
const PLAYWRIGHT =
  process.env.NAVF02_PLAYWRIGHT ??
  path.join(REPO_ROOT, "frontend", "node_modules", "playwright-core", "index.mjs");
const { chromium } = await import(PLAYWRIGHT);

const BASE = (process.env.NAVF02_BASE_URL ?? "http://127.0.0.1:5223").replace(/\/$/, "");
const USERNAME = process.env.NAVF02_USERNAME ?? "navf02_admin";
const PASSWORD =
  process.env.NAVF02_PASSWORD ??
  fs.readFileSync(process.env.NAVF02_PASSWORD_FILE ?? "/tmp/navf02_pw", "utf8").trim();
const PHASE = process.env.NAVF02_PHASE === "after" ? "after" : "before";
const SHA = process.env.NAVF02_SHA ?? "nosha";
const OUT_DIR = path.resolve(process.env.NAVF02_OUT_DIR ?? HERE);
const SHOT_DIR = path.join(OUT_DIR, PHASE);

const VIEWPORTS = [
  { label: "1440x900", width: 1440, height: 900, mobile: false },
  { label: "1920x1080", width: 1920, height: 1080, mobile: false },
  { label: "1280x800", width: 1280, height: 800, mobile: false },
  { label: "1024x768", width: 1024, height: 768, mobile: false },
  { label: "390x844", width: 390, height: 844, mobile: true },
];

const MODE = process.argv[2] ?? "baseline";
const MOBILE_ONLY = process.argv.includes("--mobile-only");

fs.mkdirSync(SHOT_DIR, { recursive: true });

const pageErrors = [];
const consoleErrors = [];
const mutations = []; // 所有非 GET 请求（用于证明未发送催货/未写状态）
const results = {
  schema: "navf02-measure/v1",
  mode: MODE,
  phase: PHASE,
  sha: SHA,
  baseUrl: BASE,
  identity: `${USERNAME}（合成 admin，隔离测试库）`,
  startedAt: new Date().toISOString(),
  viewports: {},
  scenarios: {},
  assertions: {},
  pageErrors,
  consoleErrors,
  mutations,
};

const browser = await chromium.launch({ headless: true });

function attachListeners(page) {
  page.on("pageerror", (err) =>
    pageErrors.push({ type: "pageerror", message: String(err).slice(0, 300) }),
  );
  page.on("console", (msg) => {
    if (msg.type() === "error") {
      consoleErrors.push({ type: "console", message: msg.text().slice(0, 240) });
    }
  });
  page.on("request", (req) => {
    const method = req.method();
    if (method !== "GET" && method !== "OPTIONS" && req.url().includes("/api/")) {
      mutations.push({ method, url: req.url().replace(BASE, "") });
    }
  });
}

async function login(viewport, mobile) {
  const context = await browser.newContext({
    baseURL: BASE,
    locale: "zh-CN",
    colorScheme: "light",
    deviceScaleFactor: 1,
    viewport: { width: viewport.width, height: viewport.height },
    isMobile: mobile,
    hasTouch: mobile,
  });
  const page = await context.newPage();
  attachListeners(page);
  await page.goto("/login", { waitUntil: "domcontentloaded" });
  await page.locator('input[autocomplete="username"]').fill(USERNAME);
  await page.locator('input[autocomplete="current-password"]').fill(PASSWORD);
  await page.locator('button[type="submit"]').click();
  await page.waitForURL((u) => !u.pathname.startsWith("/login"), { timeout: 30000 });
  await waitShell(page);
  return { context, page };
}

async function waitShell(page) {
  await page
    .waitForFunction(() => !document.querySelector('[data-testid="center-loading"]'), undefined, {
      timeout: 25000,
    })
    .catch(() => undefined);
  await page.locator('[data-testid="center-workspace"]').waitFor({ state: "visible", timeout: 25000 });
  await page
    .waitForFunction(
      () => !document.querySelector(".ant-spin-spinning, .ant-skeleton-active"),
      undefined,
      { timeout: 15000 },
    )
    .catch(() => undefined);
  await page.evaluate(async () => {
    if (document.fonts && document.fonts.ready) await document.fonts.ready;
  });
  await page.waitForTimeout(500);
}

async function gotoChase(page) {
  await page.goto("/procurement/chase", { waitUntil: "domcontentloaded" });
  await waitShell(page);
  const heading = page.getByRole("heading", { level: 1, name: "催货管理" });
  await heading.waitFor({ state: "visible", timeout: 15000 });
  // 等待列表行渲染（或空态）
  await page
    .waitForFunction(
      () =>
        document.querySelectorAll("[data-testid='center-workspace-scroll'] tbody tr").length > 0 ||
        document.querySelector(".ant-empty") !== null,
      undefined,
      { timeout: 15000 },
    )
    .catch(() => undefined);
  await page.waitForTimeout(300);
}

async function shoot(page, name) {
  const file = `${name}.png`;
  await page.screenshot({ path: path.join(SHOT_DIR, file) });
  return path.relative(REPO_ROOT, path.join(SHOT_DIR, file));
}

/** 页内测量：根 / 外壳 / 工作区 / 页面根 / 页头 / 筛选栏 / 列表表 / 最宽子元素。 */
async function measureList(page) {
  return page.evaluate(() => {
    const round = (v) => Math.round(v * 10) / 10;
    const info = (el) => {
      if (!el) return null;
      const r = el.getBoundingClientRect();
      const s = getComputedStyle(el);
      return {
        tag: el.tagName.toLowerCase(),
        className: typeof el.className === "string" ? el.className.slice(0, 120) : "",
        clientWidth: el.clientWidth,
        scrollWidth: el.scrollWidth,
        offsetWidth: el.offsetWidth,
        rect: { x: round(r.x), y: round(r.y), width: round(r.width), height: round(r.height), right: round(r.right) },
        overflowX: s.overflowX,
      };
    };
    const tableInfo = (wrapper, label) => {
      if (!wrapper) return null;
      const content =
        wrapper.querySelector(".ant-table-content") ??
        wrapper.querySelector(".ant-table-body") ??
        wrapper.querySelector(".ant-table");
      const table = wrapper.querySelector("table");
      const headers = Array.from(wrapper.querySelectorAll("thead th")).map((th) =>
        (th.textContent ?? "").trim(),
      );
      const rowCount = wrapper.querySelectorAll("tbody tr.ant-table-row").length;
      const empty = Boolean(wrapper.querySelector(".ant-table-placeholder .ant-empty, .ant-empty"));
      let reach = null;
      if (content && table) {
        const contentEl = content;
        const saved = contentEl.scrollLeft;
        contentEl.scrollLeft = contentEl.scrollWidth;
        const scrolledTo = contentEl.scrollLeft;
        const cr = contentEl.getBoundingClientRect();
        const lastHeader = wrapper.querySelector("thead th:last-child");
        const lastCell = wrapper.querySelector("tbody tr.ant-table-row:last-child td:last-child");
        const visible = (el) => {
          if (!el) return null;
          const r = el.getBoundingClientRect();
          return r.right <= cr.right + 1 && r.left >= cr.left - 1;
        };
        reach = {
          maxScrollLeft: contentEl.scrollWidth - contentEl.clientWidth,
          scrolledTo: round(scrolledTo),
          canScroll: contentEl.scrollWidth > contentEl.clientWidth + 1,
          lastHeaderVisibleAfterScroll: visible(lastHeader),
          lastCellVisibleAfterScroll: visible(lastCell),
          lastHeaderText: lastHeader ? (lastHeader.textContent ?? "").trim() : null,
        };
        contentEl.scrollLeft = saved;
      }
      return {
        label,
        wrapper: info(wrapper),
        content: info(content),
        table: info(table),
        headers,
        rowCount,
        empty,
        reach,
      };
    };

    const shell = document.querySelector('[data-testid="center-workspace"]');
    const ws = document.querySelector('[data-testid="center-workspace-scroll"]');
    const wsRect = ws ? ws.getBoundingClientRect() : null;
    const pageRoot = ws ? ws.firstElementChild : null;
    const header = document.querySelector('[data-testid="page-header"]');
    const toolbar = header ? header.querySelector('[data-slot="toolbar"]') : null;
    const headerActions = header ? header.querySelector('[data-slot="actions"]') : null;
    const filterControls = ws
      ? ws.querySelectorAll(".ant-form input, .ant-form .ant-select, input[type='search'], .ant-select")
      : [];
    const pageRootTables = ws
      ? Array.from(ws.querySelectorAll(".ant-table-wrapper")).filter((w) => w.closest(".ant-modal") === null)
      : [];
    const listTables = pageRootTables.map((w, i) => tableInfo(w, i === 0 ? "ChaseDraft" : `Table${i}`));

    // 最宽子元素定位：越界 / 自身横向溢出 / 视觉宽度最大
    const widest = [];
    let maxWidthChild = null;
    if (ws && wsRect) {
      for (const el of ws.querySelectorAll("*")) {
        if (el === ws) continue;
        const r = el.getBoundingClientRect();
        const sw = el.scrollWidth;
        const cw = el.clientWidth;
        const overRight = round(r.right - wsRect.right);
        const overScroll = sw - cw;
        if (overRight > 2 || overScroll > 2) {
          widest.push({
            tag: el.tagName.toLowerCase(),
            className: typeof el.className === "string" ? el.className.slice(0, 100) : "",
            scrollWidth: sw,
            clientWidth: cw,
            rectWidth: round(r.width),
            overRight,
            overScroll,
            snippet: (el.textContent ?? "").trim().slice(0, 40),
          });
        }
        if (!maxWidthChild || r.width > maxWidthChild.rectWidth) {
          maxWidthChild = {
            tag: el.tagName.toLowerCase(),
            className: typeof el.className === "string" ? el.className.slice(0, 100) : "",
            scrollWidth: sw,
            clientWidth: cw,
            rectWidth: round(r.width),
            snippet: (el.textContent ?? "").trim().slice(0, 40),
          };
        }
      }
    }
    widest.sort((a, b) => Math.max(b.overRight, b.overScroll) - Math.max(a.overRight, a.overScroll));

    return {
      url: location.pathname + location.search,
      title: document.title,
      h1: (document.querySelector("h1")?.textContent ?? "").trim(),
      doc: {
        innerWidth: window.innerWidth,
        innerHeight: window.innerHeight,
        documentElement: info(document.documentElement),
        body: info(document.body),
      },
      shellRoot: info(shell),
      workspace: info(ws),
      pageRoot: info(pageRoot),
      pageHeader: info(header),
      headerActions: info(headerActions),
      filterBar: {
        present: Boolean(toolbar || filterControls.length > 0),
        toolbar: info(toolbar),
        controlCount: filterControls.length,
        note: toolbar || filterControls.length > 0 ? null : "页面无筛选栏（无 toolbar 插槽 / 无输入或下拉筛选控件）",
      },
      tables: {
        ChaseDraft: listTables[0] ?? null,
        allListTables: listTables,
      },
      widestChildren: widest.slice(0, 12),
      widestChildOverall: maxWidthChild,
      tableCountInWorkspace: pageRootTables.length,
      tableRowCount: document.querySelectorAll("[data-testid='center-workspace-scroll'] tbody tr.ant-table-row").length,
      pagination: info(document.querySelector("[data-testid='center-workspace-scroll'] .ant-pagination")),
      mobileNavOpen: (() => {
        const nav = document.querySelector('[data-testid="center-mobile-nav"]');
        if (!nav) return false;
        const r = nav.getBoundingClientRect();
        return r.width > 0 && r.height > 0 && r.right > 0 && r.left < window.innerWidth;
      })(),
    };
  });
}

/** 页内测量：详情/意见弹层 + 弹层内两表（ChaseLine / ChaseDecision）。 */
async function measureModal(page) {
  return page.evaluate(() => {
    const round = (v) => Math.round(v * 10) / 10;
    const info = (el) => {
      if (!el) return null;
      const r = el.getBoundingClientRect();
      const s = getComputedStyle(el);
      return {
        tag: el.tagName.toLowerCase(),
        className: typeof el.className === "string" ? el.className.slice(0, 120) : "",
        clientWidth: el.clientWidth,
        scrollWidth: el.scrollWidth,
        offsetWidth: el.offsetWidth,
        rect: { x: round(r.x), y: round(r.y), width: round(r.width), height: round(r.height), right: round(r.right) },
        overflowX: s.overflowX,
        overflowY: s.overflowY,
      };
    };
    const tableInfo = (wrapper, label) => {
      if (!wrapper) return null;
      const content =
        wrapper.querySelector(".ant-table-content") ??
        wrapper.querySelector(".ant-table-body") ??
        wrapper.querySelector(".ant-table");
      const table = wrapper.querySelector("table");
      const headers = Array.from(wrapper.querySelectorAll("thead th")).map((th) =>
        (th.textContent ?? "").trim(),
      );
      const rowCount = wrapper.querySelectorAll("tbody tr.ant-table-row").length;
      const empty = Boolean(wrapper.querySelector(".ant-table-placeholder .ant-empty, .ant-empty"));
      let reach = null;
      if (content && table) {
        const contentEl = content;
        const saved = contentEl.scrollLeft;
        contentEl.scrollLeft = contentEl.scrollWidth;
        const scrolledTo = contentEl.scrollLeft;
        const cr = contentEl.getBoundingClientRect();
        const lastHeader = wrapper.querySelector("thead th:last-child");
        const lastCell = wrapper.querySelector("tbody tr.ant-table-row:last-child td:last-child");
        const visible = (el) => {
          if (!el) return null;
          const r = el.getBoundingClientRect();
          return r.right <= cr.right + 1 && r.left >= cr.left - 1;
        };
        reach = {
          maxScrollLeft: contentEl.scrollWidth - contentEl.clientWidth,
          scrolledTo: round(scrolledTo),
          canScroll: contentEl.scrollWidth > contentEl.clientWidth + 1,
          lastHeaderVisibleAfterScroll: visible(lastHeader),
          lastCellVisibleAfterScroll: visible(lastCell),
          lastHeaderText: lastHeader ? (lastHeader.textContent ?? "").trim() : null,
        };
        contentEl.scrollLeft = saved;
      }
      return {
        label,
        wrapper: info(wrapper),
        content: info(content),
        table: info(table),
        headers,
        rowCount,
        empty,
        reach,
      };
    };

    const visibleModals = Array.from(document.querySelectorAll(".ant-modal")).filter((m) => {
      const r = m.getBoundingClientRect();
      return r.width > 0 && r.height > 0;
    });
    // 弹层可叠加（详情弹层 → 意见弹层）⇒ 取最上层（DOM 最后且可见）
    const modal = visibleModals.at(-1);
    if (!modal) return { present: false };

    const modalContent = modal.querySelector(".ant-modal-content");
    const modalBody = modal.querySelector(".ant-modal-body");
    const modalFooter = modal.querySelector(".ant-modal-footer");
    const desc = modal.querySelector(".ant-descriptions");
    const tables = Array.from(modal.querySelectorAll(".ant-table-wrapper")).map((w, i) =>
      tableInfo(w, i === 0 ? "ChaseLine" : i === 1 ? "ChaseDecision" : `ModalTable${i}`),
    );
    const bodyRect = modalBody ? modalBody.getBoundingClientRect() : null;
    const widest = [];
    if (modalBody && bodyRect) {
      for (const el of modalBody.querySelectorAll("*")) {
        const r = el.getBoundingClientRect();
        const over = round(r.right - bodyRect.right);
        if (over > 2) {
          widest.push({
            tag: el.tagName.toLowerCase(),
            className: typeof el.className === "string" ? el.className.slice(0, 100) : "",
            scrollWidth: el.scrollWidth,
            clientWidth: el.clientWidth,
            rectWidth: round(r.width),
            overRight: over,
            snippet: (el.textContent ?? "").trim().slice(0, 40),
          });
        }
      }
    }
    widest.sort((a, b) => b.overRight - a.overRight);
    return {
      present: true,
      title: (modal.querySelector(".ant-modal-title")?.textContent ?? "").trim(),
      innerWidth: window.innerWidth,
      docScrollWidth: document.documentElement.scrollWidth,
      modal: info(modal),
      modalContent: info(modalContent),
      modalBody: info(modalBody),
      modalFooter: info(modalFooter),
      descriptions: info(desc),
      tables: {
        ChaseLine: tables[0] ?? null,
        ChaseDecision: tables[1] ?? null,
        all: tables,
      },
      widestChildren: widest.slice(0, 10),
      textSample: (modal.textContent ?? "").replace(/\s+/g, " ").trim().slice(0, 400),
    };
  });
}

function checkTable(name, table, issues) {
  if (!table) {
    issues.push(`${name}: 未找到表格`);
    return;
  }
  const c = table.content;
  const t = table.table;
  if (!c || !t) return;
  const overflowX = c.overflowX;
  const scrollable = overflowX === "auto" || overflowX === "scroll";
  const contentOverflows = c.scrollWidth > c.clientWidth + 1;
  if (contentOverflows && !scrollable) {
    issues.push(
      `${name}: 表格内容溢出容器（content.scrollWidth=${c.scrollWidth} > clientWidth=${c.clientWidth}）但容器不可横向滚动（overflow-x=${overflowX}）`,
    );
  }
  if (table.reach?.canScroll) {
    if (!scrollable) {
      issues.push(`${name}: 可滚动判定与 overflow-x=${overflowX} 矛盾`);
    }
    if (table.reach.lastHeaderVisibleAfterScroll === false) {
      issues.push(`${name}: 横向滚至最右后末列表头不可见`);
    }
    if (table.rowCount > 0 && table.reach.lastCellVisibleAfterScroll === false) {
      issues.push(`${name}: 横向滚至最右后末列单元格不可见`);
    }
  }
}

/** 验收断言：根 scrollWidth ≤ innerWidth；工作区无额外横滚；仅表内可横移至末列。 */
function checkViewport(label, m, modal) {
  const issues = [];
  if (m.doc.documentElement.scrollWidth > m.doc.innerWidth + 1) {
    issues.push(
      `根横向溢出：documentElement.scrollWidth=${m.doc.documentElement.scrollWidth} > innerWidth=${m.doc.innerWidth}`,
    );
  }
  if (m.shellRoot && m.shellRoot.scrollWidth > m.shellRoot.clientWidth + 1) {
    issues.push(
      `外壳溢出：center-workspace scrollWidth=${m.shellRoot.scrollWidth} > clientWidth=${m.shellRoot.clientWidth}`,
    );
  }
  if (m.workspace && m.workspace.scrollWidth > m.workspace.clientWidth + 1) {
    issues.push(
      `工作区横向溢出：center-workspace-scroll scrollWidth=${m.workspace.scrollWidth} > clientWidth=${m.workspace.clientWidth}`,
    );
  }
  checkTable("ChaseDraft", m.tables.ChaseDraft, issues);
  if (modal?.present) {
    if (modal.modal.rect.right > modal.innerWidth + 1 || modal.modal.rect.x < -1) {
      issues.push(
        `详情弹层超出视口：modal rect x=${modal.modal.rect.x} right=${modal.modal.rect.right} innerWidth=${modal.innerWidth}`,
      );
    }
    if (modal.modalContent.scrollWidth > modal.modalContent.clientWidth + 1) {
      issues.push(
        `详情弹层内容横向溢出：modalContent scrollWidth=${modal.modalContent.scrollWidth} > clientWidth=${modal.modalContent.clientWidth}`,
      );
    }
    if (modal.modalBody.scrollWidth > modal.modalBody.clientWidth + 1) {
      issues.push(
        `详情弹层 body 横向溢出：modalBody scrollWidth=${modal.modalBody.scrollWidth} > clientWidth=${modal.modalBody.clientWidth}`,
      );
    }
    checkTable("ChaseLine", modal.tables.ChaseLine, issues);
    checkTable("ChaseDecision", modal.tables.ChaseDecision, issues);
  }
  return { ok: issues.length === 0, issues };
}

async function openDetailByChaseNo(page, chaseNo) {
  const targetNo = chaseNo ?? null;
  let row;
  if (targetNo) {
    row = page.locator("tbody tr.ant-table-row", { hasText: targetNo }).first();
  } else {
    // 取第一行有「详情」链接的行
    row = page.locator("tbody tr.ant-table-row").first();
  }
  // 窄屏：先横向把操作列滚进可视区再点「详情」（表格若内部可滚）
  await page.evaluate(() => {
    const contents = Array.from(
      document.querySelectorAll("[data-testid='center-workspace-scroll'] .ant-table-content"),
    );
    for (const c of contents) c.scrollLeft = c.scrollWidth;
  });
  await row.locator("text=详情").first().click();
  const modal = page.locator(".ant-modal").first();
  await modal.waitFor({ state: "visible", timeout: 10000 });
  await page.waitForFunction(
    () => !document.querySelector(".ant-modal .ant-spin-spinning"),
    undefined,
    { timeout: 10000 },
  );
  await page.waitForTimeout(300);
}

async function closeModal(page) {
  const closeBtn = page.locator(".ant-modal:visible .ant-modal-close").first();
  if (await closeBtn.count()) {
    await closeBtn.click();
  } else {
    await page.keyboard.press("Escape");
  }
  await page.waitForTimeout(400);
}

async function runBaseline() {
  const viewports = MOBILE_ONLY ? VIEWPORTS.filter((v) => v.mobile) : VIEWPORTS;
  for (const vp of viewports) {
    const { context, page } = await login(vp, vp.mobile);
    try {
      await gotoChase(page);
      const m = await measureList(page);
      const shot = await shoot(
        page,
        `V07_procurement_chase_${vp.label}_${PHASE}_${SHA}`,
      );
      const entry = { viewport: vp.label, screenshot: shot, list: m };
      // 详情弹层（含 ChaseLine / ChaseDecision）：五档都测，验证弹层内三表
      const firstChaseNo = (await page
        .locator("tbody tr.ant-table-row td")
        .first()
        .textContent()
        .catch(() => null)) ?? null;
      let modal = { present: false };
      let modalShot = null;
      try {
        await openDetailByChaseNo(page, firstChaseNo?.trim());
        modal = await measureModal(page);
        modalShot = await shoot(
          page,
          `V07_detail_${vp.label}_${PHASE}_${SHA}`,
        );
        // 弹层内表格横向滚至最右后的截图（仅 390）
        if (vp.mobile && modal.present) {
          await page.evaluate(() => {
            const modalEl = document.querySelector(".ant-modal");
            if (!modalEl) return;
            for (const c of modalEl.querySelectorAll(".ant-table-content")) {
              c.scrollLeft = c.scrollWidth;
            }
          });
          await page.waitForTimeout(150);
          await shoot(page, `V07_detail_tables_right_${vp.label}_${PHASE}_${SHA}`);
        }
        await closeModal(page);
        await page.waitForTimeout(300);
        // 复位列表表横向滚动，保证后续截图（菜单/列表）为初始位置
        await page.evaluate(() => {
          for (const c of document.querySelectorAll(
            "[data-testid='center-workspace-scroll'] .ant-table-content",
          )) {
            c.scrollLeft = 0;
          }
        });
      } catch (err) {
        entry.modalError = err instanceof Error ? err.message : String(err);
      }
      entry.modal = modal;
      entry.modalScreenshot = modalShot;

      // 390：菜单打开 + 关闭
      if (vp.mobile) {
        const menuBtn = page.locator('[data-testid="center-menu-button"]');
        if (await menuBtn.count()) {
          await menuBtn.first().click();
          await page
            .locator('[data-testid="center-mobile-nav"]')
            .waitFor({ state: "visible", timeout: 8000 })
            .catch(() => undefined);
          await page.waitForTimeout(250);
          const menuOpen = await measureList(page);
          const menuShot = await shoot(
            page,
            `V07_procurement_chase_${vp.label}_menu_open_${PHASE}_${SHA}`,
          );
          await page.keyboard.press("Escape");
          await page
            .waitForFunction(
              () => {
                const nav = document.querySelector('[data-testid="center-mobile-nav"]');
                if (!nav) return true;
                const r = nav.getBoundingClientRect();
                return !(r.width > 0 && r.height > 0 && r.right > 0 && r.left < window.innerWidth);
              },
              undefined,
              { timeout: 6000 },
            )
            .catch(() => undefined);
          await page.waitForTimeout(350);
          const menuClosed = await measureList(page);
          const closedShot = await shoot(
            page,
            `V07_procurement_chase_${vp.label}_menu_closed_${PHASE}_${SHA}`,
          );
          entry.menu = {
            open: menuOpen,
            closed: menuClosed,
            openScreenshot: menuShot,
            closedScreenshot: closedShot,
            openAssertion: checkViewport(`${vp.label} (menu open)`, menuOpen, null),
            closedAssertion: checkViewport(`${vp.label} (menu closed)`, menuClosed, null),
            toggled: menuOpen.mobileNavOpen === true && menuClosed.mobileNavOpen === false,
          };
        }
      }

      // 390：列表表滚到最右后的截图
      if (vp.mobile) {
        await page.evaluate(() => {
          for (const c of document.querySelectorAll(
            "[data-testid='center-workspace-scroll'] .ant-table-content",
          )) {
            c.scrollLeft = c.scrollWidth;
          }
        });
        await page.waitForTimeout(150);
        await shoot(page, `V07_procurement_chase_${vp.label}_table_right_${PHASE}_${SHA}`);
        // 复位滚动
        await page.evaluate(() => {
          for (const c of document.querySelectorAll(
            "[data-testid='center-workspace-scroll'] .ant-table-content",
          )) {
            c.scrollLeft = 0;
          }
        });
      }

      entry.assertion = checkViewport(vp.label, m, modal);
      if (entry.menu) {
        entry.allOk =
          entry.assertion.ok && entry.menu.openAssertion.ok && entry.menu.closedAssertion.ok && entry.menu.toggled;
      } else {
        entry.allOk = entry.assertion.ok;
      }
      results.viewports[vp.label] = entry;
    } finally {
      await context.close();
    }
  }

  const failures = [];
  for (const [vp, entry] of Object.entries(results.viewports)) {
    if (!entry.allOk) {
      failures.push({ viewport: vp, issues: entry.assertion.issues });
      if (entry.menu) {
        if (!entry.menu.openAssertion.ok)
          failures.push({ viewport: `${vp} menu open`, issues: entry.menu.openAssertion.issues });
        if (!entry.menu.closedAssertion.ok)
          failures.push({ viewport: `${vp} menu closed`, issues: entry.menu.closedAssertion.issues });
        if (!entry.menu.toggled) failures.push({ viewport: `${vp} menu`, issues: ["菜单打开/关闭状态未切换"] });
      }
    }
  }
  results.assertions = { ok: failures.length === 0, failures };
}

function checkScenario(pageLabel, m, issues) {
  if (m.doc.documentElement.scrollWidth > m.doc.innerWidth + 1) {
    issues.push(`${pageLabel}: 根横向溢出 ${m.doc.documentElement.scrollWidth} > ${m.doc.innerWidth}`);
  }
  if (m.workspace.scrollWidth > m.workspace.clientWidth + 1) {
    issues.push(
      `${pageLabel}: 工作区横向溢出 ${m.workspace.scrollWidth} > ${m.workspace.clientWidth}`,
    );
  }
  if (m.tables.ChaseDraft) checkTable(`${pageLabel}/ChaseDraft`, m.tables.ChaseDraft, issues);
}

async function runScenarios() {
  const vp = { label: "390x844", width: 390, height: 844, mobile: true };
  const { context, page } = await login(vp, true);
  const issues = [];
  try {
    await gotoChase(page);
    const listM = await measureList(page);
    results.scenarios.list = {
      screenshot: await shoot(page, `s01_list_390x844_${PHASE}_${SHA}`),
      measurement: listM,
      rowCount: listM.tableRowCount,
      paginationPresent: Boolean(listM.pagination),
    };
    checkScenario("有明细列表", listM, issues);

    // 分页（合成 25 行 ⇒ 2 页）
    const pagination = page.locator("[data-testid='center-workspace-scroll'] .ant-pagination");
    if (await pagination.count()) {
      const pageItems = pagination.locator(".ant-pagination-item");
      const page2 = pagination.locator(".ant-pagination-item-2");
      const canPage = (await page2.count()) > 0;
      if (canPage) {
        await page2.click({ force: true }).catch(async () => {
          await page2.dispatchEvent("click");
        });
        await page.waitForTimeout(400);
        const active = await pagination
          .locator(".ant-pagination-item-active")
          .textContent()
          .catch(() => null);
        results.scenarios.pagination = {
          pageItems: await pageItems.count(),
          page2Active: (active ?? "").trim() === "2",
          screenshot: await shoot(page, `s02_pagination_page2_390x844_${PHASE}_${SHA}`),
          measurement: await measureList(page),
        };
        await pagination.locator(".ant-pagination-item-1").click({ force: true }).catch(async () => {
          await pagination.locator(".ant-pagination-item-1").dispatchEvent("click");
        });
        await page.waitForTimeout(400);
        if (!results.scenarios.pagination.page2Active) issues.push("分页：点击第 2 页未切换");
      } else {
        results.scenarios.pagination = { pageItems: await pageItems.count(), page2Active: false, note: "未渲染第 2 页" };
        issues.push("分页：合成数据应超过 1 页但未出现第 2 页");
      }
    } else {
      results.scenarios.pagination = { present: false };
      issues.push("分页：未找到分页控件");
    }

    // 列表表横向滚至末列 + 操作按钮触达（Excel/Word/详情）
    const tableReach = await page.evaluate(() => {
      const c = document.querySelector("[data-testid='center-workspace-scroll'] .ant-table-content");
      if (!c) return null;
      c.scrollLeft = c.scrollWidth;
      const cr = c.getBoundingClientRect();
      const firstRow = c.closest(".ant-table-wrapper")?.querySelector("tbody tr.ant-table-row");
      const buttons = firstRow ? Array.from(firstRow.querySelectorAll("button, a")) : [];
      const hits = buttons.map((el) => {
        const r = el.getBoundingClientRect();
        const cx = r.x + r.width / 2;
        const cy = r.y + r.height / 2;
        const top = document.elementFromPoint(cx, cy);
        return {
          text: (el.textContent ?? "").trim(),
          visibleInContent: r.left >= cr.left - 1 && r.right <= cr.right + 1,
          hitSelf: Boolean(top && (top === el || el.contains(top))),
          rect: { x: Math.round(r.x), y: Math.round(r.y), width: Math.round(r.width), height: Math.round(r.height) },
        };
      });
      return { scrollLeft: c.scrollLeft, maxScrollLeft: c.scrollWidth - c.clientWidth, hits };
    });
    results.scenarios.tableReachability = {
      measurement: tableReach,
      screenshot: await shoot(page, `s03_list_table_right_buttons_390x844_${PHASE}_${SHA}`),
    };
    if (!tableReach) issues.push("按钮触达：未找到列表表滚动容器");
    else {
      for (const h of tableReach.hits) {
        if (!h.hitSelf || !h.visibleInContent) {
          issues.push(`按钮触达失败：${h.text} hitSelf=${h.hitSelf} visible=${h.visibleInContent}`);
        }
      }
      const labels = tableReach.hits.map((h) => h.text);
      if (!labels.some((l) => l.includes("Excel")) || !labels.some((l) => l.includes("Word")))
        issues.push(`按钮触达：未同时找到 Excel/Word 按钮（${labels.join(",")}）`);
      if (!labels.some((l) => l.includes("详情"))) issues.push("按钮触达：未找到详情链接");
    }

    // 导出（点合成有明细单 202701020003 的 Excel；等待下载，不发送催货）
    try {
      const exportRow = page
        .locator("[data-testid='center-workspace-scroll'] tbody tr.ant-table-row", {
          hasText: "202701020003",
        })
        .first();
      const excelBtn = exportRow.getByRole("button", { name: "Excel" });
      const downloadPromise = page.waitForEvent("download", { timeout: 12000 }).catch(() => null);
      await excelBtn.click();
      const download = await downloadPromise;
      results.scenarios.exportExcel = {
        downloaded: Boolean(download),
        suggestedFilename: download ? download.suggestedFilename() : null,
        screenshot: await shoot(page, `s04_export_390x844_${PHASE}_${SHA}`),
      };
      if (!download) issues.push("导出：点击 Excel 未触发下载");
    } catch (err) {
      results.scenarios.exportExcel = { error: err instanceof Error ? err.message : String(err) };
      issues.push(`导出：Excel 点击失败 ${err instanceof Error ? err.message : String(err)}`);
    }
    await page.waitForTimeout(500);

    // 详情（有明细 + 决策时间线）：合成 READY_TO_SEND 单 202701020003（2 行 + 2 决策）
    await gotoChase(page);
    await openDetailByChaseNo(page, "202701020003");
    const modalWithLines = await measureModal(page);
    results.scenarios.detailWithLines = {
      screenshot: await shoot(page, `s05_detail_lines_decisions_390x844_${PHASE}_${SHA}`),
      measurement: modalWithLines,
    };
    if (!modalWithLines.present) issues.push("详情（有明细+决策）：弹层未打开");
    else {
      const check = checkViewport("详情(有明细)", await measureList(page), modalWithLines);
      // 列表被弹层遮罩时仍校验弹层自身
      for (const msg of check.issues.filter((x) => x.includes("弹层") || x.includes("ChaseLine") || x.includes("ChaseDecision"))) {
        issues.push(msg);
      }
      if ((modalWithLines.tables.ChaseLine?.rowCount ?? 0) < 1) issues.push("详情（有明细）：ChaseLine 表无行");
      if ((modalWithLines.tables.ChaseDecision?.rowCount ?? 0) < 1)
        issues.push("详情（有明细+决策）：ChaseDecision 表无行");
    }
    // 弹层内两表滚至最右
    await page.evaluate(() => {
      const modalEl = document.querySelector(".ant-modal");
      if (!modalEl) return;
      for (const c of modalEl.querySelectorAll(".ant-table-content")) c.scrollLeft = c.scrollWidth;
    });
    await page.waitForTimeout(150);
    results.scenarios.detailTablesRightShot = await shoot(
      page,
      `s05b_detail_tables_right_390x844_${PHASE}_${SHA}`,
    );
    await closeModal(page);

    // 无明细（合成 0 行草稿 NAVF02000001）+ 空态表
    await gotoChase(page);
    await openDetailByChaseNo(page, "202701020001");
    const modalNoLines = await measureModal(page);
    results.scenarios.detailNoLines = {
      screenshot: await shoot(page, `s06_detail_no_lines_390x844_${PHASE}_${SHA}`),
      measurement: modalNoLines,
    };
    if (!modalNoLines.present) issues.push("详情（无明细）：弹层未打开（合成草稿 202701020001 未找到？）");
    else {
      if (!modalNoLines.tables.ChaseLine?.empty) issues.push("详情（无明细）：ChaseLine 未显示空态");
      const check = checkViewport("详情(无明细)", await measureList(page), modalNoLines);
      for (const msg of check.issues.filter((x) => x.includes("弹层") || x.includes("ChaseLine") || x.includes("ChaseDecision"))) {
        issues.push(msg);
      }
    }
    await closeModal(page);

    // 长供应商（合成 202701020002）
    await gotoChase(page);
    const longRow = page.locator("tbody tr.ant-table-row", { hasText: "202701020002" }).first();
    results.scenarios.longSupplier = {
      rowVisible: (await longRow.count()) > 0,
    };
    if ((await longRow.count()) === 0) issues.push("长供应商：合成行 202701020002 未出现");
    else {
      // 列表表滚至最右，让长供应商列可见后截图
      await page.evaluate(() => {
        for (const c of document.querySelectorAll(
          "[data-testid='center-workspace-scroll'] .ant-table-content",
        )) {
          c.scrollLeft = 400;
        }
      });
      await page.waitForTimeout(150);
      await longRow.scrollIntoViewIfNeeded().catch(() => undefined);
      await page.waitForTimeout(200);
      results.scenarios.longSupplier.screenshot = await shoot(
        page,
        `s07_long_supplier_list_390x844_${PHASE}_${SHA}`,
      );
      await openDetailByChaseNo(page, "202701020002");
      const modalLong = await measureModal(page);
      results.scenarios.longSupplier.detail = {
        screenshot: await shoot(page, `s07b_long_supplier_detail_390x844_${PHASE}_${SHA}`),
        measurement: modalLong,
      };
      if (!modalLong.present) issues.push("长供应商：详情弹层未打开");
      else {
        if (!(modalLong.textSample ?? "").includes("浙江台州超长名称")) {
          issues.push("长供应商：详情未显示合成长供应商名称");
        }
        const check = checkViewport("详情(长供应商)", await measureList(page), modalLong);
        for (const msg of check.issues.filter((x) => x.includes("弹层") || x.includes("ChaseLine") || x.includes("ChaseDecision"))) {
          issues.push(msg);
        }
      }
      await closeModal(page);
    }

    // 决策弹层（意见弹窗）：READY_TO_SEND 合成单 → 点「取 消」打开意见弹层，不提交
    await gotoChase(page);
    await openDetailByChaseNo(page, "202701020003");
    const readyModal = await measureModal(page);
    const cancelAction = page
      .locator(".ant-modal-footer")
      .getByRole("button", { name: /取\s*消/ })
      .first();
    const hasSendButton = (await page.locator(".ant-modal-footer").getByRole("button", { name: /发送催货/ }).count()) > 0;
    results.scenarios.decisionModal = {
      readyDetailScreenshot: await shoot(
        page,
        `s08_ready_detail_390x844_${PHASE}_${SHA}`,
      ),
      readyMeasurement: readyModal,
      sendButtonPresentButNotClicked: hasSendButton,
    };
    if (!hasSendButton) issues.push("决策弹层：READY_TO_SEND 详情未显示「发送催货」按钮（状态合成失败？）");
    if ((await cancelAction.count()) === 0) {
      issues.push("决策弹层：READY_TO_SEND 详情无「取 消」按钮");
    } else {
      await cancelAction.click();
      const noteModalLocator = page.locator(".ant-modal").last();
      await page.waitForFunction(
        () => document.querySelectorAll(".ant-modal").length >= 2,
        undefined,
        { timeout: 8000 },
      );
      await page.waitForTimeout(400);
      const noteModal = await measureModal(page);
      results.scenarios.decisionModal.noteModal = {
        screenshot: await shoot(page, `s09_note_modal_390x844_${PHASE}_${SHA}`),
        measurement: noteModal,
      };
      if (!noteModal.present) issues.push("决策弹层：意见弹层未打开");
      else {
        if (noteModal.title !== "取消") {
          issues.push(`决策弹层：意见弹层标题应为「取消」，实际「${noteModal.title}」`);
        }
        if (noteModal.modal.rect.right > noteModal.innerWidth + 1 || noteModal.modal.rect.x < -1) {
          issues.push(
            `决策弹层：意见弹层超出视口 x=${noteModal.modal.rect.x} right=${noteModal.modal.rect.right}`,
          );
        }
        if (noteModal.modalBody.scrollWidth > noteModal.modalBody.clientWidth + 1) {
          issues.push(
            `决策弹层：意见弹层正文横向溢出 ${noteModal.modalBody.scrollWidth} > ${noteModal.modalBody.clientWidth}`,
          );
        }
        if (!(noteModal.textSample ?? "").includes("意见")) {
          issues.push("决策弹层：意见弹层未渲染「意见」输入项");
        }
      }
      // 关闭意见弹层（点弹层右下「取 消」，不提交）
      const visibleNoteModal = page.locator(".ant-modal:visible").last();
      const closeNote = visibleNoteModal
        .locator(".ant-modal-footer .ant-btn")
        .filter({ hasText: /取\s*消/ })
        .first();
      if (await closeNote.count()) {
        await closeNote.click();
      } else {
        await page.keyboard.press("Escape");
      }
      await page.waitForTimeout(500);
      // 关闭详情弹层
      await closeModal(page);
    }

    // 菜单打开 / 关闭
    const menuBtn = page.locator('[data-testid="center-menu-button"]');
    if (await menuBtn.count()) {
      await menuBtn.first().click();
      await page
        .locator('[data-testid="center-mobile-nav"]')
        .waitFor({ state: "visible", timeout: 8000 });
      await page.waitForTimeout(250);
      const openM = await measureList(page);
      const openShot = await shoot(page, `s10_menu_open_390x844_${PHASE}_${SHA}`);
      await page.keyboard.press("Escape");
      await page.waitForTimeout(350);
      const closedM = await measureList(page);
      const closedShot = await shoot(page, `s10b_menu_closed_390x844_${PHASE}_${SHA}`);
      results.scenarios.menu = {
        openMeasurement: openM,
        closedMeasurement: closedM,
        openScreenshot: openShot,
        closedScreenshot: closedShot,
      };
      if (!openM.mobileNavOpen) issues.push("菜单：点击未打开移动抽屉");
      if (closedM.mobileNavOpen) issues.push("菜单：Esc 后移动抽屉未关闭");
      checkScenario("菜单打开", openM, issues);
      checkScenario("菜单关闭", closedM, issues);
    } else {
      issues.push("菜单：未找到 center-menu-button");
    }

    // 不实际发送催货：断言全程无任何催货写接口（仅登录 POST 允许）
    const chaseMutations = mutations.filter((m) => m.url.includes("/procurement/chase"));
    if (chaseMutations.length > 0) {
      issues.push(
        `检测到催货写接口调用（应仅只读验证、不发送催货）：${chaseMutations.map((m) => `${m.method} ${m.url}`).join(", ")}`,
      );
    }

    results.assertions = { ok: issues.length === 0, issues };
  } finally {
    await context.close();
  }
}

async function runEmpty() {
  const vp = { label: "390x844", width: 390, height: 844, mobile: true };
  const { context, page } = await login(vp, true);
  const issues = [];
  try {
    await gotoChase(page);
    const m = await measureList(page);
    results.scenarios.emptyList = {
      screenshot: await shoot(page, `s11_empty_list_390x844_${PHASE}_${SHA}`),
      measurement: m,
      emptyText: await page
        .locator(".ant-table-placeholder")
        .textContent()
        .catch(() => null),
      rowCount: m.tableRowCount,
    };
    if (m.tableRowCount !== 0) issues.push(`空态：列表仍有 ${m.tableRowCount} 行（期望 0）`);
    checkScenario("空态列表", m, issues);
    results.assertions = { ok: issues.length === 0, issues };
  } finally {
    await context.close();
  }
}

if (MODE === "baseline") await runBaseline();
else if (MODE === "scenarios") await runScenarios();
else if (MODE === "empty") await runEmpty();
else throw new Error(`未知模式: ${MODE}`);

await browser.close();
results.finishedAt = new Date().toISOString();
const outFile = path.join(OUT_DIR, `${MODE}_${PHASE}_${SHA}.json`);
fs.writeFileSync(outFile, `${JSON.stringify(results, null, 2)}\n`, "utf8");
console.log(
  JSON.stringify(
    {
      mode: MODE,
      phase: PHASE,
      outFile: path.relative(REPO_ROOT, outFile),
      assertionsOk: results.assertions.ok,
      failureCount: results.assertions.failures?.length ?? results.assertions.issues?.length ?? 0,
      failures: results.assertions.failures ?? results.assertions.issues ?? [],
      mutations,
    },
    null,
    2,
  ),
);
process.exit(results.assertions.ok ? 0 : 1);
