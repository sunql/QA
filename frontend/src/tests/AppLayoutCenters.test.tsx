/** NAV-03：七中心外壳与三级导航组件测试。
 *
 * 覆盖：七中心顺序与主题尺寸、单页中心直达、分组折叠、路由高亮/面包屑/
 * 未知不高亮、双视角切换与 URL 视角恢复、搜索（隐藏项不入搜索）、
 * workspace 插槽与采购默认入口、仅首页权限、空/错/重试、旧壳 404 回退、
 * 换人清空与取消旧请求、按身份记忆与失效回退、收藏旧叶码、未保存确认、
 * 键盘/焦点/浮层、390 Drawer、品牌到授权首页、页面布局模式、C 线插槽。
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router-dom";

import { VIEWPORT_QUERIES } from "../hooks/useResponsiveLayout";
import { useAuthStore } from "../stores/authStore";
import { useLayoutStore } from "../stores/layoutStore";
import { useThemeStore } from "../stores/themeStore";
import { resetUnsavedChangesGuard, useUnsavedChangesGuard } from "../navigation/unsavedChangesGuard";
import {
  clearNavigationPreferences,
  rememberCenterPath,
} from "../navigation/navigationPreferences";
import type { NavigationConfig } from "../types/menuConfig";

import {
  center,
  dualPerspectiveNav,
  httpError,
  homeUtility,
  leaf,
  loadNavFixture as loadFixture,
  mergeProcurementWithHome,
  navConfig,
  navGroup,
  navItem,
  originalMatchMedia,
  PageProbe,
  railCenter,
  renderShell,
  setViewport,
  sevenCentersNav,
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
  saveHomeFavorites: vi.fn().mockImplementation((codes: string[]) => Promise.resolve(codes)),
}));
vi.mock("../api/home", () => homeApiMock);
vi.mock("../components/MessageBell", () => ({
  default: () => null,
}));

describe("AppLayout 七中心外壳", () => {
  beforeEach(() => {
    navMock.mockReset();
    legacyMock.mockReset();
    homeApiMock.fetchHomeFavorites.mockReset().mockResolvedValue([]);
    homeApiMock.saveHomeFavorites.mockReset().mockImplementation((codes: string[]) =>
      Promise.resolve(codes),
    );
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
    clearNavigationPreferences();
  });

  it("七中心按 sortOrder 渲染，尺寸/颜色 CSS 变量为设计 token", async () => {
    navMock.mockResolvedValue(sevenCentersNav());
    renderShell({ path: "/qa" });
    await waitForCenterData();
    const buttons = Array.from(
      document.querySelectorAll<HTMLElement>("[data-rail-center]"),
    );
    expect(buttons.map((b) => b.dataset.railCenter)).toEqual([
      "center.qa",
      "center.app",
      "center.knowledge",
      "center.data",
      "center.ops",
      "center.security",
      "center.system",
    ]);
    expect(screen.getByTestId("center-topbar").tagName).toBe("HEADER");
    const root = document.documentElement.style;
    await waitFor(() => {
      expect(root.getPropertyValue("--header-height")).toBe("72px");
    });
    expect(root.getPropertyValue("--rail-width")).toBe("88px");
    expect(root.getPropertyValue("--nav-panel-width")).toBe("236px");
    expect(root.getPropertyValue("--sidebar-width")).toBe("324px");
    expect(root.getPropertyValue("--nav-rail-bg")).toBe("#172c48");
    expect(root.getPropertyValue("--nav-rail-active-bg")).toBe("#3267a2");
    expect(root.getPropertyValue("--nav-panel-bg")).toBe("#f4f8fc");
    expect(root.getPropertyValue("--nav-active-bg")).toBe("#dce9fa");
    // 当前路由所在中心高亮
    expect(railCenter("center.qa")?.getAttribute("aria-current")).toBe("page");
    expect(railCenter("center.data")?.getAttribute("aria-current")).toBeNull();
  });

  it("分组可折叠 + 最长路由高亮 + 面包屑；未知路径不高亮", async () => {
    const user = userEvent.setup();
    renderShell({ path: "/business-objects" });
    await waitFor(() => expect(navGroup("group.data.business.architecture")).not.toBeNull());
    // 只默认展开当前叶子祖先组
    await waitFor(() =>
      expect(navGroup("group.data.business.architecture")?.getAttribute("aria-expanded")).toBe("true"),
    );
    expect(navGroup("group.data.business.metrics")?.getAttribute("aria-expanded")).toBe("false");
    expect(navItem("item.businessObjects")?.getAttribute("aria-current")).toBe("page");
    expect(navItem("item.kpiCatalog")).toBeNull();
    const breadcrumb = screen.getByTestId("center-breadcrumb");
    expect(breadcrumb.textContent).toContain("数据中心");
    expect(breadcrumb.textContent).toContain("业务架构");
    expect(breadcrumb.textContent).toContain("业务对象");

    await user.click(navGroup("group.data.business.metrics")!);
    expect(navGroup("group.data.business.metrics")?.getAttribute("aria-expanded")).toBe("true");
    expect(navItem("item.kpiCatalog")).not.toBeNull();
    expect(screen.getByTestId("center-secondary")).toBeInTheDocument();
  });

  it("未知路径：不高亮任何中心/叶子，面包屑为空", async () => {
    renderShell({ path: "/totally-unknown" });
    await waitForCenterData();
    expect(document.querySelector('[data-nav-item][aria-current="page"]')).toBeNull();
    expect(railCenter("center.data")?.getAttribute("aria-current")).toBeNull();
    expect(screen.getByTestId("center-breadcrumb").textContent).toBe("");
  });

  it("单页中心直达：点击一级轨直接进入唯一页面，保留 chat 页面布局模式", async () => {
    navMock.mockResolvedValue(
      navConfig(
        [
          center("center.qa", 10, [
            leaf("item.chat", "/chat", 10, { labelKey: "menu.item.chat" }),
          ]),
        ],
        [homeUtility],
      ),
    );
    const user = userEvent.setup();
    renderShell({ path: "/home" });
    await waitFor(() => expect(railCenter("center.qa")).not.toBeNull());
    await user.click(railCenter("center.qa")!);
    await waitFor(() => expect(screen.getByTestId("page-path").textContent).toBe("/chat"));
    expect(railCenter("center.qa")?.getAttribute("aria-current")).toBe("page");
    expect(navItem("item.chat")?.getAttribute("aria-current")).toBe("page");
    expect(screen.getByTestId("center-workspace").getAttribute("data-page-mode")).toBe("chat");
  });

  it("数据中心双视角切换：显示切换按钮，切到技术视角导航到技术叶并替换侧栏", async () => {
    navMock.mockResolvedValue(dualPerspectiveNav());
    const user = userEvent.setup();
    renderShell({ path: "/business-objects" });
    await waitFor(() => expect(navItem("item.businessObjects")).not.toBeNull());
    const switcher = screen.getByTestId("perspective-switch");
    const techButton = within(switcher).getByRole("button", { name: "技术视角" });
    expect(within(switcher).getByRole("button", { name: "业务视角" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(navGroup("group.data.tech.ingest")).toBeNull();

    await user.click(techButton);
    await waitFor(() =>
      expect(screen.getByTestId("page-path").textContent).toBe(
        "/local-import?perspective=technical",
      ),
    );
    await waitFor(() => expect(navGroup("group.data.tech.ingest")).not.toBeNull());
    expect(navGroup("group.data.business.architecture")).toBeNull();
    expect(navItem("item.localImport")?.getAttribute("aria-current")).toBe("page");
    expect(within(screen.getByTestId("perspective-switch")).getByRole("button", { name: "技术视角" })).toHaveAttribute("aria-pressed", "true");
  });

  it("单视角中心不显示视角切换（仅技术视角 fixture 直接恢复技术视角分组）", async () => {
    navMock.mockResolvedValue(loadFixture("technical"));
    renderShell({ path: "/local-import" });
    await waitFor(() => expect(navGroup("group.data.tech.ingest")).not.toBeNull());
    expect(screen.queryByTestId("perspective-switch")).toBeNull();
    expect(navItem("item.localImport")?.getAttribute("aria-current")).toBe("page");
    expect(navGroup("group.data.tech.ingest")?.getAttribute("aria-expanded")).toBe("true");
  });

  it("搜索只索引授权可见项：匹配过滤、无结果提示，隐藏项不可搜", async () => {
    const user = userEvent.setup();
    renderShell({ path: "/business-objects" });
    await waitFor(() => expect(navItem("item.businessObjects")).not.toBeNull());
    const input = screen.getByLabelText("搜索功能");
    await user.type(input, "业务对象");
    await waitFor(() => expect(navItem("item.businessObjects")).not.toBeNull());
    expect(navItem("item.kpiCatalog")).toBeNull();
    await user.clear(input);
    await user.type(input, "供应商360");
    await waitFor(() => expect(screen.getByTestId("nav-search-empty")).toBeInTheDocument());
    expect(document.querySelector("[data-nav-item]")).toBeNull();
  });

  it("workspace 叶不渲染进全局侧栏（Q4-C04：也不再渲染占位/侧栏局部导航）", async () => {
    navMock.mockResolvedValue(loadFixture("procurement"));
    renderShell({ path: "/procurement/chase" });
    await waitFor(() => expect(railCenter("center.app")).not.toBeNull());
    expect(railCenter("center.app")?.getAttribute("aria-current")).toBe("page");
    expect(document.querySelector('[data-nav-item="item.procurementChase"]')).toBeNull();
    expect(screen.queryByTestId("workspace-slot-placeholder")).toBeNull();
    expect(screen.queryByTestId("application-workspace-slot")).toBeNull();
    expect(screen.getByTestId("center-breadcrumb").textContent).toContain("采购协同");
  });

  it("应用中心：中心点击固定先落应用目录 /applications（采购-only 也一样）", async () => {
    navMock.mockResolvedValue(mergeProcurementWithHome());
    const user = userEvent.setup();
    renderShell({ path: "/home" });
    await waitFor(() => expect(railCenter("center.app")).not.toBeNull());
    await user.click(railCenter("center.app")!);
    await waitFor(() =>
      expect(screen.getByTestId("page-path").textContent).toBe("/applications"),
    );
  });

  it("应用中心：/applications 归属应用中心（轨高亮 + 面包屑 + 侧栏固定入口）", async () => {
    navMock.mockResolvedValue(mergeProcurementWithHome());
    renderShell({ path: "/applications" });
    await waitFor(() => expect(railCenter("center.app")).not.toBeNull());
    expect(railCenter("center.app")?.getAttribute("aria-current")).toBe("page");
    expect(screen.getByTestId("center-breadcrumb").textContent).toContain("应用中心");
    expect(screen.getByTestId("center-breadcrumb").textContent).toContain("应用目录");
    // 固定入口：应用目录（当前页高亮）+ 采购协同（有效 workspace 叶存在时才出现）
    const directoryItem = document.querySelector(
      '[data-nav-item="center.app.applications"]',
    );
    const procurementItem = document.querySelector(
      '[data-nav-item="nav.pinned.procurement"]',
    );
    expect(directoryItem).not.toBeNull();
    expect(directoryItem?.getAttribute("aria-current")).toBe("page");
    expect(procurementItem).not.toBeNull();
    expect(procurementItem?.textContent).toContain("采购协同");
  });

  it("应用中心：点侧栏「采购协同」固定入口进入工作区（优先 copilot）", async () => {
    navMock.mockResolvedValue(mergeProcurementWithHome());
    const user = userEvent.setup();
    renderShell({ path: "/applications" });
    await waitFor(() =>
      expect(document.querySelector('[data-nav-item="nav.pinned.procurement"]')).not.toBeNull(),
    );
    await user.click(
      document.querySelector('[data-nav-item="nav.pinned.procurement"]') as HTMLElement,
    );
    await waitFor(() =>
      expect(screen.getByTestId("page-path").textContent).toBe("/procurement/copilot"),
    );
    expect(
      document
        .querySelector('[data-nav-item="nav.pinned.procurement"]')
        ?.getAttribute("aria-current"),
    ).toBe("page");
  });

  it("应用中心：有全局叶时点中心仍先落 /applications；无采购叶不显示采购固定入口", async () => {
    navMock.mockResolvedValue(
      navConfig([
        center("center.app", 20, [
          {
            code: "group.app.design",
            kind: "group",
            labelKey: "nav.group.app.design",
            sortOrder: 10,
            perspectives: [],
            children: [leaf("item.aiApplications", "/admin/ai-applications", 10)],
          },
        ]),
      ]),
    );
    const user = userEvent.setup();
    renderShell({ path: "/home" });
    await waitFor(() => expect(railCenter("center.app")).not.toBeNull());
    await user.click(railCenter("center.app")!);
    await waitFor(() =>
      expect(screen.getByTestId("page-path").textContent).toBe("/applications"),
    );
    expect(
      document.querySelector('[data-nav-item="nav.pinned.procurement"]'),
    ).toBeNull();
    expect(
      document.querySelector('[data-nav-item="center.app.applications"]'),
    ).not.toBeNull();
  });

  it("只有首页权限：可访问首页、无中心轨、不显示空态", async () => {
    navMock.mockResolvedValue(navConfig([], [homeUtility]));
    renderShell({ path: "/" });
    await waitFor(() => expect(screen.getByTestId("page-path").textContent).toBe("/home"));
    expect(document.querySelectorAll("[data-rail-center]").length).toBe(0);
    expect(screen.queryByTestId("center-empty")).toBeNull();
    expect(screen.getByTestId("brand-home")).toBeInTheDocument();
    expect(screen.getByTestId("page-path").textContent).toBe("/home");
  });

  it("空授权：明确空态，不渲染页面内容/伪造中心", async () => {
    navMock.mockResolvedValue(loadFixture("empty"));
    renderShell({ path: "/home" });
    await waitFor(() => expect(screen.getByTestId("center-empty")).toBeInTheDocument());
    expect(screen.getByTestId("center-empty").textContent).toContain("暂无授权菜单");
    expect(screen.queryByTestId("page-path")).toBeNull();
    expect(document.querySelectorAll("[data-rail-center]").length).toBe(0);
  });

  it("新接口 5xx：显式错误 + 重试；不静默回退旧接口", async () => {
    navMock.mockRejectedValueOnce(httpError(500, "NAV_INTERNAL_ERROR", "服务异常"));
    navMock.mockResolvedValueOnce(loadFixture("business"));
    const user = userEvent.setup();
    renderShell({ path: "/home" });
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("菜单加载失败");
    expect(alert.textContent).toContain("服务异常");
    expect(legacyMock).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: /重\s*试/ }));
    await waitForCenterData();
    expect(legacyMock).not.toHaveBeenCalled();
  });

  it("开关关闭 404：回退旧壳并保持旧导航行为", async () => {
    navMock.mockRejectedValue(httpError(404, "NAV_CENTERS_DISABLED", "新导航未启用"));
    legacyMock.mockResolvedValue({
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
          ],
        },
      ],
    } as never);
    renderShell({ path: "/chat" });
    await waitFor(() => expect(navGroup("section.aiAgent")).not.toBeNull());
    expect(screen.queryByTestId("center-rail")).toBeNull();
    expect(document.querySelector("[data-rail-center]")).toBeNull();
    expect(legacyMock).toHaveBeenCalledTimes(1);
  });

  it("换人：立即清空旧导航、取消/丢弃旧请求、重置展开与焦点，新用户不串页", async () => {
    let resolveOld: (value: NavigationConfig) => void = () => undefined;
    let resolveNew: (value: NavigationConfig) => void = () => undefined;
    const oldPromise = new Promise<NavigationConfig>((resolve) => {
      resolveOld = resolve;
    });
    const newPromise = new Promise<NavigationConfig>((resolve) => {
      resolveNew = resolve;
    });
    navMock.mockReturnValueOnce(oldPromise).mockReturnValueOnce(newPromise);
    useAuthStore.setState({ user: { id: 1, username: "alice" } as never });
    renderShell({ path: "/business-objects" });
    await act(async () => {
      resolveOld(loadFixture("business"));
      await oldPromise;
    });
    await waitFor(() => expect(navItem("item.businessObjects")).not.toBeNull());
    const searchInput = screen.getByLabelText("搜索功能");
    searchInput.focus();
    expect(document.activeElement).toBe(searchInput);

    act(() => {
      useAuthStore.setState({ user: { id: 2, username: "bob" } as never });
    });
    // 旧用户导航立即清空、进入加载态，搜索/焦点被清理
    await waitFor(() => expect(document.querySelector('[data-nav-item="item.businessObjects"]')).toBeNull());
    expect(document.activeElement).not.toBe(searchInput);
    expect(screen.getByTestId("center-loading")).toBeInTheDocument();

    await act(async () => {
      resolveNew(loadFixture("technical"));
      await newPromise;
    });
    await waitFor(() => expect(navGroup("group.data.tech.ingest")).not.toBeNull());
    expect(document.querySelector('[data-nav-item="item.businessObjects"]')).toBeNull();
  });

  it("按身份记忆最近有权页；失效时回落默认入口", async () => {
    const merged = navConfig(
      [
        center("center.qa", 10, [leaf("item.chat", "/chat", 10, { labelKey: "menu.item.chat" })]),
        ...loadFixture("business").centers,
      ],
      [],
    );
    navMock.mockResolvedValue(merged);
    rememberCenterPath(1, "center.data", "/business-objects");
    const user = userEvent.setup();
    renderShell({ path: "/chat" });
    await waitForCenterData();
    await waitFor(() => expect(railCenter("center.qa")).not.toBeNull());

    await user.click(railCenter("center.data")!);
    await waitFor(() =>
      expect(screen.getByTestId("page-path").textContent).toBe("/business-objects"),
    );

    // 记忆路径失效（不在该用户有效导航）⇒ 回落默认首个叶
    rememberCenterPath(1, "center.data", "/local-import");
    await user.click(railCenter("center.qa")!);
    await waitFor(() => expect(screen.getByTestId("page-path").textContent).toBe("/chat"));
    await user.click(railCenter("center.data")!);
    await waitFor(() =>
      expect(screen.getByTestId("page-path").textContent).toBe("/data-domains"),
    );
  });

  it("收藏使用旧叶码（code）", async () => {
    useAuthStore.setState({ token: "t", user: { id: 1, username: "u1" } as never });
    const user = userEvent.setup();
    renderShell({ path: "/business-objects" });
    await waitFor(() => expect(navItem("item.businessObjects")).not.toBeNull());
    const star = document.querySelector<HTMLElement>(
      '[data-nav-favorite="item.businessObjects"]',
    );
    expect(star).not.toBeNull();
    await user.click(star!);
    await waitFor(() =>
      expect(homeApiMock.saveHomeFavorites).toHaveBeenCalledWith(["item.businessObjects"]),
    );
    await waitFor(() =>
      expect(
        document
          .querySelector('[data-nav-favorite="item.businessObjects"]')
          ?.getAttribute("aria-pressed"),
      ).toBe("true"),
    );
  });

  it("未保存确认：切换前弹确认，取消保留页面，确认后离开", async () => {
    function DirtyPage(): JSX.Element {
      useUnsavedChangesGuard(true);
      return <div data-testid="dirty-page">表单页</div>;
    }
    const user = userEvent.setup();
    renderShell({
      path: "/business-objects",
      extraRoutes: (
        <>
          <Route path="business-objects" element={<DirtyPage />} />
          <Route path="data-domains" element={<PageProbe />} />
        </>
      ),
    });
    await waitFor(() => expect(navItem("item.dataDomains")).not.toBeNull());
    await user.click(navItem("item.dataDomains")!);
    expect(await screen.findByText("有未保存的修改")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "留在此页" }));
    await waitFor(() =>
      expect(screen.queryByRole("button", { name: "留在此页" })).toBeNull(),
    );
    expect(screen.getByTestId("dirty-page")).toBeInTheDocument();

    await user.click(navItem("item.dataDomains")!);
    await user.click(await screen.findByRole("button", { name: "放弃更改并离开" }));
    await waitFor(() =>
      expect(screen.getByTestId("page-path").textContent).toBe("/data-domains"),
    );
  });

  it("1024–1279 折叠轨：点击中心打开浮层，Esc 关闭并恢复焦点；键盘可操作", async () => {
    setViewport(VIEWPORT_QUERIES.desktop);
    const user = userEvent.setup();
    renderShell({ path: "/business-objects" });
    await waitForCenterData();
    expect(document.querySelector('[data-variant="docked"]')).toBeNull();
    const trigger = railCenter("center.data")!;
    await user.click(trigger);
    const flyout = await waitFor(() => {
      const el = screen.getByTestId("center-flyout");
      expect(el).toBeInTheDocument();
      return el;
    });
    expect(flyout.getAttribute("role")).toBe("dialog");
    await waitFor(() => expect(flyout.contains(document.activeElement)).toBe(true));
    expect(within(flyout).getByRole("button", { name: "业务对象" })).toBeInTheDocument();
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByTestId("center-flyout")).toBeNull());
    expect(document.activeElement).toBe(trigger);

    // 键盘：Enter 激活中心、Space 切换分组
    await user.keyboard("{Enter}");
    await waitFor(() => expect(screen.getByTestId("center-flyout")).toBeInTheDocument());
    const groupButton = within(screen.getByTestId("center-flyout")).getByRole("button", {
      name: /业务架构/,
    });
    groupButton.focus();
    await user.keyboard("[Space]");
    await waitFor(() => expect(groupButton.getAttribute("aria-expanded")).toBe("false"));
  });

  it("1280/1440 默认三栏，可折叠二级栏；390 抽屉可触达全部授权功能", async () => {
    setViewport(VIEWPORT_QUERIES.wide);
    const user = userEvent.setup();
    const { unmount } = renderShell({ path: "/business-objects" });
    await waitForCenterData();
    await waitFor(() => expect(document.querySelector('[data-variant="docked"]')).not.toBeNull());
    expect(railCenter("center.data")).not.toBeNull();
    await user.click(screen.getByRole("button", { name: "折叠侧边栏" }));
    await waitFor(() => expect(document.querySelector('[data-variant="docked"]')).toBeNull());
    expect(railCenter("center.data")).not.toBeNull();
    await user.click(screen.getByRole("button", { name: "展开侧边栏" }));
    await waitFor(() => expect(document.querySelector('[data-variant="docked"]')).not.toBeNull());
    unmount();

    // 390：Drawer 中心与分组均可访问
    setViewport(VIEWPORT_QUERIES.mobile);
    useLayoutStore.setState({ sidebarMode: "auto" });
    navMock.mockResolvedValue(loadFixture("business"));
    renderShell({ path: "/home" });
    await screen.findByTestId("center-workspace");
    expect(screen.queryByTestId("center-rail")).toBeNull();
    await user.click(screen.getByRole("button", { name: "打开菜单" }));
    const mobileNav = await screen.findByTestId("center-mobile-nav");
    // 全部授权中心可切换
    expect(within(mobileNav).getByRole("button", { name: /数据中心/ })).toBeInTheDocument();
    // 展开分组后可达叶子
    const groupButton = await within(mobileNav).findByRole("button", { name: /业务架构/ });
    if (groupButton.getAttribute("aria-expanded") === "false") {
      await user.click(groupButton);
    }
    const leafButton = await within(mobileNav).findByRole("button", { name: "业务对象" });
    await user.click(leafButton);
    await waitFor(() =>
      expect(screen.getByTestId("page-path").textContent).toBe("/business-objects"),
    );
    await waitFor(() => expect(document.querySelector(".ant-drawer-open")).toBeNull());
  });

  it("品牌点击到授权首页：有首页权限回 /home，无首页权限到首个授权入口", async () => {
    const user = userEvent.setup();
    const { unmount } = renderShell({ path: "/business-objects" });
    await waitForCenterData();
    const brand = screen.getByTestId("brand-home");
    expect(brand.getAttribute("aria-label")).toBe("返回授权首页");
    await user.click(brand);
    await waitFor(() => expect(screen.getByTestId("page-path").textContent).toBe("/home"));
    unmount();

    navMock.mockResolvedValue(loadFixture("technical"));
    renderShell({ path: "/local-import" });
    await waitForCenterData();
    await user.click(screen.getByTestId("brand-home"));
    await waitFor(() =>
      expect(screen.getByTestId("page-path").textContent).toBe("/local-import"),
    );
  });

  it("前进/后退与刷新：高亮、面包屑随 URL 恢复，不串页", async () => {
    const user = userEvent.setup();
    renderShell({ path: "/business-objects" });
    await waitFor(() => expect(navItem("item.businessObjects")).not.toBeNull());
    await user.click(navItem("item.dataDomains")!);
    await waitFor(() =>
      expect(screen.getByTestId("page-path").textContent).toBe("/data-domains"),
    );
    expect(navItem("item.dataDomains")?.getAttribute("aria-current")).toBe("page");
    expect(screen.getByTestId("center-breadcrumb").textContent).toContain("数据域");

    await user.click(screen.getByTestId("history-back"));
    await waitFor(() =>
      expect(screen.getByTestId("page-path").textContent).toBe("/business-objects"),
    );
    await waitFor(() =>
      expect(navItem("item.businessObjects")?.getAttribute("aria-current")).toBe("page"),
    );
    expect(navItem("item.dataDomains")?.getAttribute("aria-current")).toBeNull();
    expect(screen.getByTestId("center-breadcrumb").textContent).toContain("业务对象");

    await user.click(screen.getByTestId("history-forward"));
    await waitFor(() =>
      expect(screen.getByTestId("page-path").textContent).toBe("/data-domains"),
    );
    await waitFor(() =>
      expect(navItem("item.dataDomains")?.getAttribute("aria-current")).toBe("page"),
    );
  });

  it("旧书签/深链：query 页签与草稿 draftKey 恢复高亮，画布布局模式保留", async () => {
    navMock.mockResolvedValue(loadFixture("technical"));
    const { unmount } = renderShell({ path: "/data-quality?tab=reports" });
    await waitFor(() => expect(navItem("item.dataQualityReport")).not.toBeNull());
    expect(navItem("item.dataQualityReport")?.getAttribute("aria-current")).toBe("page");
    expect(navItem("item.dataQuality")?.getAttribute("aria-current")).toBeNull();
    expect(screen.getByTestId("center-breadcrumb").textContent).toContain("数据中心");
    unmount();

    navMock.mockResolvedValue(loadFixture("technical"));
    const second = renderShell({ path: "/ontology?tab=drafts&draftKey=abc" });
    await waitFor(() => expect(navItem("item.ontology")).not.toBeNull());
    expect(navItem("item.ontology")?.getAttribute("aria-current")).toBe("page");
    expect(screen.getByTestId("center-workspace").getAttribute("data-page-mode")).toBe(
      "canvas",
    );
    second.unmount();
  });

  it("键盘与无障碍：导航控件均为真实按钮，展开/当前态语义完整", async () => {
    renderShell({ path: "/business-objects" });
    await waitFor(() => expect(navItem("item.businessObjects")).not.toBeNull());
    const railButtons = Array.from(
      document.querySelectorAll<HTMLElement>("[data-rail-center]"),
    );
    expect(railButtons.length).toBeGreaterThan(0);
    railButtons.forEach((button) => {
      expect(button.tagName).toBe("BUTTON");
      expect(button.tabIndex).not.toBe(-1);
    });
    const group = navGroup("group.data.business.architecture")!;
    expect(group.tagName).toBe("BUTTON");
    expect(group.getAttribute("aria-expanded")).toBe("true");
    expect(group.getAttribute("aria-controls")).toBe(
      "center-nav-group-group.data.business.architecture",
    );
    const leaf = navItem("item.businessObjects")!;
    expect(leaf.tagName).toBe("BUTTON");
    expect(leaf.getAttribute("aria-current")).toBe("page");
    const favorite = document.querySelector<HTMLElement>(
      '[data-nav-favorite="item.businessObjects"]',
    )!;
    expect(favorite.tagName).toBe("BUTTON");
    expect(favorite.getAttribute("aria-pressed")).toBe("false");
  });

  it("C 线视角组件插槽可覆盖内置视角切换", async () => {
    function CustomPerspective(): JSX.Element {
      return <div data-testid="custom-perspective-slot">自定义视角组件</div>;
    }
    navMock.mockResolvedValue(dualPerspectiveNav());
    renderShell({
      path: "/business-objects",
      slots: { dataPerspectiveSwitch: CustomPerspective },
    });
    await waitFor(() =>
      expect(screen.getByTestId("custom-perspective-slot")).toBeInTheDocument(),
    );
    expect(screen.queryByTestId("perspective-switch")).toBeNull();
  });
  it("二级区域顺序：中心标题 → 数据视角（仅数据中心）→ 搜索 → 分组/叶子", async () => {
    navMock.mockResolvedValue(dualPerspectiveNav());
    const { unmount } = renderShell({ path: "/business-objects" });
    await waitFor(() => expect(screen.getByTestId("center-secondary")).toBeInTheDocument());
    const secondary = screen.getByTestId("center-secondary");
    const title = within(secondary).getByTestId("center-secondary-title");
    const perspective = within(secondary).getByTestId("perspective-switch");
    const search = within(secondary).getByTestId("center-secondary-search");
    const group = secondary.querySelector<HTMLElement>(
      '[data-nav-group="group.data.business.architecture"]',
    )!;
    const leafNode = secondary.querySelector<HTMLElement>(
      '[data-nav-item="item.businessObjects"]',
    )!;
    expect(
      title.compareDocumentPosition(perspective) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(
      perspective.compareDocumentPosition(search) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(
      search.compareDocumentPosition(group) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(
      group.compareDocumentPosition(leafNode) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    unmount();

    // 数据中心之外即使响应带多个视角，也不渲染数据视角开关。
    navMock.mockResolvedValue(
      navConfig([
        center(
          "center.qa",
          10,
          [
            {
              code: "group.qa.basic",
              kind: "group",
              labelKey: "问答",
              sortOrder: 10,
              perspectives: ["business", "technical"],
              children: [leaf("item.qaDemo", "/qa", 10, { labelKey: "问答页" })],
            },
          ],
          { perspectives: ["business", "technical"], defaultPerspective: "business" },
        ),
      ]),
    );
    renderShell({ path: "/qa" });
    await waitFor(() => expect(screen.getByTestId("center-secondary")).toBeInTheDocument());
    expect(screen.queryByTestId("perspective-switch")).toBeNull();
  });

  it("二级分组允许同时展开多组；搜索命中叶子在结果中可见且带分组上下文", async () => {
    const user = userEvent.setup();
    navMock.mockResolvedValue(loadFixture("business"));
    renderShell({ path: "/business-objects" });
    await waitFor(() => expect(navGroup("group.data.business.architecture")).not.toBeNull());
    expect(navGroup("group.data.business.architecture")?.getAttribute("aria-expanded")).toBe("true");

    await user.click(navGroup("group.data.business.metrics")!);
    await user.click(navGroup("group.data.business.workbench")!);
    expect(navGroup("group.data.business.architecture")?.getAttribute("aria-expanded")).toBe("true");
    expect(navGroup("group.data.business.metrics")?.getAttribute("aria-expanded")).toBe("true");
    expect(navGroup("group.data.business.workbench")?.getAttribute("aria-expanded")).toBe("true");
    expect(navItem("item.kpiCatalog")).not.toBeNull();
    expect(navItem("item.objectWorkbench")).not.toBeNull();

    const input = screen.getByTestId("center-secondary-search");
    await user.type(input, "业务");
    await waitFor(() => expect(navItem("item.businessObjects")).not.toBeNull());
    expect(navItem("item.kpiCatalog")).not.toBeNull();
    expect(navItem("item.businessObjects")?.closest("ul")).not.toBeNull();
    expect(navItem("item.kpiCatalog")?.closest("ul")).not.toBeNull();
  });

  it("二级长标签：单行省略并带 title 提示，展开箭头与收藏入口保留", async () => {
    const longGroup = "超长分组名称用于验证省略与悬停提示不会换成两行显示";
    const longLeaf = "超长叶子功能名称用于验证收藏按钮与文本不会互相遮挡";
    navMock.mockResolvedValue(
      navConfig([
        center(
          "center.data",
          10,
          [
            {
              code: "group.data.long",
              kind: "group",
              labelKey: longGroup,
              sortOrder: 10,
              perspectives: [],
              children: [
                leaf("item.longLeaf", "/long-leaf", 10, { labelKey: longLeaf }),
              ],
            },
          ],
          { perspectives: ["business"], defaultPerspective: "business" },
        ),
      ]),
    );
    renderShell({ path: "/long-leaf" });
    await waitFor(() => expect(navGroup("group.data.long")).not.toBeNull());
    const groupButton = navGroup("group.data.long")!;
    const groupLabel = within(groupButton).getByText(longGroup);
    expect(groupLabel.getAttribute("title")).toBe(longGroup);
    expect(groupButton.querySelector(".anticon-right")).not.toBeNull();

    const leafButton = navItem("item.longLeaf")!;
    const leafLabel = within(leafButton).getByText(longLeaf);
    expect(leafLabel.getAttribute("title")).toBe(longLeaf);
    const favorite = document.querySelector<HTMLElement>(
      '[data-nav-favorite="item.longLeaf"]',
    );
    expect(favorite).not.toBeNull();
    expect(favorite?.getAttribute("aria-pressed")).toBe("false");
  });
});
