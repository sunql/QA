/**
 * UI-V15-B · V1.3「改后 V31」实拍（真实浏览器 + 真实后端 + **禁止 mock**）。
 *
 * 纪律（与 UI-V15-A 改前采集器**完全同源**，见 ./support/v13D01After.ts）：
 * - 不拦截 /api/v1，不造静态 HTML，不替换样式，不改 DOM 伪造状态；
 * - 登录真实隔离后端（合成 admin / 合成只读 v13viewer），按**同一身份、同一数据、
 *   同一路由、同尺寸**拍摄，与改前 20 张一一对应；
 * - 截图命名 `V31_<场景>_<视口>_after_<sha>[_full].png`，
 *   落在 `docs/nav/ui/shots/v13-after/`（与改前 `v13-before` 目录隔离，不覆盖旧证据）；
 * - 运行记录写 `docs/nav/ui/run-v13-after.json`（`schema=nav-ui-run/v1`）。
 *
 * 与改前的差异**只有一处**：新增 #13「真实发布与责任」场景
 * （UI-V15-A 时因 B03 未落地而 BLOCKED ⇒ 改后 B03 已落地，可真实复现）。
 *
 * ⚠️ **本文件是 UI-V15-A 改前 spec 的「冻结镜像」**：场景清单、动作、等待口径
 *    必须与 `v13-d01-before.spec.ts` **逐条一致**（只有 #13 是新增的），
 *    否则「改前 / 改后」两张证据将不可比 —— 这正是本包要证明的性质。
 *    ⇒ 改动任一 spec 的场景清单时，**必须同时改另一个并重拍该批次**，
 *      并用 `diff` 核对两个 spec 的场景集合（唯一允许的差异：#13）。
 *
 * 分步执行（环境变量 ``NAV_UI_D01_STEP``）：
 * - `main`     五档基线 + 883 对照图 + 1440 追加场景 + 390 菜单展开；
 * - `readonly` 只读身份（合成 viewer）实拍；
 * - `retry`    断开后端 → 失败态 → 真实重试恢复（真实进程级断开，非伪造）。
 *
 * 必填环境变量：NAV_UI_BASE_URL / NAV_UI_USERNAME / NAV_UI_PASSWORD /
 *              NAV_UI_SHA / NAV_UI_SHOTS_DIR / NAV_UI_RUN_FILE
 *              NAV_UI_SHOT_TOKEN=after / NAV_UI_PHASE=after
 * 可选：NAV_UI_VIEWER_USERNAME / NAV_UI_VIEWER_PASSWORD（只读步）
 *      NAV_UI_BACKEND_PID / NAV_UI_BACKEND_CMD / NAV_UI_BACKEND_CWD /
 *      NAV_UI_BACKEND_HEALTH_URL（重试步）
 */
import { test } from "@playwright/test";
import type { Page } from "@playwright/test";

import {
  authorizedCenterCodes,
  authorizedLeafCodes,
  createViewportContext,
  parseViewport,
  waitForShellReady,
  type RunEnv,
} from "./support/navUiReal";
import {
  BASE_VIEWPORTS,
  STEP,
  V31_PATH,
  capture,
  captureAfter,
  captureFailureAndRetry,
  login,
  loginEnv,
  measureCardsByCode,
  openBusinessObjects,
  persist,
  type ScenarioResult,
  type ShotResult,
} from "./support/v13D01After";

/** 已发布演示对象 / 有责任人演示对象的业务对象码（UI-V15-B 合成数据种子）。 */
const PUBLISHED_CODE = "V13D01PUB";
const RESPONSIBILITY_CODE = "V13D01RESP";

/**
 * 读「已发布 / 有责任人」两张卡片的真实计算样式与文案（只读，不改 DOM）。
 *
 * 判定点 39（真实已发布绿 #21966A）与 40（真实责任人）需要**卡片级**实测 ⇒
 * 复用共享采集器里的 `measureCardsByCode`（与通用 `measure()` 同一实现口径，
 * 不在 spec 里另抄一份测量代码）。
 */
async function measurePublishedAndResponsibility(
  page: Page,
): Promise<Record<string, unknown>> {
  const byCode = await measureCardsByCode(page, [
    PUBLISHED_CODE,
    RESPONSIBILITY_CODE,
  ]);
  return {
    published: byCode[PUBLISHED_CODE] ?? null,
    responsibilityOnly: byCode[RESPONSIBILITY_CODE] ?? null,
  };
}

/**
 * 探针：/object-workbench 页上是否出现「新建对象并建模」写入口（DEV-18 补测）。
 *
 * 只读 DOM（读按钮文案），不改 DOM、不伪造状态。
 */
async function probeWorkbenchWriteEntry(
  page: Page,
): Promise<Record<string, unknown>> {
  return page.evaluate(() => {
    const buttons = Array.from(document.querySelectorAll("button")).map(
      (node) => (node.textContent ?? "").trim(),
    );
    return {
      url: window.location.pathname,
      listPresent:
        document.querySelector('[data-testid="ont02-workbench-list"]') !== null,
      buttonTexts: buttons,
      modelingEntryPresent: buttons.some(
        (text) => text.includes("新建") && text.includes("建模"),
      ),
    };
  });
}

test("UI-V15-B · 改后 V31 实拍", async ({ browser }) => {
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
   * 单场景容错执行：**每个场景一个独立浏览器上下文**（页面把列表/卡片视图偏好
   * 写进 localStorage，复用同一上下文会互相污染）。
   */
  const runScenario = async (
    name: string,
    label: string,
    viewportLabel: string,
    action: (page: Page) => Promise<string | void>,
    notes?: string,
    measureExtra?: (page: Page) => Promise<Record<string, unknown>>,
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
      if (measureExtra && result.status === "captured") {
        result.metrics = {
          ...(result.metrics ?? {}),
          extra: await measureExtra(page),
        };
      }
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
        "点击页面「使用帮助」⇒ 帮助抽屉展开（默认收起）",
      );

      // 2. 技术视角（二级栏视角切换；改后只保留这一组）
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

      // 7. **真实发布与责任**（UI-V15-A 时 BLOCKED-B03；B03 落地后可真实复现）
      //
      // ⚠️ 取景口径：1440×900 下 6 张卡片**两行就排完，工作区不滚动**
      //    ⇒ `scrollIntoView` 无效，若直接拍整页会得到与基线帧**逐字节相同**的图
      //    （无任何新增视觉信息，G1 复检看不出「已发布绿标」）。
      //    这里改用**工作区搜索**（真实前端筛选，客户端 code/名称子串匹配），
      //    把三张演示对象提到**首行**：已发布（有发布指针）/ 有责任人（无指针）/
      //    只读演示（无指针）⇒ 「已发布绿标」与「未发布仍是待维护」同屏可比。
      //    卡片级实测在**筛选前**取（筛选后未命中的卡片会离开 DOM）。
      let publishedMetrics: Record<string, unknown> = {};
      await runScenario(
        "published_responsibility",
        "published",
        "1440x900",
        async (page) => {
          publishedMetrics = await measurePublishedAndResponsibility(page);
          const input = page
            .locator('[data-testid="page-header"] input[placeholder]')
            .first();
          await input.fill("演示业务对象");
          await page.waitForTimeout(1500);
          const published = page.locator(
            `[data-testid="ont01-card-item-${PUBLISHED_CODE}"]`,
          );
          if ((await published.count()) === 0) {
            throw new Error(
              `BLOCKED: 筛选后未渲染已发布演示对象卡片 ${PUBLISHED_CODE}（种子未生效或后端未重启）`,
            );
          }
        },
        "真实发布状态（权威发布指针 ⇒ 卡片绿标）与真实责任部门/责任人（搜索「演示业务对象」后置首行）",
        async () => publishedMetrics,
      );

      // 8. **C01 分组视图**（改后新增的取证场景；改前无此功能 ⇒ 改前无对照图）
      //
      // 分组维度由 URL `?group=type|department|user` 驱动（缺省 `none` = 不分组），
      // 工具条亦有「分组」下拉。这里取**责任部门**维度：能同时看到「有责任部门」组
      // 与「未维护」组 ⇒ 直接证明 C01「责任部门 / 责任人独立 + 未维护组」的契约。
      await runScenario(
        "group_view",
        "group",
        "1440x900",
        async (page) => {
          await page.goto(`${V31_PATH}?group=department`, {
            waitUntil: "domcontentloaded",
          });
          await waitForShellReady(page);
          await page.waitForTimeout(1500);
          const groups = page.locator('[data-testid="bizobj-groups"]');
          if ((await groups.count()) === 0) {
            throw new Error(
              "BLOCKED: ?group=department 未渲染分组区（bizobj-groups 缺失）",
            );
          }
        },
        "C01 卡片分组视图（按责任部门分组 ⇒ 有责任部门组 + 未维护组同屏）",
      );

      // 9. 空态（真实搜索无命中）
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

      // 9. 暗色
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

      // 10. 英文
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

      // 11. 移动端开关菜单展开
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

        // DEV-18 补测（#400）：/object-workbench 的「新建对象并建模」入口按
        // **admin 闸门**收口 ⇒ 只读身份不应看到该写入口。
        // 这是改后才有的验收点（改前无此闸门）⇒ 作为**追加**场景，不进并排页的 20 行。
        const workbenchContext = await createViewportContext(
          browser,
          { ...env, username: viewerUser, password: viewerPassword },
          viewer.storageState,
          parseViewport("1440x900"),
        );
        const workbenchPage = await workbenchContext.newPage();
        try {
          await workbenchPage.goto("/object-workbench", {
            waitUntil: "domcontentloaded",
          });
          await workbenchPage.waitForTimeout(2000);
          const workbenchResult = await captureAfter(
            workbenchPage,
            "readonly_workbench",
            "1440x900",
            async () => {
              await workbenchPage.waitForTimeout(500);
            },
            "只读身份的对象工作台页（#400：建模入口按 admin 闸门收口 ⇒ 应看不到「新建对象并建模」）",
          );
          workbenchResult.metrics = {
            ...(workbenchResult.metrics ?? {}),
            workbench: await probeWorkbenchWriteEntry(workbenchPage),
          };
          scenarios.push({
            scenario: "readonly_workbench",
            ...workbenchResult,
          });
        } catch (error: unknown) {
          scenarios.push({
            scenario: "readonly_workbench",
            viewport: "1440x900",
            status: "failed",
            error: error instanceof Error ? error.message : String(error),
            finalUrl: workbenchPage.url(),
          });
        } finally {
          await workbenchContext.close();
        }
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
