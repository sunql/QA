/**
 * V1.3 NAV 视觉收口 · DEV-18（只读写面暴露）/ DEV-20（列表视图技术字段泄漏）
 * 真实浏览器 + 真实后端 + **禁止 mock** 的实拍与判定采集器。
 *
 * 纪律（与 UI-V15-A 同源）：
 * - 不拦截 /api/v1，不造静态 HTML，不替换样式，不改 DOM 伪造状态；
 * - 只读身份 = 真实非 admin 账号（角色 v13_viewer，只授 item.businessObjects）；
 * - 判定口径 = **真实 DOM 可见性**（表头文本 / 入口按钮 / 只读提示条），截图只是佐证。
 *
 * 三条判定（每条一条用例，失败即偏差仍在）：
 * - DEV-18：只读身份下 **没有** 任何写入口（「新建」下拉 / 建模入口 / 行内编辑 / 行内删除），
 *            且 **保留** 「业务视角只读说明」提示条；
 * - DEV-20：业务视角的列表视图 **不出现** 「代码」列（对象代码等技术字段）；
 * - DEV-20b：技术视角的列表视图 **仍出现** 「代码」列（技术字段只在技术视角可见）。
 *
 * 必填环境变量：NAV_UI_BASE_URL / NAV_UI_USERNAME / NAV_UI_PASSWORD /
 *              NAV_UI_VIEWER_USERNAME / NAV_UI_VIEWER_PASSWORD / NAV_UI_SHA
 */
import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";
import { mkdirSync } from "node:fs";
import { resolve } from "node:path";

import {
  UI_DIR,
  createViewportContext,
  loginRealAndCaptureNav,
  parseViewport,
  takeStableScreenshot,
  waitForPageStable,
  waitForShellReady,
  type RunEnv,
} from "./support/navUiReal";

const SHA = process.env.NAV_UI_SHA ?? "nosha";
const SHOTS_DIR = process.env.NAV_UI_SHOTS_DIR ?? "shots/v13-dev18-dev20";

/** 服务端发布状态 ⇒ 卡片标签中文（口径同前端 `businessObjectCardMeta.ts`）。 */
const PUBLISHED_LABELS: Readonly<Record<string, string>> = {
  PUBLISHED: "已发布",
  ARCHIVED: "已归档",
  PENDING: "待维护",
  DRAFT: "草稿",
  DEPRECATED: "已废弃",
};

function buildEnv(username: string, password: string): RunEnv {
  return {
    baseUrl: (process.env.NAV_UI_BASE_URL ?? "http://localhost:5184").replace(
      /\/$/,
      "",
    ),
    username,
    password,
    phase: "before",
    sha: SHA,
    only: ["V31"],
    shotsDir: resolve(UI_DIR, SHOTS_DIR),
    chatPrompt: "",
    documentKey: "",
    objectCode: "",
    previewPath: "/preview",
  };
}

async function loginSession(
  browser: import("@playwright/test").Browser,
  username: string,
  password: string,
) {
  const env = buildEnv(username, password);
  const session = await loginRealAndCaptureNav(browser, env);
  return { env, session };
}

/** 打开业务对象页（指定路径 + 视角），等到真实首屏稳定。 */
async function openPage(page: Page, path: string): Promise<void> {
  await page.goto(path, { waitUntil: "domcontentloaded" });
  await waitForShellReady(page);
  await waitForPageStable(page);
}

/** 读取列表视图的**真实表头**文本（antd Table thead）。 */
async function readTableHeaders(page: Page): Promise<string[]> {
  return await page.evaluate(() =>
    Array.from(document.querySelectorAll(".ant-table-thead th"))
      .map((th) => (th.textContent ?? "").replace(/\s+/g, " ").trim())
      .filter((text) => text.length > 0),
  );
}

async function shoot(page: Page, label: string): Promise<string> {
  const relative = `${SHOTS_DIR}/V31_${label}_1440x900_${SHA}.png`;
  const absolute = resolve(UI_DIR, relative);
  mkdirSync(resolve(absolute, ".."), { recursive: true });
  await takeStableScreenshot(page, absolute);
  return relative;
}

test.describe.configure({ mode: "serial" });

test("DEV-18 · 只读身份下无写入口（且保留只读提示条）", async ({ browser }) => {
  const username = process.env.NAV_UI_VIEWER_USERNAME ?? "";
  const password = process.env.NAV_UI_VIEWER_PASSWORD ?? "";
  expect(username && password, "缺少只读身份环境变量").toBeTruthy();

  const { env, session } = await loginSession(browser, username, password);
  const context = await createViewportContext(
    browser,
    env,
    session.storageState,
    parseViewport("1440x900"),
  );
  const page = await context.newPage();
  try {
    await openPage(page, "/business-objects");
    const shot = await shoot(page, "readonly_write_surface");

    // 只读提示条保留（DEV-18 的另一半：不得把提示也收掉）
    await expect(page.locator('[data-testid="nav05-business-object-readonly"]')).toBeVisible();

    // ⛔ 写入口：建模向导（「新建对象并建模」）在只读身份下不得出现
    await expect(page.locator('[data-testid="bizobj-modeling-button"]')).toHaveCount(0);
    // ⛔ 写入口：「新建」下拉（新建业务对象）不得出现
    await expect(page.locator('[data-testid="bizobj-new-menu"]')).toHaveCount(0);
    // ⛔ 行内操作按钮：编辑 / 删除
    await expect(page.getByRole("button", { name: /编\s*辑/ })).toHaveCount(0);
    await expect(page.getByRole("button", { name: /删\s*除/ })).toHaveCount(0);

    console.log(`[DEV-18] 只读身份截图：${shot}`);
  } finally {
    await context.close();
  }
});

test("DEV-20 · 业务视角列表不出现「代码」列", async ({ browser }) => {
  const username = process.env.NAV_UI_USERNAME ?? "";
  const password = process.env.NAV_UI_PASSWORD ?? "";
  expect(username && password, "缺少管理员环境变量").toBeTruthy();

  const { env, session } = await loginSession(browser, username, password);
  const context = await createViewportContext(
    browser,
    env,
    session.storageState,
    parseViewport("1440x900"),
  );
  const page = await context.newPage();
  try {
    await openPage(page, "/business-objects?view=list");
    const shot = await shoot(page, "business_list_fields");
    const headers = await readTableHeaders(page);
    console.log(`[DEV-20] 业务视角表头：${JSON.stringify(headers)}`);
    console.log(`[DEV-20] 业务视角截图：${shot}`);

    // ⛔ 业务视角：不得出现「代码」列（对象代码等技术字段）
    expect(headers.some((text) => text.startsWith("代码"))).toBe(false);
    // 业务字段仍在
    expect(headers.some((text) => text.startsWith("名称"))).toBe(true);
  } finally {
    await context.close();
  }
});

test("DEV-20b · 技术视角列表仍出现「代码」列", async ({ browser }) => {
  const username = process.env.NAV_UI_USERNAME ?? "";
  const password = process.env.NAV_UI_PASSWORD ?? "";
  expect(username && password, "缺少管理员环境变量").toBeTruthy();

  const { env, session } = await loginSession(browser, username, password);
  const context = await createViewportContext(
    browser,
    env,
    session.storageState,
    parseViewport("1440x900"),
  );
  const page = await context.newPage();
  try {
    await openPage(page, "/business-objects?view=list&perspective=technical");
    const shot = await shoot(page, "technical_list_fields");
    const headers = await readTableHeaders(page);
    console.log(`[DEV-20b] 技术视角表头：${JSON.stringify(headers)}`);
    console.log(`[DEV-20b] 技术视角截图：${shot}`);

    // ✅ 技术视角：技术字段（对象代码）仍然可见
    expect(headers.some((text) => text.startsWith("代码"))).toBe(true);
  } finally {
    await context.close();
  }
});

/**
 * DEV-20c · **业务语义字段不得被视角分离误伤**。
 *
 * UI-B03（#370）给 business_object 加了**发布状态**（publishStatus /
 * publishedReleaseVersion）与**责任归属**（责任人 / 责任部门）——这些是
 * **业务语义**，业务视角**应当可见** ⇒ 不能被当成「技术字段」一起收掉。
 *
 * 判定：从**真实后端**读回列表（同一登录态），凡是带 publishStatus 的对象，
 *        其卡片状态标签必须显示对应中文态；带责任归属的对象必须显示责任人/部门。
 * ⚠️ 期望值从**接口返回值**推导（不硬编码环境数据 ⇒ 无种子即空跑通过）。
 */
test("DEV-20c · 业务视角：发布状态 / 责任归属等业务语义字段仍可见", async ({
  browser,
}) => {
  const username = process.env.NAV_UI_USERNAME ?? "";
  const password = process.env.NAV_UI_PASSWORD ?? "";
  expect(username && password, "缺少管理员环境变量").toBeTruthy();

  const { env, session } = await loginSession(browser, username, password);
  const context = await createViewportContext(
    browser,
    env,
    session.storageState,
    parseViewport("1440x900"),
  );
  const page = await context.newPage();
  try {
    await openPage(page, "/business-objects");

    // 同一登录态回读真实后端列表（业务语义字段的权威来源）。
    const rows = (await page.evaluate(async () => {
      const raw = window.localStorage.getItem("qa-system-auth");
      const token = raw ? (JSON.parse(raw)?.state?.token ?? "") : "";
      const res = await fetch("/api/v1/business-objects", {
        headers: { Authorization: `Bearer ${token}` },
      });
      return (await res.json()) as Array<{
        code: string;
        publishStatus?: string | null;
        responsibleUserName?: string | null;
        responsibleDepartmentName?: string | null;
      }>;
    })) ?? [];

    const published = rows.filter((row) => Boolean(row.publishStatus));
    const responsible = rows.filter(
      (row) =>
        Boolean(row.responsibleUserName) ||
        Boolean(row.responsibleDepartmentName),
    );
    console.log(
      `[DEV-20c] 带发布状态的对象：${JSON.stringify(published.map((r) => [r.code, r.publishStatus]))}`,
    );
    console.log(
      `[DEV-20c] 带责任归属的对象：${JSON.stringify(responsible.map((r) => [r.code, r.responsibleUserName ?? r.responsibleDepartmentName]))}`,
    );

    for (const row of published) {
      const label = PUBLISHED_LABELS[row.publishStatus ?? ""];
      if (!label) continue;
      const status = page.locator(`[data-testid="ont01-card-status-${row.code}"]`);
      await expect(status).toBeVisible();
      await expect(status).toContainText(label);
    }

    for (const row of responsible) {
      const expected = row.responsibleUserName ?? row.responsibleDepartmentName;
      if (!expected) continue;
      const responsibility = page.locator(
        `[data-testid="ont01-card-responsibility-${row.code}"]`,
      );
      await expect(responsibility).toBeVisible();
      await expect(responsibility).toContainText(expected);
    }
  } finally {
    await context.close();
  }
});
