/** Q4-C04 · 二级侧栏不重复渲染采购工作区局部导航（契约 §4.2 步骤 6 / NAV-03 §9）。
 *
 * 背景：NAV-09 曾在二级侧栏登记 `applicationWorkspace` 默认插槽，把
 * `placement=workspace` 采购叶同时渲染到侧栏与工作区页面局部导航 ⇒
 * V04–V06 出现「局部导航重复」（UI-V14 检查点）。本包按契约移除侧栏渲染：
 * - 二级侧栏只渲染 `placement=global` 叶与分组；
 * - workspace 叶仍参与路由匹配、面包屑、中心默认入口与收藏/权限语义；
 * - 局部导航唯一来源 = 工作区页面自身（`ProcurementWorkspace`）。
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor } from "@testing-library/react";

import { DEFAULT_NAVIGATION_SLOTS } from "../navigation/navigationSlots";
import { useAuthStore } from "../stores/authStore";
import { useHomeFavoritesStore } from "../stores/homeFavoritesStore";
import { useLayoutStore } from "../stores/layoutStore";
import { useThemeStore } from "../stores/themeStore";
import { clearNavigationPreferences } from "../navigation/navigationPreferences";
import { resetUnsavedChangesGuard } from "../navigation/unsavedChangesGuard";
import { loadNavFixture } from "./navTestFixtures";
import {
  PageProbe,
  originalMatchMedia,
  railCenter,
  renderShell,
} from "./navShellHelpers";

const navMock = vi.hoisted(() => vi.fn());
const legacyMock = vi.hoisted(() => vi.fn());
vi.mock("../api/menuConfig", () => ({
  fetchNavigationConfig: navMock,
  fetchMenuConfig: legacyMock,
}));

const homeApi = vi.hoisted(() => ({
  fetchHomeFavorites: vi.fn().mockResolvedValue([]),
  saveHomeFavorites: vi.fn().mockImplementation(async (codes: string[]) => codes),
}));
vi.mock("../api/home", () => homeApi);
vi.mock("../components/MessageBell", () => ({ default: () => null }));

function procurementWithHome() {
  return {
    ...loadNavFixture("procurement"),
    utilities: [loadNavFixture("business").utilities[0]],
  };
}

describe("Q4-C04 二级侧栏 workspace 叶不重复渲染", () => {
  beforeEach(() => {
    navMock.mockReset();
    legacyMock.mockReset();
    navMock.mockResolvedValue(procurementWithHome());
    legacyMock.mockResolvedValue({ version: "0", sections: [] });
    homeApi.fetchHomeFavorites.mockReset().mockResolvedValue([]);
    homeApi.saveHomeFavorites
      .mockReset()
      .mockImplementation(async (codes: string[]) => codes);
    localStorage.clear();
    resetUnsavedChangesGuard();
    useThemeStore.setState({ isDark: false });
    useLayoutStore.setState({ sidebarMode: "auto" });
    useAuthStore.setState({ token: "t", user: { id: 1, username: "u1" } as never });
    useHomeFavoritesStore.getState().reset();
  });

  afterEach(() => {
    Object.defineProperty(window, "matchMedia", {
      writable: true,
      configurable: true,
      value: originalMatchMedia,
    });
    clearNavigationPreferences();
    resetUnsavedChangesGuard();
    useHomeFavoritesStore.getState().reset();
  });

  it("默认插槽不再登记 applicationWorkspace（局部导航只由工作区页面渲染）", () => {
    expect(Object.keys(DEFAULT_NAVIGATION_SLOTS)).not.toContain(
      "applicationWorkspace",
    );
  });

  it("采购工作区叶不出现在二级侧栏，也不渲染占位/假入口", async () => {
    renderShell({ path: "/procurement/chase", slots: DEFAULT_NAVIGATION_SLOTS });
    await waitFor(() => expect(railCenter("center.app")).not.toBeNull());
    expect(railCenter("center.app")?.getAttribute("aria-current")).toBe("page");

    const secondary = screen.getByTestId("center-secondary");
    // 二级侧栏内没有任何 workspace 叶节点（也不出现占位文案）
    expect(
      secondary.querySelector('[data-nav-item^="item.procurement"]'),
    ).toBeNull();
    expect(screen.queryByTestId("application-workspace-slot")).toBeNull();
    expect(screen.queryByTestId("workspace-slot-placeholder")).toBeNull();
    // 路由匹配与面包屑仍成立（workspace 叶仍参与路由真值）
    expect(screen.getByTestId("center-breadcrumb").textContent).toContain("采购协同");
    expect(screen.getByTestId("page-path").textContent).toBe("/procurement/chase");
    expect(PageProbe).toBeDefined();
  });

  it("存在 global 叶的中心（应用中心）仍只渲染 global 叶，不混入 workspace 叶", async () => {
    const fixture = loadNavFixture("procurement");
    navMock.mockResolvedValue({
      ...fixture,
      centers: fixture.centers.map((center) => ({
        ...center,
        children: [
          ...center.children,
          {
            kind: "page",
            code: "item.aiApplications",
            labelKey: "AI 应用管理",
            path: "/admin/ai-applications",
            placement: "global",
            sortOrder: 1,
            presentations: [],
            canonical: true,
            presentationId: "item.aiApplications#global",
          } as never,
        ],
      })),
    });
    renderShell({ path: "/admin/ai-applications", slots: DEFAULT_NAVIGATION_SLOTS });
    await waitFor(() =>
      expect(
        screen.getByTestId("center-secondary").querySelector(
          '[data-nav-item="item.aiApplications"]',
        ),
      ).not.toBeNull(),
    );
    expect(
      screen.getByTestId("center-secondary").querySelector(
        '[data-nav-item^="item.procurement"]',
      ),
    ).toBeNull();
  });
});
