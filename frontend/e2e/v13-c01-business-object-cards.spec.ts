/**
 * C01 · 业务对象卡片列表与字段契约收口（V1.0 收口 · C 线 · W1）
 *
 * 真实浏览器 + 真实隔离后端（18011）+ 真实 D01 隔离库（5434 qa_metadata_test_d01）；
 * **禁止 mock**：不拦截 /api/v1、不造静态 HTML、不改 DOM 伪造状态。
 *
 * 阶段由 `NAV_C01_PHASE`（before / after）控制：
 * - before：改前基线实拍（分组等改后才有的场景自动跳过）；
 * - after ：改后实拍（含分组切换、详情一致性等）。
 *
 * 必填环境变量：NAV_UI_BASE_URL / NAV_UI_USERNAME / NAV_UI_PASSWORD /
 *              NAV_C01_SHA / NAV_C01_SHOTS_DIR / NAV_C01_RUN_FILE
 */
import { test } from "@playwright/test";
import type { Browser, Page } from "@playwright/test";
import { mkdirSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";

import {
  createViewportContext,
  loginRealAndCaptureNav,
  parseViewport,
  takeStableScreenshot,
  waitForPageStable,
  waitForShellReady,
  type RunEnv,
} from "./support/navUiReal";

const PHASE = process.env.NAV_C01_PHASE === "before" ? "before" : "after";
const SHA = process.env.NAV_C01_SHA ?? "nosha";
const SHOTS_DIR = resolve(
  process.env.NAV_C01_SHOTS_DIR ??
    "Harness/changes/2026-12-29-v10-c01-business-object-cards/evidence/shots",
);
const RUN_FILE = resolve(
  process.env.NAV_C01_RUN_FILE ??
    "Harness/changes/2026-12-29-v10-c01-business-object-cards/evidence/run-c01.json",
);

interface ScenarioResult {
  scenario: string;
  status: "captured" | "failed";
  finalUrl?: string;
  screenshot?: string;
  error?: string;
  metrics?: Record<string, unknown>;
}

async function openPath(page: Page, path: string): Promise<void> {
  await page.goto(path, { waitUntil: "domcontentloaded" });
  await waitForShellReady(page);
  await waitForPageStable(page);
}

async function measure(page: Page): Promise<Record<string, unknown>> {
  return await page.evaluate(() => {
    const rect = (el: Element | null) => {
      if (!(el instanceof HTMLElement)) return null;
      const r = el.getBoundingClientRect();
      return { top: Math.round(r.top), left: Math.round(r.left), width: Math.round(r.width), height: Math.round(r.height) };
    };
    const cards = Array.from(
      document.querySelectorAll('[data-testid^="ont01-card-item-"]'),
    ).map((card) => {
      const code = (card.getAttribute("data-testid") ?? "").replace(
        "ont01-card-item-",
        "",
      );
      const text = (tid: string): string | null => {
        const el = card.querySelector(`[data-testid="${tid}"]`);
        return el ? (el.textContent ?? "").trim() : null;
      };
      const link = card.querySelector(`[data-testid="ont01-link-${code}"]`);
      return {
        code,
        linkText: link ? (link.textContent ?? "").trim() : null,
        domain: text(`ont01-card-domain-${code}`),
        status: text(`ont01-card-status-${code}`),
        responsibility: text(`ont01-card-responsibility-${code}`),
        department: text(`ont01-card-department-${code}`),
        user: text(`ont01-card-user-${code}`),
        kind: card.querySelector(`[data-testid="ont01-card-icon-${code}"]`)?.getAttribute("data-kind") ?? null,
      };
    });
    const headers = Array.from(
      document.querySelectorAll("thead th"),
    ).map((th) => (th.textContent ?? "").trim());
    const groupTitles = Array.from(
      document.querySelectorAll('[data-testid^="bizobj-group-title-"]'),
    ).map((el) => (el.textContent ?? "").trim());
    const title = document.querySelector("h1");
    const firstCard = document.querySelector('[data-testid^="ont01-card-item-"]');
    const publishedTag = document.querySelector(
      '[data-testid="ont01-card-status-C01BOTH"] .ant-tag',
    );
    const style = (el: Element | null): Record<string, string> | null => {
      if (!el) return null;
      const cs = getComputedStyle(el);
      return {
        color: cs.color,
        fontSize: cs.fontSize,
        fontWeight: cs.fontWeight,
        backgroundColor: cs.backgroundColor,
        borderColor: cs.borderColor,
      };
    };
    return {
      url: location.pathname + location.search,
      pageTitle: title ? { text: (title.textContent ?? "").trim(), ...style(title) } : null,
      firstCardTop: firstCard ? rect(firstCard)?.top ?? null : null,
      cardCount: cards.length,
      cards,
      listHeaders: headers,
      groupTitles,
      publishedTagStyle: style(publishedTag),
    };
  });
}

test("C01 · 业务对象卡片/列表实拍（真实浏览器 + 真实后端）", async ({ browser }) => {
  const username = process.env.NAV_UI_USERNAME ?? "";
  const password = process.env.NAV_UI_PASSWORD ?? "";
  if (!username || !password) {
    throw new Error("缺少 NAV_UI_USERNAME / NAV_UI_PASSWORD（不得写入仓库）");
  }
  const env: RunEnv = {
    baseUrl: (process.env.NAV_UI_BASE_URL ?? "http://localhost:5191").replace(/\/$/, ""),
    username,
    password,
    phase: PHASE,
    sha: SHA,
    only: ["V31"],
    shotsDir: SHOTS_DIR,
    chatPrompt: "",
    documentKey: "",
    objectCode: "",
    previewPath: "/preview",
  };
  const session = await loginRealAndCaptureNav(browser, env);
  const results: ScenarioResult[] = [];

  const runScenario = async (
    name: string,
    path: string,
    prepare?: (page: Page) => Promise<void>,
    options: { afterOnly?: boolean } = {},
  ): Promise<void> => {
    if (options.afterOnly && PHASE === "before") return;
    const context = await createViewportContext(
      browser,
      env,
      session.storageState,
      parseViewport("1440x900"),
    );
    const page = await context.newPage();
    const result: ScenarioResult = { scenario: name, status: "failed" };
    try {
      await openPath(page, path);
      if (prepare) await prepare(page);
      await waitForPageStable(page);
      const file = resolve(
        SHOTS_DIR,
        `C01_${name}_1440x900_${PHASE}_${SHA}.png`,
      );
      mkdirSync(dirname(file), { recursive: true });
      await takeStableScreenshot(page, file);
      result.finalUrl = page.url();
      result.screenshot = file;
      result.metrics = await measure(page);
      result.status = "captured";
    } catch (error: unknown) {
      result.error = error instanceof Error ? error.message : String(error);
      result.finalUrl = page.url();
    } finally {
      await context.close();
      results.push(result);
    }
  };

  const waitCard = async (page: Page, code: string) => {
    await page.locator(`[data-testid="ont01-card-item-${code}"]`).waitFor({ state: "visible", timeout: 20_000 });
  };

  await runScenario("card_normal", "/business-objects?perspective=business&view=card", (page) => waitCard(page, "C01BOTH"));
  await runScenario("list_normal", "/business-objects?perspective=business&view=list", async (page) => {
    await page.locator("thead th").first().waitFor({ state: "visible", timeout: 20_000 });
  });
  await runScenario("missing_responsibility", "/business-objects?perspective=business&view=card&q=幽灵", (page) => waitCard(page, "C01GHOST"));
  await runScenario("empty_search", "/business-objects?perspective=business&view=card&q=不存在的业务对象XYZ", async (page) => {
    await page.getByText("没有匹配的业务对象", { exact: false }).first().waitFor({ state: "visible", timeout: 20_000 });
  });
  await runScenario("technical_list", "/business-objects?perspective=technical&view=list", async (page) => {
    await page.locator("thead th").first().waitFor({ state: "visible", timeout: 20_000 });
  });
  await runScenario("long_name", "/business-objects?perspective=business&view=card&q=超长", async (page) => {
    await waitCard(page, "C01NONE");
    await page.locator('[data-testid="ont01-link-C01NONE"]').hover();
    await page.getByRole("tooltip").first().waitFor({ state: "visible", timeout: 5_000 }).catch(() => undefined);
  });
  await runScenario("english_custom", "/business-objects?perspective=business&view=card&q=Custom", (page) => waitCard(page, "C01CUSTOM"));
  await runScenario("detail_both", "/business-objects/C01BOTH?perspective=business", async (page) => {
    await page.locator("h2").first().waitFor({ state: "visible", timeout: 20_000 });
  });
  await runScenario("group_type", "/business-objects?perspective=business&view=card&group=type", async (page) => {
    await page.locator('[data-testid^="bizobj-group-title-"]').first().waitFor({ state: "visible", timeout: 20_000 });
  }, { afterOnly: true });
  await runScenario("group_department", "/business-objects?perspective=business&view=card&group=department", async (page) => {
    await page.locator('[data-testid^="bizobj-group-title-"]').first().waitFor({ state: "visible", timeout: 20_000 });
  }, { afterOnly: true });
  await runScenario("group_user", "/business-objects?perspective=business&view=card&group=user", async (page) => {
    await page.locator('[data-testid^="bizobj-group-title-"]').first().waitFor({ state: "visible", timeout: 20_000 });
  }, { afterOnly: true });
  await runScenario("group_department_list", "/business-objects?perspective=business&view=list&group=department", async (page) => {
    await page.locator('[data-testid^="bizobj-group-title-"]').first().waitFor({ state: "visible", timeout: 20_000 });
  }, { afterOnly: true });

  mkdirSync(dirname(RUN_FILE), { recursive: true });
  writeFileSync(
    RUN_FILE,
    JSON.stringify(
      {
        schema: "c01-business-object-cards/v1",
        phase: PHASE,
        sha: SHA,
        baseUrl: env.baseUrl,
        capturedAt: new Date().toISOString(),
        scenarios: results,
      },
      null,
      2,
    ),
    "utf8",
  );

  const failed = results.filter((item) => item.status !== "captured");
  if (failed.length > 0) {
    throw new Error(
      `C01 capture failures: ${failed.map((f) => `${f.scenario}:${f.error}`).join(" | ")}`,
    );
  }
});
