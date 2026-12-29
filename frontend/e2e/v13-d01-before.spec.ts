/**
 * UI-V15-A · V1.3 批次 1「改前 V31」实拍（真实浏览器 + 真实后端 + **禁止 mock**）。
 *
 * 纪律（与 UI-06 采集器同源，见 docs/nav/evidence/UI-06.md）：
 * - 不拦截 /api/v1，不造静态 HTML，不替换样式，不改 DOM 伪造状态；
 * - 登录真实隔离后端（合成 admin），按同一身份 / 同一数据 / 同一路由拍摄；
 * - 截图命名 `V31_<perspective|场景>_<视口>_before_<sha>[_full].png`，
 *   落在 `docs/nav/ui/shots/v13-before/`（与既有 UI-06 证据目录隔离）；
 * - 运行记录写 `docs/nav/ui/run-v13-before.json`（不覆盖既有批次记录）。
 *
 * 分步执行（环境变量 ``NAV_UI_D01_STEP``）：
 * - `main`     五档基线 + 883 对照图 + 1440 追加场景 + 390 菜单展开；
 * - `readonly` 只读身份（合成 viewer）实拍；
 * - `retry`    断开后端 → 失败态 → 真实重试恢复（真实进程级断开，非伪造）。
 *
 * 必填环境变量：NAV_UI_BASE_URL / NAV_UI_USERNAME / NAV_UI_PASSWORD /
 *              NAV_UI_SHA / NAV_UI_SHOTS_DIR / NAV_UI_RUN_FILE
 * 可选：NAV_UI_VIEWER_USERNAME / NAV_UI_VIEWER_PASSWORD（只读步）
 *      NAV_UI_BACKEND_PID / NAV_UI_BACKEND_CMD / NAV_UI_BACKEND_CWD（重试步）
 */
import { test } from "@playwright/test";
import type { Page } from "@playwright/test";

import {
  authorizedCenterCodes,
  authorizedLeafCodes,
  createViewportContext,
  parseViewport,
  type RunEnv,
} from "./support/navUiReal";
import {
  BASE_VIEWPORTS,
  STEP,
  capture,
  captureAfter,
  captureFailureAndRetry,
  login,
  loginEnv,
  openBusinessObjects,
  persist,
  type ScenarioResult,
  type ShotResult,
} from "./support/v13D01Before";

test("UI-V15-A · 改前 V31 实拍", async ({ browser }) => {
  const username = process.env.NAV_UI_USERNAME ?? "";
  const password = process.env.NAV_UI_PASSWORD ?? "";
  if (!username || !password) {
    throw new Error("缺少 NAV_UI_USERNAME / NAV_UI_PASSWORD（不得写入仓库）");
  }
  const session = await login(browser, username, password);
  const env: RunEnv = { ...(await loginEnv()), username, password };

  const viewports: ShotResult[] = [];
  const scenarios: ScenarioResult[] = [];

  /**
   * 单场景容错执行：**每个场景一个独立浏览器上下文**。
   *
   * 独立上下文是必须的：页面把「列表/卡片」视图偏好写进 localStorage，
   * 复用同一上下文会让上一个场景（如列表视图）污染下一个场景（如卡片长名）。
   * 异常落成 failed 条目，不中断其余场景（便于一次跑全）。
   */
  const runScenario = async (
    name: string,
    label: string,
    viewportLabel: string,
    action: (page: Page) => Promise<string | void>,
    notes?: string,
  ): Promise<void> => {
    const context = await createViewportContext(
      browser,
      env,
      session.storageState,
      parseViewport(viewportLabel),
    );
    const page = await context.newPage();
    try {
      await openBusinessObjects(page);
      const result = await captureAfter(
        page,
        label,
        viewportLabel,
        () => action(page),
        notes,
      );
      scenarios.push({ scenario: name, ...result });
    } catch (error: unknown) {
      const message = error instanceof Error ? error.message : String(error);
      scenarios.push({
        scenario: name,
        viewport: viewportLabel,
        status: "failed",
        error: message,
        finalUrl: page.url(),
      });
    } finally {
      await context.close();
    }
  };

  try {
    if (STEP === "main" || STEP === "all") {
      for (const viewportLabel of BASE_VIEWPORTS) {
        const result = await capture(
          browser,
          session.storageState,
          env,
          "business",
          viewportLabel,
          viewportLabel === "883x912"
            ? "与最早确认UI原型同尺寸对照图（883×912）"
            : undefined,
        );
        viewports.push(result);
      }
    }

    if (STEP === "main" || STEP === "all") {
      // 1. 帮助展开（默认收起 ⇒ 点击「使用帮助」开抽屉）
      await runScenario(
        "help_expand",
        "help",
        "1440x900",
        async (page) => {
          await page
            .locator('[data-testid="ui02-business-object-help-trigger"]')
            .click();
          await page
            .locator('[data-testid="ui02-business-object-help-content"]')
            .waitFor({ state: "visible", timeout: 15_000 });
        },
        "点击页面「使用帮助」⇒ 帮助抽屉展开（改前默认收起）",
      );

      // 2. 技术视角（二级栏视角切换）
      await runScenario(
        "technical_perspective",
        "technical",
        "1440x900",
        async (page) => {
          await page
            .locator(
              '[data-testid="perspective-switch"] button[data-perspective="technical"]',
            )
            .first()
            .click();
          await page.waitForTimeout(1500);
        },
        "二级栏「技术视角」切换（数据中心双视角）",
      );

      // 3. 列表视图
      await runScenario(
        "list_view",
        "list",
        "1440x900",
        async (page) => {
          await page
            .locator(".ant-segmented-item-label", { hasText: "列表" })
            .first()
            .click();
          await page.waitForTimeout(1500);
        },
        "工具条切换到「列表」视图",
      );

      // 4. 搜索后
      await runScenario(
        "search_after",
        "search",
        "1440x900",
        async (page) => {
          const input = page
            .locator('[data-testid="page-header"] input[placeholder]')
            .first();
          await input.fill("采购");
          await page.waitForTimeout(1500);
        },
        "工作区搜索框输入「采购」后（真实筛选）",
      );

      // 5. 长名（真实超长对象名 + 省略号 + hover tooltip）
      await runScenario(
        "long_name",
        "longname",
        "1440x900",
        async (page) => {
          const link = page.locator('[data-testid="ont01-link-V13D01LONG"]');
          await link.scrollIntoViewIfNeeded();
          await link.hover();
          await page.waitForTimeout(1200);
        },
        "长对象名卡片（V13D01LONG，hover 出完整名 tooltip）",
      );

      // 6. 多域（主域 + 附域标签）
      await runScenario(
        "multi_domain",
        "multidomain",
        "1440x900",
        async (page) => {
          const card = page.locator(
            '[data-testid="ont01-card-item-V13D01MULTI"]',
          );
          await card.scrollIntoViewIfNeeded();
          await page.waitForTimeout(800);
        },
        "多域对象卡片（V13D01MULTI：主域 + 质量域/物流域附域标签）",
      );

      // 7. 空态（真实搜索无命中）
      await runScenario(
        "empty_state",
        "empty",
        "1440x900",
        async (page) => {
          const input = page
            .locator('[data-testid="page-header"] input[placeholder]')
            .first();
          await input.fill("V13D01-NO-SUCH-OBJECT");
          await page.waitForTimeout(1500);
        },
        "搜索无命中 ⇒ 真实空态（Empty）",
      );

      // 8. 暗色
      await runScenario(
        "dark_mode",
        "dark",
        "1440x900",
        async (page) => {
          await page.locator('[data-testid="user-menu-trigger"]').click();
          await page
            .locator('[data-testid="user-menu-theme-toggle"]')
            .waitFor({ state: "visible", timeout: 15_000 });
          await page.locator('[data-testid="user-menu-theme-toggle"]').click();
          await page.waitForTimeout(1200);
        },
        "个人菜单切暗色（antd darkAlgorithm）",
      );

      // 9. 英文
      await runScenario(
        "english",
        "en",
        "1440x900",
        async (page) => {
          await page.locator('[data-testid="user-menu-trigger"]').click();
          const en = page
            .locator(".ant-dropdown-menu-item", { hasText: /^EN$/ })
            .first();
          await en.waitFor({ state: "visible", timeout: 15_000 });
          await en.click();
          await page.waitForTimeout(1200);
        },
        "语言切 English（同一 i18n 实例）",
      );

      // 10. 移动端开关菜单展开
      await runScenario(
        "mobile_menu_open",
        "menu",
        "390x844",
        async (page) => {
          await page.locator('[data-testid="center-menu-button"]').click();
          await page
            .locator('[data-testid="center-mobile-nav"]')
            .waitFor({ state: "visible", timeout: 15_000 });
          await page.waitForTimeout(800);
        },
        "390 下点击菜单按钮 ⇒ 抽屉式导航展开",
      );
    }

    if (STEP === "readonly" || STEP === "all") {
      const viewerUser = process.env.NAV_UI_VIEWER_USERNAME ?? "";
      const viewerPassword = process.env.NAV_UI_VIEWER_PASSWORD ?? "";
      if (!viewerUser || !viewerPassword) {
        scenarios.push({
          scenario: "read_only",
          viewport: "1440x900",
          status: "blocked",
          blockedReason:
            "缺少只读身份（NAV_UI_VIEWER_USERNAME / NAV_UI_VIEWER_PASSWORD）：无真实非维护者身份 ⇒ 不可复现只读态",
          finalUrl: "",
        });
      } else {
        const viewer = await login(browser, viewerUser, viewerPassword);
        const result = await capture(
          browser,
          viewer.storageState,
          { ...env, username: viewerUser, password: viewerPassword },
          "readonly",
          "1440x900",
          "合成只读身份（角色不含 admin）⇒ 只读提示条",
        );
        scenarios.push({ scenario: "read_only", ...result });
      }
    }

    if (STEP === "retry" || STEP === "all") {
      scenarios.push(
        ...(await captureFailureAndRetry(browser, session, env)),
      );
    }
  } finally {
    persist(
      {
        viewports,
        scenarios,
        metrics: {},
      },
      {
        navApiStatus: session.navApiStatus,
        centers: authorizedCenterCodes(session.nav),
        leafCount: authorizedLeafCodes(session.nav).size,
      },
    );
  }

  const failed = [...viewports, ...scenarios].filter(
    (item) => item.status === "failed",
  );
  if (failed.length > 0) {
    throw new Error(
      `采集失败项：${failed.map((item) => `${item.viewport}/${(item as ScenarioResult).scenario ?? "baseline"}`).join(", ")}`,
    );
  }
});
