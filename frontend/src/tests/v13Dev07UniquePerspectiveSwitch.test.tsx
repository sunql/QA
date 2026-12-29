/**
 * DEV-07 · 双视角只保留一组视角切换器。
 *
 * 偏差证据：docs/nav/evidence/UI-V15-A-before.md §5.3 第 21 行（实拍两组切换器：
 * 二级栏顶部 `perspective-switch` 203×29 + 页头右侧 `nav05-perspective-switcher` 160×32）。
 *
 * 取舍依据（UI-V04 任务书 §3.3「七中心样板只在导航提供切换」/ §5「双权限恰一处」）：
 * 二级栏导航是**全部视口 + 全部数据中心叶子**都存在的唯一视角切换入口
 * （宽屏=二级栏列，1024–1279=图标轨浮层，<768=抽屉导航）；
 * 页内入口只挂在 6 个页面，数据接入/血缘/语义映射/数据质量等叶子根本没有页内入口。
 * ⇒ 保留二级栏一组；页内在七中心壳内让位，旧壳/独立挂载仍保留页内入口。
 *
 * 覆盖：
 * - 七中心壳：页内切换器不渲染，页面里只剩二级栏一组；
 * - 非七中心壳（页内独立挂载）：页内入口保留；
 * - 单视角：零处；
 * - 保留的那组仍能切换视角并驱动真实叶码集合（业务 → 技术）；
 * - 页内脏表单守卫不丢：切换视角先弹「未保存确认」，取消不切换、确认才切；
 * - 二级栏视角按钮不再截断英文标签（CSS 守卫）。
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route } from "react-router-dom";

import { resetUnsavedChangesGuard } from "../navigation/unsavedChangesGuard";
import { DataPerspectiveProvider } from "../pages/data-perspective/DataPerspectiveContext";
import type { NavigationResponse } from "../pages/data-perspective/dataPerspective";
import PerspectiveSwitcher from "../pages/data-perspective/PerspectiveSwitcher";
import { useAuthStore } from "../stores/authStore";
import { useLayoutStore } from "../stores/layoutStore";
import { useThemeStore } from "../stores/themeStore";

import {
  dualPerspectiveNav,
  loadNavFixture as loadFixture,
  originalMatchMedia,
  renderShell,
  setViewport,
  waitForCenterData,
} from "./navShellHelpers";

const navMock = vi.hoisted(() => vi.fn());
const legacyMock = vi.hoisted(() => vi.fn());
vi.mock("../api/menuConfig", () => ({
  fetchNavigationConfig: navMock,
  fetchMenuConfig: legacyMock,
}));

const homeApiMock = vi.hoisted(() => ({
  fetchHomeFavorites: vi.fn().mockResolvedValue([]),
  saveHomeFavorites: vi.fn().mockResolvedValue(undefined),
}));
vi.mock("../api/home", () => homeApiMock);
vi.mock("../components/MessageBell", () => ({
  default: () => null,
}));

const HERE = __dirname;
const FIXTURE_DIR = resolve(HERE, "../../../docs/nav/fixtures");

/** 业务 + 技术两个视角合并的双视角导航响应（页内独立挂载用）。 */
function buildDualNavigationResponse(): NavigationResponse {
  const business = JSON.parse(
    readFileSync(resolve(FIXTURE_DIR, "navigation.business.json"), "utf-8"),
  ) as NavigationResponse;
  const technical = JSON.parse(
    readFileSync(resolve(FIXTURE_DIR, "navigation.technical.json"), "utf-8"),
  ) as NavigationResponse;
  const center = business.centers[0];
  const techCenter = technical.centers[0];
  return {
    ...business,
    centers: [
      {
        ...center,
        perspectives: ["business", "technical"],
        defaultPerspective: "business",
        children: [...center.children, ...techCenter.children].sort(
          (a, b) => a.sortOrder - b.sortOrder,
        ),
      },
    ],
  };
}

/** 页内视角切换器（业务对象页等页面挂在页头 actions 上的那一个）。 */
function PageWithInPageSwitcher(props: { isDirty?: () => boolean }): JSX.Element {
  return (
    <div>
      <PerspectiveSwitcher isDirty={props.isDirty} />
    </div>
  );
}

function countPerspectiveSwitchers(): number {
  return document.querySelectorAll(
    '[data-testid="perspective-switch"], [data-testid="nav05-perspective-switcher"]',
  ).length;
}

describe("DEV-07 · 双视角只保留一组视角切换器", () => {
  beforeEach(() => {
    navMock.mockReset();
    legacyMock.mockReset();
    homeApiMock.fetchHomeFavorites.mockReset().mockResolvedValue([]);
    homeApiMock.saveHomeFavorites.mockReset().mockResolvedValue(undefined);
    localStorage.clear();
    resetUnsavedChangesGuard();
    setViewport(null);
    useThemeStore.setState({ isDark: false });
    useLayoutStore.setState({ sidebarMode: "auto" });
    useAuthStore.setState({ token: null, user: { id: 1, username: "u1" } as never });
    navMock.mockResolvedValue(loadFixture("business"));
    legacyMock.mockResolvedValue({ version: "0", sections: [] });
  });

  afterEach(() => {
    Object.defineProperty(window, "matchMedia", {
      writable: true,
      configurable: true,
      value: originalMatchMedia,
    });
    resetUnsavedChangesGuard();
  });

  it("七中心壳：页内切换器让位，页面上只剩二级栏一组", async () => {
    navMock.mockResolvedValue(dualPerspectiveNav());
    renderShell({
      path: "/business-objects",
      extraRoutes: (
        <Route
          path="business-objects"
          element={<PageWithInPageSwitcher />}
        />
      ),
    });
    await waitForCenterData();
    await waitFor(() =>
      expect(screen.getByTestId("perspective-switch")).toBeInTheDocument(),
    );
    // 页内那组在七中心壳内不再渲染
    expect(screen.queryByTestId("nav05-perspective-switcher")).toBeNull();
    expect(countPerspectiveSwitchers()).toBe(1);
  });

  it("非七中心壳（页内独立挂载）：页内入口保留", () => {
    render(
      <MemoryRouter initialEntries={["/business-objects?perspective=business"]}>
        <DataPerspectiveProvider navigation={buildDualNavigationResponse()}>
          <PerspectiveSwitcher />
        </DataPerspectiveProvider>
      </MemoryRouter>,
    );
    expect(screen.getByTestId("nav05-perspective-switcher")).toBeInTheDocument();
    expect(screen.queryByTestId("perspective-switch")).toBeNull();
  });

  it("单视角：两处都不渲染（零处）", async () => {
    navMock.mockResolvedValue(loadFixture("technical"));
    renderShell({
      path: "/local-import",
      extraRoutes: (
        <Route path="local-import" element={<PageWithInPageSwitcher />} />
      ),
    });
    await waitForCenterData();
    await waitFor(() =>
      expect(screen.getByTestId("center-secondary")).toBeInTheDocument(),
    );
    expect(countPerspectiveSwitchers()).toBe(0);
  });

  it("保留的那组仍能切换视角并驱动真实叶码集合", async () => {
    navMock.mockResolvedValue(dualPerspectiveNav());
    const user = userEvent.setup();
    renderShell({
      path: "/business-objects",
      extraRoutes: (
        <Route path="business-objects" element={<PageWithInPageSwitcher />} />
      ),
    });
    await waitForCenterData();
    const switcher = await screen.findByTestId("perspective-switch");
    // 业务视角：业务分组可见、技术分组不可见
    await waitFor(() =>
      expect(
        document.querySelector('[data-nav-group="group.data.business.architecture"]'),
      ).not.toBeNull(),
    );
    expect(
      document.querySelector('[data-nav-group="group.data.tech.ingest"]'),
    ).toBeNull();

    await user.click(
      within(switcher).getByRole("button", { name: "技术视角" }),
    );
    await waitFor(() =>
      expect(
        document.querySelector('[data-nav-group="group.data.tech.ingest"]'),
      ).not.toBeNull(),
    );
    expect(
      document.querySelector('[data-nav-group="group.data.business.architecture"]'),
    ).toBeNull();
    expect(countPerspectiveSwitchers()).toBe(1);
  });

  it("页内脏表单守卫不丢：切换视角先确认，取消不切换、确认才切", async () => {
    navMock.mockResolvedValue(dualPerspectiveNav());
    const user = userEvent.setup();
    renderShell({
      path: "/business-objects",
      extraRoutes: (
        <Route
          path="business-objects"
          element={<PageWithInPageSwitcher isDirty={() => true} />}
        />
      ),
    });
    await waitForCenterData();
    const switcher = await screen.findByTestId("perspective-switch");
    const techButton = within(switcher).getByRole("button", { name: "技术视角" });

    await user.click(techButton);
    const dialog = await screen.findByRole("dialog");
    expect(dialog).toHaveTextContent("有未保存的修改");
    // 取消 ⇒ 视角不变（仍是业务视角）
    await user.click(screen.getByRole("button", { name: /留在当前视角/ }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(
      within(screen.getByTestId("perspective-switch")).getByRole("button", {
        name: "业务视角",
      }),
    ).toHaveAttribute("aria-pressed", "true");

    // 再切 ⇒ 确认 ⇒ 视角切换
    await user.click(techButton);
    await screen.findByRole("dialog");
    await user.click(screen.getByRole("button", { name: /继续切换/ }));
    await waitFor(() =>
      expect(
        within(screen.getByTestId("perspective-switch")).getByRole("button", {
          name: "技术视角",
        }),
      ).toHaveAttribute("aria-pressed", "true"),
    );
  });

  it("无未保存修改时直接切换（不弹确认）", async () => {
    navMock.mockResolvedValue(dualPerspectiveNav());
    const user = userEvent.setup();
    renderShell({
      path: "/business-objects",
      extraRoutes: (
        <Route
          path="business-objects"
          element={<PageWithInPageSwitcher isDirty={() => false} />}
        />
      ),
    });
    await waitForCenterData();
    const switcher = await screen.findByTestId("perspective-switch");
    await user.click(
      within(switcher).getByRole("button", { name: "技术视角" }),
    );
    expect(screen.queryByRole("dialog")).toBeNull();
    await waitFor(() =>
      expect(
        within(screen.getByTestId("perspective-switch")).getByRole("button", {
          name: "技术视角",
        }),
      ).toHaveAttribute("aria-pressed", "true"),
    );
  });

  it("二级栏视角按钮不再截断英文标签（CSS 守卫）", () => {
    const css = readFileSync(
      resolve(HERE, "../components/layout/centers.module.css"),
      "utf-8",
    );
    expect(css).toMatch(/\.perspectiveSwitch\s*\{[^}]*flex-wrap:\s*wrap/);
    expect(css).toMatch(/\.perspectiveButton\s*\{[^}]*min-width:\s*max-content/);
  });
});
