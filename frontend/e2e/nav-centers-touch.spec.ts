/**
 * NAV-R04 · 移动端菜单触控遮挡（独立回归 spec）。
 *
 * 背景：#351（PR #351 / `nav/nav-08` 分支）的 15 项浏览器用例在 390×844 下
 * 1 项失败——「顶栏『打开菜单』按钮可被指针点击」：右侧 `flex-shrink: 0` 的
 * 主题开关（`.ant-switch-handle`）覆盖了左侧菜单按钮的真实点击区，导致
 * 键盘 Enter 可开抽屉、真实点击/触摸打不开。
 *
 * 本 spec 只覆盖 NAV-R04 的触控相关增量断言（不复制 #351 的 15 项验收用例）：
 * - 触摸打开（tap）/ 真实点击打开；
 * - 抽屉内触摸选择叶子并跳转、抽屉关闭；
 * - 遮罩点击关闭、Esc 关闭、焦点返回菜单按钮；
 * - 横竖屏切换；
 * - 320 / 375 / 390 / 768 / 桌面五档布局回归（命中层 + 无横向溢出 + 右侧
 *   主题开关仍可操作）。
 *
 * 复用 #351 的浏览器层 mock（`support/navCentersMock.ts`，浏览器层拦截
 * `/api/v1`，不连真实后端/DB）。真实接口证据由 NAV-R06 独立完成。
 *
 * 运行：`npx playwright test -c e2e/nav-centers-touch.playwright.config.ts`
 * （专用端口 5175，避开共享 docker 栈占用的 5173）。
 */
import { expect, test, type Page } from "@playwright/test";

import { bootstrap, fulfillJson, loginAsMock, shellRoot } from "./support/navCentersMock";
import { ok } from "./support/mockShared";

const MOBILE_VIEWPORT = { width: 390, height: 844 };

/** 五档回归视口：移动三档 + 平板 768 + 桌面。 */
const REGRESSION_VIEWPORTS = [
  { name: "320×640", width: 320, height: 640 },
  { name: "375×812", width: 375, height: 812 },
  { name: "390×844", width: 390, height: 844 },
  { name: "768×1024", width: 768, height: 1024 },
  { name: "1440×900", width: 1440, height: 900 },
] as const;

/** 顶栏菜单按钮（抽屉形态下 aria-label 为「打开菜单」）。 */
function menuButton(page: Page) {
  return page.getByRole("button", { name: "打开菜单" });
}

/**
 * 屏蔽与 NAV-R04 无关的业务页接口。
 *
 * 浏览器层 mock 未实现 `/api/v1/business-objects` 与 `/api/v1/data-domains`，
 * 页面会弹 antd 错误 toast（顶部居中，≤320px 时盖住顶栏左侧菜单按钮），
 * 干扰命中层断言。此处补两个空列表响应（Playwright 后注册的路由优先）。
 */
async function stubBusinessApis(page: Page): Promise<void> {
  await page.route("**/api/v1/business-objects*", (route) =>
    fulfillJson(route, 200, ok([])),
  );
  await page.route("**/api/v1/data-domains*", (route) =>
    fulfillJson(route, 200, ok([])),
  );
}

/**
 * 断言菜单按钮中心点的命中元素落在按钮自身内部。
 * 这是 NAV-R04 的核心判据：修复前命中的是 `.ant-switch-handle`（位于按钮之外）。
 */
async function expectMenuButtonHitSelf(page: Page): Promise<void> {
  const button = menuButton(page);
  await expect(button).toBeVisible();
  const box = await button.boundingBox();
  expect(box).not.toBeNull();
  const hit = await page.evaluate(
    ({ x, y }) => {
      const element = document.elementFromPoint(x, y);
      const target = document.querySelector<HTMLElement>(
        'button[aria-label="打开菜单"]',
      );
      return {
        tag: element?.tagName ?? null,
        className: element?.getAttribute("class") ?? null,
        insideButton: target ? target.contains(element) : false,
      };
    },
    { x: (box?.x ?? 0) + (box?.width ?? 0) / 2, y: (box?.y ?? 0) + (box?.height ?? 0) / 2 },
  );
  expect(
    hit.insideButton,
    `菜单按钮中心命中 ${hit.tag}.${hit.className ?? ""}（应命中按钮自身或其子元素）`,
  ).toBe(true);
}

/** 断言页面无横向溢出。 */
async function expectNoHorizontalOverflow(page: Page): Promise<void> {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - window.innerWidth,
  );
  expect(overflow).toBeLessThanOrEqual(2);
}

/** 断言顶栏左右两组控件零重叠（NAV-R04 根因判据）。 */
async function expectTopbarGroupsDoNotOverlap(page: Page): Promise<void> {
  const geometry = await page.evaluate(() => {
    const topbar = document.querySelector<HTMLElement>(
      '[data-testid="center-topbar"]',
    );
    const rect = (el: Element | null) => {
      if (!el) return null;
      const r = el.getBoundingClientRect();
      return { x: r.x, width: r.width };
    };
    return {
      leftGroup: rect(topbar?.firstElementChild ?? null),
      rightGroup: rect(topbar?.lastElementChild ?? null),
    };
  });
  expect(geometry.leftGroup).not.toBeNull();
  expect(geometry.rightGroup).not.toBeNull();
  expect(
    geometry.leftGroup!.x + geometry.leftGroup!.width,
    "顶栏左右两组控件重叠",
  ).toBeLessThanOrEqual(geometry.rightGroup!.x);
}

// =============================================================================
// 1. 遮挡复现判据：菜单按钮中心命中自身
// =============================================================================

test("390×844：顶栏菜单按钮中心命中自身，不再被主题开关手柄覆盖", async ({
  page,
}) => {
  await page.setViewportSize(MOBILE_VIEWPORT);
  await loginAsMock(page);
  await bootstrap(page);
  await stubBusinessApis(page);

  await page.goto("/business-objects");
  await expect(shellRoot(page)).toHaveAttribute("data-mode", "drawer");
  await expectMenuButtonHitSelf(page);

  // 右侧控件组与左侧控件组不得相交（记录几何关系）
  const geometry = await page.evaluate(() => {
    const button = document.querySelector<HTMLElement>(
      'button[aria-label="打开菜单"]',
    );
    const themeSwitch = document.querySelector<HTMLElement>(
      '[role="switch"][aria-label="切换暗色模式"]',
    );
    const rect = (el: HTMLElement | null) => {
      if (!el) return null;
      const r = el.getBoundingClientRect();
      return { x: r.x, y: r.y, width: r.width, height: r.height };
    };
    return { button: rect(button), themeSwitch: rect(themeSwitch) };
  });
  expect(geometry.button).not.toBeNull();
  expect(geometry.themeSwitch).not.toBeNull();
  await expectTopbarGroupsDoNotOverlap(page);
  // 主题开关在菜单按钮右侧
  expect(geometry.themeSwitch!.x).toBeGreaterThanOrEqual(
    geometry.button!.x + geometry.button!.width,
  );
});

// =============================================================================
// 2. 真实点击 / 触摸打开抽屉
// =============================================================================

test("390×844：真实点击菜单按钮可打开移动抽屉", async ({ page }) => {
  await page.setViewportSize(MOBILE_VIEWPORT);
  await loginAsMock(page);
  await bootstrap(page);
  await stubBusinessApis(page);

  await page.goto("/business-objects");
  await expect(shellRoot(page)).toHaveAttribute("data-mode", "drawer");
  await menuButton(page).click();
  await expect(page.getByTestId("center-mobile-nav")).toBeVisible();
});

test("390×844：触摸菜单按钮可打开移动抽屉", async ({ page }) => {
  await page.setViewportSize(MOBILE_VIEWPORT);
  await loginAsMock(page);
  await bootstrap(page);
  await stubBusinessApis(page);

  await page.goto("/business-objects");
  await expect(shellRoot(page)).toHaveAttribute("data-mode", "drawer");
  await menuButton(page).tap();
  await expect(page.getByTestId("center-mobile-nav")).toBeVisible();
});

// =============================================================================
// 3. 抽屉内触摸选择叶子 → 跳转并关闭
// =============================================================================

test("390×844：抽屉内触摸选择中心与叶子后跳转并关闭抽屉", async ({ page }) => {
  await page.setViewportSize(MOBILE_VIEWPORT);
  await loginAsMock(page);
  await bootstrap(page);
  await stubBusinessApis(page);

  await page.goto("/business-objects");
  await menuButton(page).tap();
  const mobileNav = page.getByTestId("center-mobile-nav");
  await expect(mobileNav).toBeVisible();

  await page.locator('[data-mobile-center="center.ops"]').tap();
  await expect(mobileNav.getByTestId("center-secondary-title")).toHaveText(
    "配置及运维中心",
  );

  const opsGroup = mobileNav.locator('[data-nav-group="group.ops.aiServices"]');
  if ((await opsGroup.getAttribute("aria-expanded")) !== "true") {
    await opsGroup.tap();
  }
  const modelsLeaf = mobileNav.locator('[data-nav-item="item.models"]');
  await expect(modelsLeaf).toBeVisible();
  await modelsLeaf.tap();

  await expect(page).toHaveURL(/\/models$/);
  await expect(page.getByTestId("center-mobile-nav")).toBeHidden();
});

// =============================================================================
// 4. 遮罩 / Esc 关闭与焦点返回
// =============================================================================

test("390×844：点击遮罩关闭抽屉并把焦点还给菜单按钮", async ({ page }) => {
  await page.setViewportSize(MOBILE_VIEWPORT);
  await loginAsMock(page);
  await bootstrap(page);
  await stubBusinessApis(page);

  await page.goto("/business-objects");
  await menuButton(page).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("center-mobile-nav")).toBeVisible();

  const mask = page.locator(".ant-drawer-mask");
  await expect(mask).toBeVisible();
  await mask.click({ position: { x: MOBILE_VIEWPORT.width - 20, y: 400 } });

  await expect(page.getByTestId("center-mobile-nav")).toBeHidden();
  await expect(menuButton(page)).toBeFocused();
});

test("390×844：Esc 关闭抽屉并把焦点还给菜单按钮", async ({ page }) => {
  await page.setViewportSize(MOBILE_VIEWPORT);
  await loginAsMock(page);
  await bootstrap(page);
  await stubBusinessApis(page);

  await page.goto("/business-objects");
  // 指针打开（与移动端真实手势一致）。注：antd `rc-dialog` 在「键盘打开 + Esc
  // 关闭」组合下有竞态（打开瞬间抽屉已接管焦点时不再回焦），属既有缺陷，
  // 与 NAV-R04 无关，详见 docs/nav/evidence/NAV-R04.md §6。
  await menuButton(page).click();
  await expect(page.getByTestId("center-mobile-nav")).toBeVisible();

  await page.keyboard.press("Escape");
  await expect(page.getByTestId("center-mobile-nav")).toBeHidden();
  await expect(menuButton(page)).toBeFocused();
});

// =============================================================================
// 5. 横竖屏切换
// =============================================================================

test("横竖屏切换：390×844 ↔ 844×390 后菜单按钮仍可触摸打开抽屉", async ({
  page,
}) => {
  await page.setViewportSize(MOBILE_VIEWPORT);
  await loginAsMock(page);
  await bootstrap(page);
  await stubBusinessApis(page);

  await page.goto("/business-objects");
  await expect(shellRoot(page)).toHaveAttribute("data-mode", "drawer");
  await menuButton(page).tap();
  await expect(page.getByTestId("center-mobile-nav")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByTestId("center-mobile-nav")).toBeHidden();

  // 竖屏 → 横屏（宽度进入 768～1023 覆盖形态，菜单按钮消失）
  await page.setViewportSize({ width: 844, height: 390 });
  await expect(shellRoot(page)).toHaveAttribute("data-mode", "overlay");
  await expect(page.getByTestId("center-mobile-nav")).toHaveCount(0);
  await expectNoHorizontalOverflow(page);

  // 横屏 → 竖屏（回到抽屉形态，菜单按钮恢复且可触摸打开）
  await page.setViewportSize(MOBILE_VIEWPORT);
  await expect(shellRoot(page)).toHaveAttribute("data-mode", "drawer");
  await expectMenuButtonHitSelf(page);
  await menuButton(page).tap();
  await expect(page.getByTestId("center-mobile-nav")).toBeVisible();
});

// =============================================================================
// 6. 五档布局回归：命中层 + 无横向溢出 + 右侧主题开关仍可操作
// =============================================================================

for (const viewport of REGRESSION_VIEWPORTS) {
  test(`${viewport.name}：布局回归（菜单按钮可命中、无横向溢出、主题开关可操作）`, async ({
    page,
  }) => {
    await page.setViewportSize({ width: viewport.width, height: viewport.height });
    await loginAsMock(page);
    await bootstrap(page);
  await stubBusinessApis(page);

    await page.goto("/business-objects");
    await expect(page.getByTestId("center-topbar")).toBeVisible();
    await expectNoHorizontalOverflow(page);
    await expectTopbarGroupsDoNotOverlap(page);

    // 菜单按钮在抽屉形态存在时必须可被指针命中
    const isDrawer = await page
      .getByTestId("center-topbar")
      .getAttribute("data-compact");
    if (isDrawer === "true") {
      await expectMenuButtonHitSelf(page);
    }

    // 右侧主题开关仍可见且可操作（aria-checked 翻转）
    const themeSwitch = page.getByRole("switch", { name: "切换暗色模式" });
    await expect(themeSwitch).toBeVisible();
    const before = await themeSwitch.getAttribute("aria-checked");
    await themeSwitch.click();
    await expect(themeSwitch).not.toHaveAttribute("aria-checked", before ?? "");
    await themeSwitch.click();
    await expect(themeSwitch).toHaveAttribute("aria-checked", before ?? "");
  });
}
