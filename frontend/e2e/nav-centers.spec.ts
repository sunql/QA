/**
 * NAV-08 · 七大中心三级导航浏览器验收用例（Playwright，浏览器层自包含 mock）。
 *
 * 覆盖任务书 D 主责项：
 *  - 五档视口（1920×1080 / 1440×900 / 1280×800 / 1024×768 / 390×844）下的
 *    七中心一级轨 + 二级侧栏 + 三级叶子、选中态、滚动与无横向溢出；
 *  - 1024 图标轨浮层与键盘焦点往返（Esc 恢复焦点、Enter/Space 展开分组）；
 *  - 390 Drawer 完整入口（全部授权中心可切换、分组可展开、选中叶子跳转）；
 *  - 路由高亮：旧书签、query 页签深链、重定向、详情内页、未知/未授权不高亮；
 *  - 旧收藏（以旧叶 code 为键的星标与 PUT 全量保存）；
 *  - 数据中心双视角切换与单视角隐藏切换器；
 *  - 空授权空态、5xx/网络错误显式错误态 + 重试（不静默回退旧壳）；
 *  - 404（ENABLE_NAV_CENTERS 关闭）回退旧壳与旧接口。
 *
 * ⚠️ 本 spec 在浏览器层拦截 /api/v1（不连真实后端/DB，不造生产数据）：
 *  - 导航响应优先读取仓库冻结样本 `docs/nav/fixtures/navigation.*.json`；
 *  - 七中心场景直接由 `docs/nav/menu-map.json` 推导可见叶/分组/中心（合成渲染）；
 *  - 真实环境（真实账号/真实库/真实多身份与真实浏览器截图）不在本 spec 自包含
 *    范围内，按 `docs/nav/evidence/NAV-08.md` 的阻塞/待验清单另行复跑。
 *
 * 运行：`npx playwright test -c e2e/nav-centers.playwright.config.ts`
 * （专用端口 5175，避开共享 docker 栈占用的 5173；不改根配置）。
 */
import { expect, test } from "@playwright/test";

import {
  assertNoHorizontalOverflow,
  bootstrap,
  buildDualPerspectiveNav,
  buildSevenCentersNav,
  fulfillJson,
  loadFixture,
  loginAsMock,
  shellRoot,
} from "./support/navCentersMock";

const VIEWPORTS = [
  { name: "1920×1080", width: 1920, height: 1080 },
  { name: "1440×900", width: 1440, height: 900 },
  { name: "1280×800", width: 1280, height: 800 },
] as const;

// =============================================================================
// 1. 三档桌面视口：三栏常驻、七中心三级导航、选中态、分组折叠、无溢出
// =============================================================================

for (const viewport of VIEWPORTS) {
  test(`三栏布局 ${viewport.name}：七中心轨、三级导航与选中态`, async ({ page }) => {
    await page.setViewportSize({ width: viewport.width, height: viewport.height });
    await loginAsMock(page);
    await bootstrap(page);

    await page.goto("/business-objects");

    await expect(shellRoot(page)).toHaveAttribute("data-mode", "expanded");
    const rail = page.getByTestId("center-rail");
    await expect(rail).toBeVisible();

    const railCodes = await page
      .locator("[data-rail-center]")
      .evaluateAll((nodes) =>
        nodes.map((node) => (node as HTMLElement).dataset.railCenter ?? ""),
      );
    expect(railCodes).toEqual([
      "center.qa",
      "center.app",
      "center.knowledge",
      "center.data",
      "center.ops",
      "center.security",
      "center.system",
    ]);

    // 一级轨选中态：数据中心（中心名 + aria-current + data-active）
    const dataCenter = page.locator('[data-rail-center="center.data"]');
    await expect(dataCenter).toHaveAttribute("aria-current", "page");
    await expect(dataCenter).toHaveAttribute("data-active", "true");
    await expect(dataCenter).toHaveAttribute("aria-label", "数据中心");
    await expect(page.locator('[data-rail-center][aria-current="page"]')).toHaveCount(1);

    // 二级侧栏：当前中心标题 + 分组展开 + 叶子选中
    const secondary = page.getByTestId("center-secondary");
    await expect(secondary).toBeVisible();
    await expect(secondary).toHaveAttribute("data-center", "center.data");
    await expect(page.getByTestId("center-secondary-title")).toHaveText("数据中心");

    const activeGroup = page.locator(
      '[data-nav-group="group.data.business.architecture"]',
    );
    await expect(activeGroup).toHaveAttribute("aria-expanded", "true");
    await expect(activeGroup).toHaveAttribute("aria-controls", "center-nav-group-group.data.business.architecture");

    const activeLeaf = page.locator('[data-nav-item="item.businessObjects"]');
    await expect(activeLeaf).toBeVisible();
    await expect(activeLeaf).toHaveAttribute("aria-current", "page");
    await expect(activeLeaf).toContainText("业务对象");

    // 三级层级一致：面包屑 中心 / 分组 / 叶子
    const breadcrumb = page.getByTestId("center-breadcrumb");
    await expect(breadcrumb).toBeVisible();
    await expect(breadcrumb.locator('[data-breadcrumb-kind="center"]')).toHaveText("数据中心");
    await expect(breadcrumb.locator('[data-breadcrumb-kind="group"]')).toHaveText("业务架构");
    const crumbLeaf = breadcrumb.locator('[data-breadcrumb-kind="leaf"]');
    await expect(crumbLeaf).toHaveText("业务对象");
    await expect(crumbLeaf).toHaveAttribute("aria-current", "page");

    // 分组可折叠/展开（aria-expanded + 叶子隐藏），展开动作不改变路由
    await activeGroup.click();
    await expect(activeGroup).toHaveAttribute("aria-expanded", "false");
    await expect(activeLeaf).toHaveCount(0);
    await expect(page).toHaveURL(/\/business-objects$/);
    await activeGroup.click();
    await expect(activeGroup).toHaveAttribute("aria-expanded", "true");
    await expect(activeLeaf).toBeVisible();

    // 主区独立滚动容器存在 + 页面无横向溢出
    const scroll = page.getByTestId("center-workspace-scroll");
    await expect(scroll).toBeVisible();
    const overflowY = await scroll.evaluate((el) => getComputedStyle(el).overflowY);
    expect(["auto", "scroll"]).toContain(overflowY);
    await assertNoHorizontalOverflow(page);
  });
}

// =============================================================================
// 2. 1024×768：图标轨 + 浮层、键盘焦点往返与键盘操作
// =============================================================================

test("1024×768：图标轨浮层、Tab 顺序、Esc 恢复焦点与 Enter/Space 键盘操作", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1024, height: 768 });
  await loginAsMock(page);
  await bootstrap(page);

  await page.goto("/business-objects");
  await expect(shellRoot(page)).toHaveAttribute("data-mode", "rail");
  await expect(page.getByTestId("center-rail")).toBeVisible();
  await expect(page.getByTestId("center-secondary")).toHaveCount(0);
  await expect(page.getByTestId("center-flyout")).toHaveCount(0);

  // Tab 顺序：一级轨相邻中心依次可达
  const dataCenterTrigger = page.locator('[data-rail-center="center.data"]');
  await dataCenterTrigger.focus();
  await expect(dataCenterTrigger).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(page.locator('[data-rail-center="center.ops"]')).toBeFocused();

  // 点击当前中心打开浮层（role=dialog），焦点进入浮层
  await dataCenterTrigger.click();
  const flyout = page.getByTestId("center-flyout");
  await expect(flyout).toBeVisible();
  await expect(flyout).toHaveAttribute("role", "dialog");
  await expect(flyout).toBeFocused();
  await expect(flyout.getByTestId("center-secondary")).toBeVisible();
  await expect(flyout.getByTestId("center-secondary-title")).toHaveText("数据中心");

  // 浮层内的分组可用键盘 Enter/Space 折叠展开（当前分组默认展开）
  const groupHeader = flyout.locator(
    '[data-nav-group="group.data.business.architecture"]',
  );
  await expect(groupHeader).toHaveAttribute("aria-expanded", "true");
  await groupHeader.focus();
  await page.keyboard.press("Enter");
  await expect(groupHeader).toHaveAttribute("aria-expanded", "false");
  await page.keyboard.press("Space");
  await expect(groupHeader).toHaveAttribute("aria-expanded", "true");

  // Esc 关闭浮层并把焦点还给触发按钮
  await page.keyboard.press("Escape");
  await expect(flyout).toHaveCount(0);
  await expect(dataCenterTrigger).toBeFocused();

  // 键盘 Enter 打开浮层 → 键盘选择叶子跳转并关闭浮层
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("center-flyout")).toBeVisible();
  const dataDomainsLeaf = page.locator('[data-nav-item="item.dataDomains"]');
  await dataDomainsLeaf.focus();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/data-domains$/);
  await expect(page.getByTestId("center-flyout")).toHaveCount(0);
  await expect(dataCenterTrigger).toHaveAttribute("aria-current", "page");
  await expect(page.locator('[data-nav-item="item.dataDomains"]')).toHaveCount(0);
  await expect(
    page.getByTestId("center-breadcrumb").locator('[data-breadcrumb-kind="leaf"]'),
  ).toHaveText("数据域");
  await assertNoHorizontalOverflow(page);
});

// =============================================================================
// 3. 390×844：Drawer 完整入口（全部中心 + 分组 + 叶子）与键盘开关
// =============================================================================

test("390×844：Drawer 导航覆盖全部授权中心、分组可展开、选中叶子跳转并关闭", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await loginAsMock(page);
  await bootstrap(page);

  await page.goto("/business-objects");
  await expect(shellRoot(page)).toHaveAttribute("data-mode", "drawer");
  await expect(page.getByTestId("center-rail")).toHaveCount(0);

  // 键盘打开 Drawer（顶栏控件遮挡问题见下一条缺陷回归用例）
  const menuButton = page.getByRole("button", { name: "打开菜单" });
  await expect(menuButton).toBeVisible();
  await menuButton.focus();
  await page.keyboard.press("Enter");

  const mobileNav = page.getByTestId("center-mobile-nav");
  await expect(mobileNav).toBeVisible();
  const mobileCenters = page.locator("[data-mobile-center]");
  await expect(mobileCenters).toHaveCount(7);
  await expect(page.locator('[data-mobile-center="center.data"]')).toHaveAttribute(
    "aria-current",
    "page",
  );

  // 切换中心到配置及运维中心 → 分组可展开 → 选中叶子跳转，Drawer 关闭
  await page.locator('[data-mobile-center="center.ops"]').click();
  await expect(
    mobileNav.getByTestId("center-secondary-title"),
  ).toHaveText("配置及运维中心");
  const opsGroup = mobileNav.locator('[data-nav-group="group.ops.aiServices"]');
  await expect(opsGroup).toBeVisible();
  if ((await opsGroup.getAttribute("aria-expanded")) !== "true") {
    await opsGroup.click();
  }
  await expect(opsGroup).toHaveAttribute("aria-expanded", "true");
  const modelsLeaf = mobileNav.locator('[data-nav-item="item.models"]');
  await expect(modelsLeaf).toBeVisible();
  await modelsLeaf.click();

  await expect(page).toHaveURL(/\/models$/);
  await expect(page.getByTestId("center-mobile-nav")).toBeHidden();
  await expect(
    page.getByTestId("center-breadcrumb").locator('[data-breadcrumb-kind="leaf"]'),
  ).toHaveAttribute("aria-current", "page");

  // 再次打开 Drawer：分组可展开、叶子可访问；Esc 关闭 Drawer
  await menuButton.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("center-mobile-nav")).toBeVisible();
  await page.locator('[data-mobile-center="center.data"]').click();
  const reopenGroup = page
    .getByTestId("center-mobile-nav")
    .locator('[data-nav-group="group.data.business.architecture"]');
  if ((await reopenGroup.getAttribute("aria-expanded")) !== "true") {
    await reopenGroup.click();
  }
  await expect(
    page.locator('[data-nav-item="item.businessObjects"]'),
  ).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByTestId("center-mobile-nav")).toBeHidden();
  await assertNoHorizontalOverflow(page);
});

test("390×844：顶栏「打开菜单」按钮可被指针点击（不被他控件遮挡）", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await loginAsMock(page);
  await bootstrap(page);

  await page.goto("/business-objects");
  await expect(shellRoot(page)).toHaveAttribute("data-mode", "drawer");
  await page.getByRole("button", { name: "打开菜单" }).click({ timeout: 5_000 });
  await expect(page.getByTestId("center-mobile-nav")).toBeVisible();
});

// =============================================================================
// 4. 路由高亮：旧书签 / redirect / query 页签 / 详情内页 / 未知与未授权不高亮
// =============================================================================

test("路由高亮：重定向、query 页签深链、详情内页与旧书签均定位到正确叶子", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await loginAsMock(page);
  await bootstrap(page);

  // 1) query 页签深链：/data-quality?tab=reports → 评估报告
  //    （数据治理分组属技术视角；不带 ?perspective=technical 时按该中心默认业务视角渲染，
  //     该叶子不在当前视角侧栏中 —— 见 docs/nav/contract.md §7.1 与 NAV-09 URL 视角同步）
  await page.goto("/data-quality?tab=reports&perspective=technical");
  await expect(page.locator('[data-nav-item="item.dataQualityReport"]')).toHaveAttribute(
    "aria-current",
    "page",
  );
  await expect(page.locator('[data-rail-center="center.data"]')).toHaveAttribute(
    "aria-current",
    "page",
  );
  await expect(
    page.getByTestId("center-breadcrumb").locator('[data-breadcrumb-kind="group"]'),
  ).toHaveText("数据治理");

  // 2) 已注册重定向：/data-quality/generate → /data-quality?tab=generate（保留 perspective）
  await page.goto("/data-quality/generate?perspective=technical");
  await expect(page).toHaveURL(/\/data-quality\?.*tab=generate$/);
  await expect(
    page.locator('[data-nav-item="item.dataQualityGenerate"]'),
  ).toHaveAttribute("aria-current", "page");

  // 3) 内页映射：规则批量创建归属数据质量主叶（技术视角）
  await page.goto("/data-quality/rules/batch-create?perspective=technical");
  await expect(page.locator('[data-nav-item="item.dataQuality"]')).toHaveAttribute(
    "aria-current",
    "page",
  );

  // 4) 本体页签深链（含 draftKey）归属本体管理叶（技术视角）
  await page.goto("/ontology?tab=drafts&draftKey=nav08-demo&perspective=technical");
  await expect(page.locator('[data-nav-item="item.ontology"]')).toHaveAttribute(
    "aria-current",
    "page",
  );
  await expect(
    page.getByTestId("center-breadcrumb").locator('[data-breadcrumb-kind="leaf"]'),
  ).toHaveText("本体管理");

  // 5) 详情内页：/preview 归属文档叶
  await page.goto("/preview");
  await expect(page.locator('[data-nav-item="item.documents"]')).toHaveAttribute(
    "aria-current",
    "page",
  );
  await expect(page.locator('[data-rail-center="center.knowledge"]')).toHaveAttribute(
    "aria-current",
    "page",
  );

  // 6) 最长路径匹配：/workflow/definitions 优先于 /workflow
  await page.goto("/workflow/definitions");
  await expect(
    page.locator('[data-nav-item="item.workflowDefinitions"]'),
  ).toHaveAttribute("aria-current", "page");

  // 7) 未知路径：不误高亮任何中心/菜单，应用兜底回授权首页
  await page.goto("/nav08-unknown-route");
  await expect(page).toHaveURL(/\/home$/);
  await expect(page.locator('[data-rail-center][aria-current="page"]')).toHaveCount(0);
  await expect(page.locator('[data-nav-item][aria-current="page"]')).toHaveCount(0);
  await expect(
    page.getByTestId("center-breadcrumb").locator('[data-breadcrumb-kind="leaf"]'),
  ).toHaveText("首页");
});

test("未授权/隐藏路径不高亮、不回落父叶或首个菜单", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await loginAsMock(page);
  // 仅业务视角最小样本：树中没有 item.ontology（技术叶）
  await bootstrap(page, { navSteps: [{ status: 200, body: loadFixture("business") }] });

  await page.goto("/ontology");
  await expect(page).toHaveURL(/\/ontology$/);
  await expect(page.locator('[data-rail-center][aria-current="page"]')).toHaveCount(0);
  await expect(page.locator('[data-nav-item][aria-current="page"]')).toHaveCount(0);
  await expect(
    page.getByTestId("center-breadcrumb").locator('[data-breadcrumb-kind="leaf"]'),
  ).toHaveCount(0);
  await expect(page.locator('[data-nav-item="item.ontology"]')).toHaveCount(0);
});

// =============================================================================
// 5. 旧收藏：以旧叶 code 为键的星标，切换走全量覆盖保存
// =============================================================================

test("旧收藏：旧叶 code 星标高亮、点击切换并全量保存，退役码不渲染", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await loginAsMock(page);
  const state = await bootstrap(page, {
    favorites: ["item.businessObjects"],
  });

  await page.goto("/business-objects");
  const activeFavorite = page.locator('[data-nav-favorite="item.businessObjects"]');
  await expect(activeFavorite).toBeVisible();
  await expect(activeFavorite).toHaveAttribute("aria-pressed", "true");
  await expect(activeFavorite).toContainText("★");

  const otherLeaf = page.locator('[data-nav-item="item.dataDomains"]');
  await expect(otherLeaf).toBeVisible();
  const otherFavorite = page.locator('[data-nav-favorite="item.dataDomains"]');
  await expect(otherFavorite).toHaveAttribute("aria-pressed", "false");
  await expect(otherFavorite).toContainText("☆");

  await otherFavorite.click();
  await expect.poll(() => state.favoritePuts.length).toBe(1);
  expect(state.favoritePuts[0]).toEqual([
    "item.businessObjects",
    "item.dataDomains",
  ]);
  await expect(otherFavorite).toHaveAttribute("aria-pressed", "true");

  // 已退役/不在当前导航的旧收藏码不会渲染假星标，也不会导致导航异常
  await page.route("**/api/v1/home/favorites", (route) =>
    fulfillJson(route, 200, {
      codes: ["item.businessObjects", "item.supplier360", "item.reports"],
    }),
  );
  await page.reload();
  await expect(page.locator('[data-nav-favorite="item.businessObjects"]')).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await expect(page.locator('[data-nav-favorite="item.supplier360"]')).toHaveCount(0);
  await expect(page.locator('[data-nav-favorite="item.reports"]')).toHaveCount(0);
  await expect(page.getByTestId("center-secondary")).toBeVisible();
});

// =============================================================================
// 6. 视角切换：双视角默认业务、切换技术/回落、单视角隐藏切换器
// =============================================================================

test("双视角：默认业务、切换技术不重复实体、切回业务保留导航上下文", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await loginAsMock(page);
  await bootstrap(page, {
    navSteps: [{ status: 200, body: buildDualPerspectiveNav() }],
  });

  await page.goto("/business-objects");
  const switcher = page.getByTestId("perspective-switch");
  await expect(switcher).toBeVisible();
  const businessButton = switcher.locator('[data-perspective="business"]');
  const technicalButton = switcher.locator('[data-perspective="technical"]');
  await expect(businessButton).toHaveAttribute("aria-pressed", "true");
  await expect(technicalButton).toHaveAttribute("aria-pressed", "false");
  await expect(
    page.locator('[data-nav-group="group.data.business.architecture"]'),
  ).toBeVisible();
  await expect(page.locator('[data-nav-group="group.data.tech.ingest"]')).toHaveCount(0);
  await expect(page.locator('[data-nav-item="item.businessObjects"]')).toHaveAttribute(
    "aria-current",
    "page",
  );

  // 切到技术视角：当前业务叶不在技术视角 ⇒ 落到技术视角首个有权叶
  await technicalButton.click();
  await expect(technicalButton).toHaveAttribute("aria-pressed", "true");
  await expect(businessButton).toHaveAttribute("aria-pressed", "false");
  await expect(
    page.locator('[data-nav-group="group.data.business.architecture"]'),
  ).toHaveCount(0);
  await expect(page.locator('[data-nav-group="group.data.tech.ingest"]')).toBeVisible();
  await expect(page).toHaveURL(/\/local-import\?perspective=technical$/);
  await expect(page.locator('[data-nav-item="item.localImport"]')).toHaveAttribute(
    "aria-current",
    "page",
  );

  // 切回业务视角：落到业务视角首个有权叶（数据域）
  await businessButton.click();
  await expect(businessButton).toHaveAttribute("aria-pressed", "true");
  await expect(page).toHaveURL(/\/data-domains$/);
  await expect(page.locator('[data-nav-item="item.dataDomains"]')).toHaveAttribute(
    "aria-current",
    "page",
  );
  await expect(page.locator('[data-nav-group="group.data.tech.ingest"]')).toHaveCount(0);
});

test("单视角：不渲染视角切换器，仅显示授权视角分组", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await loginAsMock(page);
  await bootstrap(page, {
    navSteps: [{ status: 200, body: loadFixture("business") }],
  });

  await page.goto("/business-objects");
  await expect(page.getByTestId("center-secondary")).toBeVisible();
  await expect(page.getByTestId("perspective-switch")).toHaveCount(0);
  await expect(
    page.locator('[data-nav-group="group.data.business.architecture"]'),
  ).toBeVisible();
  await expect(
    page.locator('[data-nav-group="group.data.business.metrics"]'),
  ).toBeVisible();
  await expect(page.locator('[data-nav-group="group.data.tech.ingest"]')).toHaveCount(0);
  await expect(page.locator('[data-rail-center="center.data"]')).toHaveAttribute(
    "aria-current",
    "page",
  );
});

// =============================================================================
// 7. 空态 / 错误 / 重试 / 旧壳回退
// =============================================================================

test("空授权：展示空态，不伪造中心/菜单，也不回退旧壳", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await loginAsMock(page);
  const state = await bootstrap(page, {
    navSteps: [{ status: 200, body: loadFixture("empty") }],
  });

  await page.goto("/models");
  await expect(page.getByTestId("center-empty")).toBeVisible();
  await expect(page.getByTestId("center-empty")).toHaveText("暂无授权菜单");
  await expect(page.locator("[data-rail-center]")).toHaveCount(0);
  await expect(page.getByTestId("center-secondary")).toHaveCount(0);
  await expect(page.locator("[data-nav-item]")).toHaveCount(0);
  expect(state.navCalls()).toBeGreaterThanOrEqual(1);
  expect(state.legacyCalls()).toBe(0);
});

test("5xx 错误：显式错误态 + 重试后恢复新壳，不静默回退旧壳", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await loginAsMock(page);
  let failing = true;
  const state = await bootstrap(page, {
    navHandler: () =>
      failing
        ? {
            status: 500,
            body: {
              detail: { code: "NAV_INTERNAL_ERROR", message: "导航服务内部错误" },
            },
          }
        : { status: 200, body: buildSevenCentersNav() },
  });

  await page.goto("/business-objects");
  await expect(page.getByText("菜单加载失败")).toBeVisible();
  const retryButton = page.getByRole("button", { name: /重\s*试/ });
  await expect(retryButton).toBeVisible();
  await expect(page.locator("[data-nav-item]")).toHaveCount(0);
  expect(state.navCalls()).toBeGreaterThanOrEqual(1);
  expect(state.legacyCalls()).toBe(0);

  failing = false;
  await retryButton.click();
  await expect(page.locator('[data-rail-center="center.data"]')).toBeVisible();
  await expect(page.locator('[data-nav-item="item.businessObjects"]')).toHaveAttribute(
    "aria-current",
    "page",
  );
  await expect(page.getByText("菜单加载失败")).toHaveCount(0);
  expect(state.navCalls()).toBeGreaterThanOrEqual(2);
  expect(state.legacyCalls()).toBe(0);
});

test("网络错误：同样进入显式错误态，不回退旧壳", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await loginAsMock(page);
  const state = await bootstrap(page, {
    navSteps: [{ abort: true }],
  });

  await page.goto("/business-objects");
  await expect(page.getByText("菜单加载失败")).toBeVisible();
  await expect(page.getByRole("button", { name: /重\s*试/ })).toBeVisible();
  expect(state.navCalls()).toBeGreaterThanOrEqual(1);
  expect(state.legacyCalls()).toBe(0);
  await expect(page.locator("[data-nav-item]")).toHaveCount(0);
});

test("404 旧壳回退：ENABLE_NAV_CENTERS 关闭时调用旧接口并渲染旧壳与旧收藏", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await loginAsMock(page);
  const state = await bootstrap(page, {
    navSteps: [
      {
        status: 404,
        body: { detail: { code: "NAV_CENTERS_DISABLED", message: "新导航未启用" } },
      },
    ],
    favorites: ["item.chat"],
  });

  await page.goto("/chat");
  await expect(page.locator('[data-rail-section="section.aiAgent"]')).toBeVisible();
  await expect(page.locator('[data-rail-section="section.aiAgent"]')).toHaveAttribute(
    "aria-current",
    "true",
  );
  await expect(page.getByTestId("center-topbar")).toHaveCount(0);
  await expect(page.getByTestId("center-rail")).toHaveCount(0);
  await expect(page.locator('[data-nav-group="section.aiAgent"]')).toHaveAttribute(
    "aria-expanded",
    "true",
  );
  await expect(page.locator('[data-nav-item="item.chat"]')).toBeVisible();

  const favorite = page.locator('[data-nav-favorite="item.chat"]');
  await expect(favorite).toBeVisible();
  await expect(favorite).toHaveAttribute("aria-pressed", "true");

  expect(state.navCalls()).toBeGreaterThanOrEqual(1);
  expect(state.legacyCalls()).toBeGreaterThanOrEqual(1);
});
