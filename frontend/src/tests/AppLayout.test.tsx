import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import AppLayout from "../components/common/AppLayout";
import ThemedRoot from "../components/common/ThemedRoot";
import { THEME_STORAGE_KEY, useThemeStore } from "../stores/themeStore";
import { useLayoutStore } from "../stores/layoutStore";
import { useAuthStore } from "../stores/authStore";
import { fetchMenuConfig } from "../api/menuConfig";
import { VIEWPORT_QUERIES } from "../hooks/useResponsiveLayout";

// Provide a default resolved value so existing tests that don't override work.
// Use mockImplementation (not mockResolvedValue) — it persists through vi.clearAllMocks()
// in the existing describe block's beforeEach, ensuring both test suites get isolated mocks.
vi.mock("../api/menuConfig", () => ({
  fetchMenuConfig: vi.fn().mockImplementation(() =>
    Promise.resolve({ version: "0", sections: [] }),
  ),
  fetchNavigationConfig: vi.fn().mockImplementation(() =>
        Promise.reject(
          Object.assign(new Error("新导航未启用"), {
            status: 404,
            code: "NAV_CENTERS_DISABLED",
          }),
        )),
}));

/** 新结构没有 antd 的 .ant-menu-submenu；用 data 属性定位分组/叶子项。 */
function navGroup(code: string): HTMLElement | null {
  return document.querySelector(`[data-nav-group="${code}"]`);
}

function navItem(code: string): HTMLElement | null {
  return document.querySelector(`[data-nav-item="${code}"]`);
}

// AppLayout 暗色模式切换（5.8）：TopBar 背景随 antd token 变化 +
// localStorage 持久化。Switch 位于侧栏底部 UserDock（展开态唯一实例）。
describe("AppLayout 暗色模式切换", () => {
  beforeEach(() => {
    localStorage.clear();
    useThemeStore.setState({ isDark: false });
    useLayoutStore.setState({ sidebarMode: "auto" });
  });

  function renderLayout() {
    return render(
      <ThemedRoot>
        <MemoryRouter initialEntries={["/models"]}>
          <Routes>
            <Route element={<AppLayout />}>
              <Route path="/models" element={<div>模型页</div>} />
            </Route>
          </Routes>
        </MemoryRouter>
      </ThemedRoot>
    );
  }

  it("渲染主题切换开关，初始为亮色", () => {
    renderLayout();

    const toggle = screen.getByRole("switch");
    expect(toggle).toBeInTheDocument();
    expect(toggle.getAttribute("aria-checked")).toBe("false");
  });

  it("点击切换后 Header 背景随主题变化并持久化到 localStorage", async () => {
    const user = userEvent.setup();
    renderLayout();

    const header = document.querySelector("header")!;
    expect(header).toBeInTheDocument();
    const initialBg = header.style.background;
    expect(initialBg).toBeTruthy();

    await user.click(screen.getByRole("switch"));

    expect(header.style.background).not.toBe(initialBg);
    expect(useThemeStore.getState().isDark).toBe(true);
    const stored = JSON.parse(localStorage.getItem(THEME_STORAGE_KEY) ?? "{}");
    expect(stored.state?.isDark).toBe(true);
  });
});

describe("AppLayout menu fetch + fallback", () => {
  const twoSectionConfig = {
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
          {
            code: "item.chat",
            labelKey: "menu.item.chat",
            iconCode: "message",
            sortOrder: 110,
            permissionCode: null,
            roles: [],
            path: "/chat",
          },
          {
            code: "item.models",
            labelKey: "menu.item.models",
            iconCode: "robot",
            sortOrder: 120,
            permissionCode: null,
            roles: [],
            path: "/models",
          },
        ],
      },
      {
        code: "section.analytics",
        labelKey: "menu.section.analytics",
        iconCode: "alert",
        sortOrder: 200,
        permissionCode: null,
        roles: [],
        path: null,
        children: [
          {
            code: "item.dataQuality",
            labelKey: "menu.item.dataQuality",
            iconCode: "alert",
            sortOrder: 210,
            permissionCode: null,
            roles: [],
            path: "/data-quality",
          },
        ],
      },
    ],
  };

  beforeEach(() => {
    localStorage.clear();
    vi.clearAllMocks();
    useLayoutStore.setState({ sidebarMode: "auto" });
    useAuthStore.setState({ user: null });
  });

  function renderLayout(initialPath = "/chat") {
    return render(
      <ThemedRoot>
        <MemoryRouter initialEntries={[initialPath]}>
          <Routes>
            <Route element={<AppLayout />}>
              <Route path="/chat" element={<div>聊天页</div>} />
              <Route path="/models" element={<div>模型页</div>} />
              <Route path="/data-quality" element={<div>质量页</div>} />
              <Route path="/workflow/definitions" element={<div>定义页</div>} />
            </Route>
          </Routes>
        </MemoryRouter>
      </ThemedRoot>
    );
  }

  it("renders submenus from fetched menu config", async () => {
    vi.mocked(fetchMenuConfig).mockResolvedValue(twoSectionConfig);
    renderLayout("/chat");

    await waitFor(() => expect(navGroup("section.aiAgent")).not.toBeNull());
    // Section labels become nav-group titles (real i18n keys: menu.section.aiAgent → "AI Agent")
    expect(navGroup("section.aiAgent")!.textContent).toContain("AI Agent");
    expect(navGroup("section.analytics")!.textContent).toContain("智能分析");
  });

  it("shows error alert when fetch rejects (no flat fallback)", async () => {
    // feat-user-onboarding (2026-09-20): /menu-config 失败必须显式提示，
    // 永远不再回退 FALLBACK_NAV（避免出现与权限不符的扁平菜单误导用户）。
    vi.mocked(fetchMenuConfig).mockRejectedValue(new Error("network error"));
    renderLayout("/chat");

    // antd Alert 渲染 role="alert"，其文本被拆到 icon + message + description
    // 多 text node → 不能用 getByText；改用 role 匹配。test i18n 默认 zh-CN。
    const alert = await screen.findByRole("alert");
    expect(alert).toBeInTheDocument();
    expect(alert.textContent).toContain("菜单加载失败");
    // 扁平菜单的兜底项绝对不能再渲染
    expect(screen.queryByText("模型配置")).not.toBeInTheDocument();
    expect(screen.queryByText("Embedding 服务")).not.toBeInTheDocument();
  });

  it("shows empty-state when DB returns no sections", async () => {
    // 合法场景：admin 没给某 user 任何 menu grant → 后端返回 sections=[]。
    // 此时显示「暂无授权菜单」+ 不再有扁平兜底；用户应去 /admin/users 或
    // /admin/menus 让 admin 给自己补授权。
    vi.mocked(fetchMenuConfig).mockResolvedValue({ version: "0", sections: [] });
    renderLayout("/chat");

    expect(await screen.findByText("暂无授权菜单")).toBeInTheDocument();
    expect(screen.queryByText("模型配置")).not.toBeInTheDocument();
  });

  it("默认仅 AI Agent 展开：手动展开其它 section 只在本次页面生命周期有效", async () => {
    // feat-user-onboarding-ext (2026-09-20)：默认只展开 AI Agent
    // （默认页 /chat = AIChatService）。其他 section 起始折叠；用户手动
    // 点击展开只改本组件状态 —— **不写 localStorage**，跨 session 必然重置。
    vi.mocked(fetchMenuConfig).mockResolvedValue(twoSectionConfig);
    const user = userEvent.setup();
    renderLayout("/chat");

    await waitFor(() => expect(navGroup("section.analytics")).not.toBeNull());
    // 展开集合在菜单到达后的 effect 里写入（初始渲染先为空集）⇒ 必须等待，
    // 直接断言会在慢机器/CI 上偶发拿到初始的 aria-expanded="false"。
    await waitFor(() =>
      expect(
        navGroup("section.aiAgent")!.getAttribute("aria-expanded"),
      ).toBe("true"),
    );
    expect(navGroup("section.analytics")!.getAttribute("aria-expanded")).toBe(
      "false",
    );
    // 折叠分组的子项不渲染进 DOM
    expect(navItem("item.dataQuality")).toBeNull();

    await user.click(navGroup("section.analytics")!);

    expect(navGroup("section.analytics")!.getAttribute("aria-expanded")).toBe(
      "true",
    );
    expect(navItem("item.dataQuality")).not.toBeNull();

    // 展开状态不落盘（旧实现的 menu.openKeys 只写不读，已随重构移除）
    expect(localStorage.getItem("menu.openKeys")).toBeNull();
    const layoutStored = localStorage.getItem("easy-ai-layout-v1");
    if (layoutStored) {
      expect(JSON.parse(layoutStored).state).not.toHaveProperty("expandedCodes");
    }
  });

  it("切换用户后清空上一位用户手动展开的分组", async () => {
    // AppLayout 不会因换人重挂：展开状态必须显式随 user id 重置，否则
    // 用户 B 会继承用户 A 手动展开的分组（如 systemConfig）。
    useAuthStore.setState({
      user: { id: 1, username: "alice" } as never,
    });
    vi.mocked(fetchMenuConfig).mockResolvedValue(twoSectionConfig);
    const user = userEvent.setup();
    renderLayout("/chat");

    await waitFor(() => expect(navGroup("section.analytics")).not.toBeNull());
    await user.click(navGroup("section.analytics")!);
    expect(navGroup("section.analytics")!.getAttribute("aria-expanded")).toBe(
      "true",
    );
    expect(navItem("item.dataQuality")).not.toBeNull();

    // 原地换人（同一路由、同一挂载）：菜单重新拉取，展开集合同步重置。
    act(() => {
      useAuthStore.setState({
        user: { id: 2, username: "bob" } as never,
      });
    });

    await waitFor(() =>
      expect(
        navGroup("section.analytics")?.getAttribute("aria-expanded"),
      ).toBe("false"),
    );
    expect(navItem("item.dataQuality")).toBeNull();
    await waitFor(() =>
      expect(
        navGroup("section.aiAgent")!.getAttribute("aria-expanded"),
      ).toBe("true"),
    );
  });

  it("selected key matches current path", async () => {
    vi.mocked(fetchMenuConfig).mockResolvedValue(twoSectionConfig);
    renderLayout("/data-quality");

    // 当前路由所在分组会被展开，叶子项以 aria-current 标记
    await waitFor(() => expect(navItem("item.dataQuality")).not.toBeNull());
    expect(navItem("item.dataQuality")!.getAttribute("aria-current")).toBe("page");
  });

  it("选中的菜单项按**最长路径**匹配（子路径不被父路径抢走）", async () => {
    // P5 定义页回归：/workflow 是 /workflow/definitions 的**前缀** ⇒ 若按
    // 「先匹配到谁算谁」，定义页的页头标题与菜单高亮会停在「工作流实例」上
    // （用户看到的是另一个页面的名字）。正确口径 = **最长匹配**。
    const nestedConfig = {
      version: "2026-11-17",
      sections: [
        {
          code: "section.bizConfig",
          labelKey: "menu.section.bizConfig",
          iconCode: "setting",
          sortOrder: 300,
          permissionCode: null,
          roles: [],
          path: null,
          children: [
            {
              code: "item.workflowInstances",
              labelKey: "menu.item.workflowInstances",
              iconCode: "workflow",
              sortOrder: 377,
              permissionCode: null,
              roles: [],
              path: "/workflow",
            },
            {
              code: "item.workflowDefinitions",
              labelKey: "menu.item.workflowDefinitions",
              iconCode: "workflow",
              sortOrder: 379,
              permissionCode: null,
              roles: [],
              path: "/workflow/definitions",
            },
          ],
        },
      ],
    };
    vi.mocked(fetchMenuConfig).mockResolvedValue(nestedConfig);
    renderLayout("/workflow/definitions");

    const header = document.querySelector("header")!;
    await waitFor(() => expect(navGroup("section.bizConfig")).not.toBeNull());
    expect(header.textContent).toContain("工作流定义");
    expect(header.textContent).not.toContain("工作流实例");

    await waitFor(() =>
      expect(navItem("item.workflowDefinitions")).not.toBeNull(),
    );
    expect(
      navItem("item.workflowDefinitions")!.getAttribute("aria-current"),
    ).toBe("page");
    expect(
      navItem("item.workflowInstances")!.getAttribute("aria-current"),
    ).toBeNull();
  });

  it("系统信息配置（section.systemConfig）始终折叠：localStorage 残留也过滤", async () => {
    // feat-user-onboarding-ext (2026-09-20)：系统信息配置 menu 默认折叠。
    // 新结构 mount 时只从 DEFAULT_OPENED_SECTIONS ∪ 当前路由分组初始化，
    // 完全不读 localStorage ⇒ 旧残留不可能把分组带开。
    const withSystemConfig = {
      version: "2026-09-20",
      sections: [
        ...twoSectionConfig.sections,
        {
          code: "section.systemConfig",
          labelKey: "menu.section.systemConfig",
          iconCode: "api",
          sortOrder: 500,
          permissionCode: null,
          roles: [],
          path: null,
          children: [
            {
              code: "item.systemModels",
              labelKey: "menu.item.models",
              iconCode: "robot",
              sortOrder: 510,
              permissionCode: null,
              roles: [],
              path: "/models",
            },
          ],
        },
      ],
    };
    localStorage.setItem(
      "menu.openKeys",
      JSON.stringify(["section.systemConfig", "section.aiAgent"]),
    );
    vi.mocked(fetchMenuConfig).mockResolvedValue(withSystemConfig);
    renderLayout("/chat");

    await waitFor(() => expect(navGroup("section.systemConfig")).not.toBeNull());
    expect(
      navGroup("section.systemConfig")!.getAttribute("aria-expanded"),
    ).toBe("false");
    // 折叠 ⇒ 子项不进 DOM
    expect(document.getElementById("nav-group-section.systemConfig")).toBeNull();
    // AI Agent 仍按默认展开（不受误伤）——展开集合在 effect 里写入，须等待
    await waitFor(() =>
      expect(
        navGroup("section.aiAgent")!.getAttribute("aria-expanded"),
      ).toBe("true"),
    );
  });
});

// 响应式导航（设计 §4/§7）：1024–1439 图标轨 + 浮层；<768 Drawer。
describe("AppLayout 响应式导航", () => {
  const responsiveConfig = {
    version: "2026-11-30",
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
          {
            code: "item.chat",
            labelKey: "menu.item.chat",
            iconCode: "message",
            sortOrder: 110,
            permissionCode: null,
            roles: [],
            path: "/chat",
          },
        ],
      },
    ],
  };

  function setViewport(matchingQuery: string): void {
    const media = (query: string) => ({
      matches: query === matchingQuery,
      media: query,
      onchange: null,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
      addListener: () => undefined,
      removeListener: () => undefined,
      dispatchEvent: () => false,
    });
    Object.defineProperty(window, "matchMedia", {
      writable: true,
      configurable: true,
      value: media as unknown as typeof window.matchMedia,
    });
  }

  afterEach(() => {
    // 恢复 setup.ts 的「所有 query 都不命中」桩，避免污染其它用例。
    Object.defineProperty(window, "matchMedia", {
      writable: true,
      configurable: true,
      value: ((query: string) => ({
        matches: false,
        media: query,
        onchange: null,
        addEventListener: () => undefined,
        removeEventListener: () => undefined,
        addListener: () => undefined,
        removeListener: () => undefined,
        dispatchEvent: () => false,
      })) as unknown as typeof window.matchMedia,
    });
  });

  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
    useLayoutStore.setState({ sidebarMode: "auto" });
  });

  function renderResponsive(initialPath = "/chat") {
    return render(
      <ThemedRoot>
        <MemoryRouter initialEntries={[initialPath]}>
          <Routes>
            <Route element={<AppLayout />}>
              <Route path="/chat" element={<div>聊天页</div>} />
            </Route>
          </Routes>
        </MemoryRouter>
      </ThemedRoot>
    );
  }

  it("1024–1439：图标轨点击打开浮层，Esc 关闭并恢复焦点", async () => {
    setViewport(VIEWPORT_QUERIES.desktop);
    vi.mocked(fetchMenuConfig).mockResolvedValue(responsiveConfig);
    const user = userEvent.setup();
    renderResponsive();

    const railButton = await waitFor(() => {
      const button = document.querySelector(
        '[data-rail-section="section.aiAgent"]',
      );
      expect(button).not.toBeNull();
      return button as HTMLElement;
    });

    // 图标轨模式不渲染停靠面板
    expect(document.querySelector('[data-variant="docked"]')).toBeNull();
    await user.click(railButton);

    const flyout = await waitFor(() => {
      const dialog = document.querySelector('[role="dialog"]');
      expect(dialog).not.toBeNull();
      return dialog as HTMLElement;
    });
    expect(flyout.textContent).toContain("AI Agent");

    await user.keyboard("{Escape}");
    await waitFor(() =>
      expect(document.querySelector('[role="dialog"]')).toBeNull(),
    );
    expect(document.activeElement).toBe(railButton);
  });

  it("<768：使用 antd Drawer，汉堡按钮打开导航", async () => {
    setViewport(VIEWPORT_QUERIES.mobile);
    vi.mocked(fetchMenuConfig).mockResolvedValue(responsiveConfig);
    const user = userEvent.setup();
    renderResponsive();

    // 移动端不渲染悬浮侧栏
    expect(document.querySelector('[data-mode="drawer"]')).not.toBeNull();
    expect(document.querySelector('[data-rail-section]')).toBeNull();
    const hamburger = screen.getByRole("button", { name: "打开菜单" });

    await user.click(hamburger);

    await waitFor(() =>
      expect(screen.getAllByText("AI Agent").length).toBeGreaterThan(0),
    );
    expect(document.querySelector(".ant-drawer-open")).not.toBeNull();
    // Drawer 内确实渲染了可展开的导航分组
    await waitFor(() =>
      expect(navGroup("section.aiAgent")).not.toBeNull(),
    );
  });
});

// 顶栏面包屑一级可点击 + 铃铛旁首页快捷入口（批 6 用户需求）。
describe("AppLayout 顶栏导航", () => {
  beforeEach(() => {
    localStorage.clear();
    useThemeStore.setState({ isDark: false });
    useLayoutStore.setState({ sidebarMode: "auto" });
  });

  function renderLayoutWithMenu() {
    (fetchMenuConfig as unknown as ReturnType<typeof vi.fn>).mockResolvedValue({
      version: "1",
      sections: [
        {
          code: "section.procurement",
          labelKey: "menu.section.procurement",
          iconCode: null,
          sortOrder: 100,
          permissionCode: null,
          roles: [],
          path: null,
          children: [
            {
              code: "item.procurementCopilot",
              labelKey: "menu.item.procurementCopilot",
              iconCode: null,
              sortOrder: 110,
              permissionCode: null,
              roles: [],
              path: "/procurement/copilot",
            },
          ],
        },
      ],
    });
    return render(
      <ThemedRoot>
        <MemoryRouter initialEntries={["/procurement/copilot"]}>
          <Routes>
            <Route element={<AppLayout />}>
              <Route path="/procurement/copilot" element={<div>Copilot 页</div>} />
              <Route path="/home" element={<div>首页</div>} />
            </Route>
          </Routes>
        </MemoryRouter>
      </ThemedRoot>
    );
  }

  it("面包屑一级渲染为可点击链接（跳该类首个可见子页）", async () => {
    renderLayoutWithMenu();
    const link = await screen.findByTestId("breadcrumb-section-link");
    expect(link.tagName).toBe("BUTTON");
    expect(link).toHaveTextContent("采购协同");
  });

  it("铃铛旁有首页快捷入口", async () => {
    renderLayoutWithMenu();
    const shortcut = await screen.findByTestId("topbar-home-shortcut");
    expect(shortcut).toBeInTheDocument();
    expect(shortcut.getAttribute("aria-label")).toBe("首页快捷入口");
  });
});
