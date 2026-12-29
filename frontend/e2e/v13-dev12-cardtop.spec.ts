/**
 * DEV-12 · 业务对象页「首排卡片顶部 ≤260px」实测（真实浏览器 + 真实后端 + **禁止 mock**）。
 *
 * 纪律（与 UI-V15-A 采集器同源，见 docs/nav/evidence/UI-V15-A-before.md）：
 * - 不拦截 /api/v1，不造静态 HTML，不替换样式，不改 DOM 伪造状态；
 * - 逐视口用 `getBoundingClientRect()` 读**首排卡片顶边**在视口中的 y 坐标；
 * - 断言口径与《视觉验收标准》「搜索」行一致：**1440 下首排卡片顶部 ≤260px**；
 *   其余**桌面/对照视口**（1920 / 1280 / 1024 / 883）沿用同一目标做防回归；
 *   **390（移动档）**只记录数值（移动端另有「无遮挡 / 不裁切」判定，不套 260px）。
 *
 * 环境变量：
 * - `NAV_UI_BASE_URL`   隔离前端（默认 http://localhost:5185）
 * - `NAV_UI_USERNAME` / `NAV_UI_PASSWORD`  合成身份（不得写入仓库）
 * - `NAV_UI_SHA`        采集基线标识（写入截图文件名与运行记录）
 * - `NAV_UI_SHOTS_DIR`  截图相对目录（相对 docs/nav/ui）
 * - `NAV_UI_RUN_FILE`   运行记录文件名（相对 docs/nav/ui）
 */
import { mkdirSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";

import { test, expect } from "@playwright/test";
import type { Page } from "@playwright/test";

import {
  UI_DIR,
  createViewportContext,
  parseViewport,
  takeStableScreenshot,
  type RunEnv,
} from "./support/navUiReal";
import { login, measure, openBusinessObjects } from "./support/v13D01Before";

/** 视觉验收标准「搜索」行：1440 下首排卡片顶部目标上限（CSS 像素）。 */
export const CARD_TOP_MAX_PX = 260;

/** 采集视口：五档基线 + 与原型同尺寸的 883×912 对照。 */
export const CARD_TOP_VIEWPORTS: readonly string[] = [
  "1440x900",
  "1920x1080",
  "1280x800",
  "1024x768",
  "883x912",
  "390x844",
];

/** 受目标约束的视口（移动档 390 只记录，不阻断）。 */
export const CARD_TOP_ASSERTED_VIEWPORTS: readonly string[] = [
  "1440x900",
  "1920x1080",
  "1280x800",
  "1024x768",
  "883x912",
];

/** 截图相对路径（相对 docs/nav/ui）。 */
function shotRelative(viewport: string): string {
  const sha = process.env.NAV_UI_SHA ?? "dev12";
  const dir = (process.env.NAV_UI_SHOTS_DIR ?? "shots/dev12").replace(/\/+$/, "");
  return `${dir}/DEV12_cardtop_${viewport}_${sha}.png`;
}

/** 读取首排卡片顶边（视口坐标）；没有卡片时返回 null。 */
async function readCardTop(page: Page): Promise<number | null> {
  return page.evaluate(() => {
    const card = document.querySelector('[data-testid^="ont01-card-item-"]');
    if (!card) return null;
    const rect = card.getBoundingClientRect();
    return Math.round(rect.top * 100) / 100;
  });
}

test("DEV-12 · 业务对象页首排卡片顶部实测", async ({ browser }) => {
  const username = process.env.NAV_UI_USERNAME ?? "";
  const password = process.env.NAV_UI_PASSWORD ?? "";
  if (!username || !password) {
    throw new Error("缺少 NAV_UI_USERNAME / NAV_UI_PASSWORD（不得写入仓库）");
  }
  const session = await login(browser, username, password);
  const env: RunEnv = {
    baseUrl: (process.env.NAV_UI_BASE_URL ?? "http://localhost:5185").replace(/\/$/, ""),
    username,
    password,
    phase: "after",
    sha: process.env.NAV_UI_SHA ?? "dev12",
    only: ["V31"],
    shotsDir: resolve(UI_DIR, process.env.NAV_UI_SHOTS_DIR ?? "shots/dev12"),
    chatPrompt: "",
    documentKey: "",
    objectCode: "",
    previewPath: "",
  };

  const rows: {
    viewport: string;
    cardTop: number | null;
    screenshot: string;
    metrics: Record<string, unknown>;
  }[] = [];

  for (const viewport of CARD_TOP_VIEWPORTS) {
    const context = await createViewportContext(
      browser,
      env,
      session.storageState,
      parseViewport(viewport),
    );
    const page = await context.newPage();
    try {
      await openBusinessObjects(page);
      const cardTop = await readCardTop(page);
      const relative = shotRelative(viewport);
      const absolute = resolve(UI_DIR, relative);
      mkdirSync(resolve(absolute, ".."), { recursive: true });
      await takeStableScreenshot(page, absolute);
      rows.push({
        viewport,
        cardTop,
        screenshot: relative,
        metrics: await measure(page),
      });
    } finally {
      await context.close();
    }
  }

  const runFile = resolve(UI_DIR, process.env.NAV_UI_RUN_FILE ?? "run-dev12-cardtop.json");
  mkdirSync(resolve(runFile, ".."), { recursive: true });
  writeFileSync(
    runFile,
    `${JSON.stringify(
      {
        schema: "nav-ui-run/v1",
        phase: "dev12",
        sha: process.env.NAV_UI_SHA ?? "dev12",
        baseUrl: env.baseUrl,
        cardTopMaxPx: CARD_TOP_MAX_PX,
        rows,
        updatedAt: new Date().toISOString(),
      },
      null,
      2,
    )}\n`,
    "utf8",
  );

  for (const viewport of CARD_TOP_ASSERTED_VIEWPORTS) {
    const row = rows.find((item) => item.viewport === viewport);
    expect(row, `${viewport} 首屏未采到`).toBeTruthy();
    expect(row?.cardTop, `${viewport} 首排卡片未渲染`).not.toBeNull();
    expect(
      row?.cardTop ?? Number.POSITIVE_INFINITY,
      `${viewport} 首排卡片顶部超出 ≤${CARD_TOP_MAX_PX}px 目标`,
    ).toBeLessThanOrEqual(CARD_TOP_MAX_PX);
  }
});
