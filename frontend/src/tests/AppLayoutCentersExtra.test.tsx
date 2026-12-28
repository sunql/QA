/** NAV-03：七中心外壳补充交互（顶栏/面包屑/根路径落地/浮层视角/旧壳回退交互）。 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { VIEWPORT_QUERIES } from "../hooks/useResponsiveLayout";
import { useAuthStore } from "../stores/authStore";
import { useLayoutStore } from "../stores/layoutStore";
import { useThemeStore } from "../stores/themeStore";
import { resetUnsavedChangesGuard } from "../navigation/unsavedChangesGuard";
import { clearNavigationPreferences } from "../navigation/navigationPreferences";
import { loadNavFixture } from "./navTestFixtures";

import {
  dualPerspectiveNav,
  httpError,
  leaf,
  navGroup,
  navItem,
  originalMatchMedia,
  railCenter,
  renderShell,
  setViewport,
} from "./navShellHelpers";
const navMock = vi.hoisted(() => vi.fn());
const legacyMock = vi.hoisted(() => vi.fn());
vi.mock("../api/menuConfig", () => ({
  fetchNavigationConfig: navMock,
  fetchMenuConfig: legacyMock,
}));
const homeApiMock = vi.hoisted(() => ({
  fetchHomeFavorites: vi.fn().mockResolvedValue([]),
  saveHomeFavorites: vi.fn().mockImplementation((codes: string[]) => Promise.resolve(codes)),
}));
vi.mock("../api/home", () => homeApiMock);
vi.mock("../components/MessageBell", () => ({
  default: () => null,
}));

describe("AppLayout 七中心外壳补充交互", () => {
  beforeEach(() => {
    navMock.mockReset();
    legacyMock.mockReset();
    localStorage.clear();
    resetUnsavedChangesGuard();
    setViewport(null);
    useThemeStore.setState({ isDark: false });
    useLayoutStore.setState({ sidebarMode: "auto" });
    useAuthStore.setState({ token: null, user: { id: 1, username: "u1" } as never });
    navMock.mockResolvedValue(loadNavFixture("business"));
    legacyMock.mockResolvedValue({ version: "0", sections: [] });
  });

  afterEach(() => {
    Object.defineProperty(window, "matchMedia", {
      writable: true,
      configurable: true,
      value: originalMatchMedia,
    });
    resetUnsavedChangesGuard();
    clearNavigationPreferences();
  });

  it("顶栏与面包屑交互：个人菜单切主题、品牌回首页（无冗余首页快捷）、面包屑中心返回、根路径默认落地", async () => {
    const user = userEvent.setup();
    renderShell({ path: "/business-objects" });
    await waitFor(() => expect(navItem("item.businessObjects")).not.toBeNull());

    const centerCrumb = document.querySelector<HTMLElement>(
      '[data-breadcrumb-kind="center"]',
    );
    expect(centerCrumb).not.toBeNull();
    await user.click(centerCrumb!);
    await waitFor(() =>
      expect(screen.getByTestId("page-path").textContent).toBe("/business-objects"),
    );

    // 宽屏顶栏精简：没有顶层主题开关与冗余首页快捷；主题在个人菜单中切换。
    expect(screen.queryByRole("switch")).toBeNull();
    expect(screen.queryByTestId("topbar-home-shortcut")).toBeNull();
    useThemeStore.setState({ isDark: false });
    await user.click(screen.getByTestId("user-menu-trigger"));
    await user.click(await screen.findByTestId("user-menu-theme-toggle"));
    expect(useThemeStore.getState().isDark).toBe(true);

    // 品牌已可回授权首页，不再需要并排的首页快捷按钮。
    await user.click(screen.getByTestId("brand-home"));
    await waitFor(() =>
      expect(screen.getByTestId("page-path").textContent).toBe("/home"),
    );

    await user.click(screen.getByTestId("go-root"));
    await waitFor(() =>
      expect(screen.getByTestId("page-path").textContent).toBe("/home"),
    );
  });

  it("根路径默认落地：无首页权限时落到默认入口（采购 copilot）", async () => {
    navMock.mockResolvedValue(loadNavFixture("procurement"));
    const user = userEvent.setup();
    renderShell({ path: "/procurement/chase" });
    await waitFor(() => expect(screen.getByTestId("page-path")).toBeInTheDocument());
    await user.click(screen.getByTestId("go-root"));
    await waitFor(() =>
      expect(screen.getByTestId("page-path").textContent).toBe(
        "/procurement/copilot",
      ),
    );
  });

  it("浮层内视角切换与点击外部关闭", async () => {
    setViewport(VIEWPORT_QUERIES.desktop);
    navMock.mockResolvedValue(dualPerspectiveNav());
    const user = userEvent.setup();
    renderShell({ path: "/business-objects" });
    await waitFor(() => expect(railCenter("center.data")).not.toBeNull());
    await user.click(railCenter("center.data")!);
    const flyout = await screen.findByTestId("center-flyout");
    await user.click(within(flyout).getByRole("button", { name: "技术视角" }));
    await waitFor(() =>
      expect(screen.getByTestId("page-path").textContent).toBe(
        "/local-import?perspective=technical",
      ),
    );
    // 点击浮层外（工作区）关闭浮层
    const workspace = screen.getByTestId("center-workspace");
    workspace.dispatchEvent(new MouseEvent("mousedown", { bubbles: true }));
    await waitFor(() => expect(screen.queryByTestId("center-flyout")).toBeNull());
  });

  it("旧壳回退交互：旧导航点击、顶栏面包屑/主题/首页、移动 Drawer 展开与叶子跳转、错误状态", async () => {
    const legacyConfig = {
      version: "2026-09-01",
      sections: [
        {
          code: "section.aiAgent",
          labelKey: "menu.section.aiAgent",
          iconCode: "robot",
          sortOrder: 100,
          permissionCode: null,
          roles: [],
          path: null,
          children: [
            leaf("item.chat", "/chat", 110, { labelKey: "menu.item.chat" }),
            leaf("item.models", "/models", 120, { labelKey: "menu.item.models" }),
          ],
        },
      ],
    };
    navMock.mockRejectedValue(httpError(404, "NAV_CENTERS_DISABLED", "新导航未启用"));
    legacyMock.mockResolvedValue(legacyConfig as never);
    const user = userEvent.setup();
    const { unmount } = renderShell({ path: "/chat" });
    await waitFor(() => expect(navItem("item.models")).not.toBeNull());
    await user.click(navItem("item.models")!);
    await waitFor(() =>
      expect(screen.getByTestId("page-path").textContent).toBe("/models"),
    );
    const sectionCrumb = await screen.findByTestId("breadcrumb-section-link");
    await user.click(sectionCrumb);
    await user.click(screen.getByRole("switch"));
    await user.click(screen.getByTestId("topbar-home-shortcut"));
    await waitFor(() =>
      expect(screen.getByTestId("page-path").textContent).toBe("/home"),
    );
    // 旧壳已加载后回到根路径仍按 /home 落地（旧壳行为不变）
    await user.click(screen.getByTestId("go-root"));
    await waitFor(() =>
      expect(screen.getByTestId("page-path").textContent).toBe("/home"),
    );
    unmount();

    // 移动端旧壳 Drawer：默认展开 → 折叠 → 再展开 → 跳叶子
    setViewport(VIEWPORT_QUERIES.mobile);
    navMock.mockRejectedValue(httpError(404, "NAV_CENTERS_DISABLED", "新导航未启用"));
    legacyMock.mockResolvedValue(legacyConfig as never);
    const mobile = renderShell({ path: "/chat" });
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "打开菜单" })).toBeInTheDocument(),
    );
    await user.click(screen.getByRole("button", { name: "打开菜单" }));
    await waitFor(() => expect(navItem("item.chat")).not.toBeNull());
    await user.click(navGroup("section.aiAgent")!);
    await waitFor(() => expect(navItem("item.chat")).toBeNull());
    await user.click(navGroup("section.aiAgent")!);
    await waitFor(() => expect(navItem("item.models")).not.toBeNull());
    await user.click(navItem("item.models")!);
    await waitFor(() =>
      expect(screen.getByTestId("page-path").textContent).toBe("/models"),
    );
    mobile.unmount();
    setViewport(null);

    // 旧壳错误态
    navMock.mockRejectedValue(httpError(404, "NAV_CENTERS_DISABLED", "新导航未启用"));
    legacyMock.mockRejectedValue(httpError(503, "DOWN", "旧菜单不可用"));
    renderShell({ path: "/chat" });
    expect(await screen.findByRole("alert")).toBeInTheDocument();
  });
});
