/** NAV-09 · App 路由接线集成测试（/applications、/procurement layout、根重定向）。
 *
 * 使用真实 App + AppLayout 路由树（不复制路由表），mock 仅停留在 API/页面边界。
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

import App from "../App";
import ThemedRoot from "../components/common/ThemedRoot";
import { useAuthStore } from "../stores/authStore";
import { useAiAppDirectoryStore } from "../stores/aiAppDirectoryStore";
import { useHomeFavoritesStore } from "../stores/homeFavoritesStore";
import { useLayoutStore } from "../stores/layoutStore";
import { useThemeStore } from "../stores/themeStore";
import { resetUnsavedChangesGuard } from "../navigation/unsavedChangesGuard";
import { clearNavigationPreferences } from "../navigation/navigationPreferences";
import type { MenuConfig, NavigationConfig } from "../types/menuConfig";
import { loadNavFixture } from "./navTestFixtures";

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

const aiApi = vi.hoisted(() => ({
  listMyAiApplications: vi.fn().mockResolvedValue({ items: [], total: 0 }),
  resolveMyAiApplication: vi.fn(),
}));
vi.mock("../api/aiApplications", () => aiApi);

vi.mock("../api/agentOrchestrationApi", () => ({
  listOrchestrations: vi.fn().mockResolvedValue([]),
}));
vi.mock("../api/branding", () => ({
  fetchBranding: vi.fn().mockRejectedValue(new Error("offline")),
}));
vi.mock("../components/MessageBell", () => ({
  default: () => null,
}));

// 采购页面自身有独立测试；这里用哨兵验证路由与唯一 Outlet。
vi.mock("../pages/ProcurementRfqPage", () => ({
  default: () => <div data-testid="page-procurement-rfq">ProcurementRfqPage</div>,
}));
vi.mock("../pages/ProcurementChasePage", () => ({
  default: () => <div data-testid="page-procurement-chase">ProcurementChasePage</div>,
}));
vi.mock("../pages/ProcurementBindingsPage", () => ({
  default: () => <div data-testid="page-procurement-bindings">ProcurementBindingsPage</div>,
}));
vi.mock("../pages/ProcurementKnowledgePage", () => ({
  default: () => <div data-testid="page-procurement-knowledge">ProcurementKnowledgePage</div>,
}));
vi.mock("../pages/ProcurementAgentCatalogPage", () => ({
  default: () => <div data-testid="page-procurement-agents">ProcurementAgentCatalogPage</div>,
}));
vi.mock("../pages/ProcurementCopilotPage", () => ({
  default: () => <div data-testid="page-procurement-copilot">ProcurementCopilotPage</div>,
}));
vi.mock("../pages/ProcurementPendingDeliveryPage", () => ({
  default: () => (
    <div data-testid="page-procurement-pending">ProcurementPendingDeliveryPage</div>
  ),
}));

function httpError(status: number, code: string, message: string): Error {
  return Object.assign(new Error(message), { status, code });
}

function mergeProcurementWithHome(): NavigationConfig {
  return { ...loadNavFixture("procurement"), utilities: [homeUtility()] };
}

function homeUtility() {
  const fixture = loadNavFixture("business");
  return fixture.utilities[0];
}

const LEGACY_PROCUREMENT: MenuConfig = {
  version: "2026-09-01",
  sections: [
    {
      code: "section.procurement",
      labelKey: "menu.section.procurement",
      iconCode: "workflow",
      sortOrder: 270,
      permissionCode: null,
      roles: [],
      path: null,
      children: [
        {
          code: "item.procurementChase",
          labelKey: "menu.item.procurementChase",
          iconCode: "partition",
          sortOrder: 10,
          permissionCode: null,
          roles: [],
          path: "/procurement/chase",
        },
      ],
    },
  ],
};

function renderApp(path: string) {
  return render(
    <ThemedRoot>
      <MemoryRouter initialEntries={[path]}>
        <App />
      </MemoryRouter>
    </ThemedRoot>,
  );
}

function setAdminUser(): void {
  useAuthStore.setState({
    token: "test-token",
    user: {
      id: 1,
      username: "admin",
      displayName: "管理员",
      email: null,
      enabled: true,
      mustChangePassword: false,
      roles: ["admin"],
      organizations: ["IT"],
      tenantId: "default",
      lastLoginAt: null,
    },
    mustChangePassword: false,
  });
}

describe("NAV-09 App 路由接线", () => {
  beforeEach(() => {
    navMock.mockReset();
    legacyMock.mockReset();
    homeApi.fetchHomeFavorites.mockReset().mockResolvedValue([]);
    homeApi.saveHomeFavorites
      .mockReset()
      .mockImplementation(async (codes: string[]) => codes);
    aiApi.listMyAiApplications
      .mockReset()
      .mockResolvedValue({ items: [], total: 0 });
    setAdminUser();
    useAiAppDirectoryStore.getState().reset();
    useHomeFavoritesStore.getState().reset();
    useThemeStore.setState({ isDark: false });
    useLayoutStore.setState({ sidebarMode: "auto" });
    resetUnsavedChangesGuard();
    localStorage.clear();
  });

  afterEach(() => {
    clearNavigationPreferences();
    resetUnsavedChangesGuard();
    useAiAppDirectoryStore.getState().reset();
    useHomeFavoritesStore.getState().reset();
  });

  it("centers：/applications 由 Outlet 导航叶驱动应用目录，零旧菜单请求", async () => {
    navMock.mockResolvedValue(mergeProcurementWithHome());
    legacyMock.mockResolvedValue({ version: "0", sections: [] });
    renderApp("/applications");

    await waitFor(() =>
      expect(screen.getByTestId("application-directory-page")).toBeInTheDocument(),
    );
    expect(
      screen.getByTestId("application-directory-procurement-card"),
    ).toBeInTheDocument();
    expect(
      screen.getByTestId("application-directory-procurement-leaf-item.procurementCopilot"),
    ).toBeInTheDocument();
    expect(
      screen.getByTestId("application-directory-procurement-leaf-item.procurementChase"),
    ).toBeInTheDocument();
    expect(
      screen.getByTestId(
        "application-directory-procurement-leaf-item.procurementPendingDelivery",
      ),
    ).toBeInTheDocument();
    expect(legacyMock).not.toHaveBeenCalled();
  });

  it("centers 空授权：/applications 得到空数组受控态，不回退旧菜单", async () => {
    navMock.mockResolvedValue({
      version: "nav-v1",
      configVersion: "nav-config-v1",
      centers: [],
      utilities: [],
      warnings: [],
    });
    legacyMock.mockResolvedValue(LEGACY_PROCUREMENT);
    renderApp("/applications");

    await waitFor(() =>
      expect(screen.getByTestId("center-empty")).toBeInTheDocument(),
    );
    expect(screen.queryByTestId("application-directory-page")).toBeNull();
    expect(legacyMock).not.toHaveBeenCalled();
  });

  it("legacy：/applications 回退旧 /menu-config 来源", async () => {
    navMock.mockRejectedValue(httpError(404, "NAV_CENTERS_DISABLED", "新导航未启用"));
    legacyMock.mockResolvedValue(LEGACY_PROCUREMENT);
    renderApp("/applications");

    await waitFor(() =>
      expect(
        screen.getByTestId("application-directory-procurement-card"),
      ).toBeInTheDocument(),
    );
    expect(
      screen.getByTestId("application-directory-procurement-leaf-item.procurementChase"),
    ).toBeInTheDocument();
    expect(legacyMock).toHaveBeenCalled();
  });

  it("centers：/procurement/chase 被唯一 layout 包裹并渲染子页面与工作区导航", async () => {
    navMock.mockResolvedValue(mergeProcurementWithHome());
    legacyMock.mockResolvedValue({ version: "0", sections: [] });
    renderApp("/procurement/chase");

    await waitFor(() =>
      expect(screen.getByTestId("page-procurement-chase")).toBeInTheDocument(),
    );
    expect(screen.getAllByTestId("procurement-workspace")).toHaveLength(1);
    expect(screen.getAllByTestId("page-procurement-chase")).toHaveLength(1);
    expect(screen.getByTestId("procurement-workspace-nav")).toBeInTheDocument();
    expect(
      screen.getByTestId("procurement-workspace-nav-item.procurementChase"),
    ).toHaveAttribute("aria-current", "page");
    expect(
      screen.queryByTestId("procurement-workspace-nav-item.procurementRfq"),
    ).toBeNull();
    expect(legacyMock).not.toHaveBeenCalled();
  });

  it("centers：/procurement 根路由重定向到优先级最高的有权子页（copilot）", async () => {
    navMock.mockResolvedValue(mergeProcurementWithHome());
    legacyMock.mockResolvedValue({ version: "0", sections: [] });
    renderApp("/procurement");

    await waitFor(() =>
      expect(screen.getByTestId("page-procurement-copilot")).toBeInTheDocument(),
    );
    expect(screen.getAllByTestId("procurement-workspace")).toHaveLength(1);
    expect(legacyMock).not.toHaveBeenCalled();
  });

  it("centers：无 copilot 仅催货权限时 /procurement 根重定向到 chase", async () => {
    const fixture = loadNavFixture("procurement");
    const chaseOnly: NavigationConfig = {
      ...fixture,
      centers: fixture.centers.map((center) => ({
        ...center,
        children: center.children.map((child) =>
          child.kind === "group"
            ? {
                ...child,
                children: child.children.filter(
                  (page) => page.code === "item.procurementChase",
                ),
              }
            : child,
        ),
      })),
    };
    navMock.mockResolvedValue({ ...chaseOnly, utilities: [homeUtility()] });
    legacyMock.mockResolvedValue({ version: "0", sections: [] });
    renderApp("/procurement");

    await waitFor(() =>
      expect(screen.getByTestId("page-procurement-chase")).toBeInTheDocument(),
    );
  });

  it("centers：无权直达隐藏采购子页不高亮，给出越范围提示且不渲染隐藏导航项", async () => {
    navMock.mockResolvedValue(mergeProcurementWithHome());
    legacyMock.mockResolvedValue({ version: "0", sections: [] });
    renderApp("/procurement/rfq");

    await waitFor(() =>
      expect(
        screen.getByTestId("procurement-workspace-out-of-scope"),
      ).toBeInTheDocument(),
    );
    expect(
      screen.queryByTestId("procurement-workspace-nav-item.procurementRfq"),
    ).toBeNull();
    expect(
      screen.getByTestId("procurement-workspace-nav-item.procurementChase"),
    ).not.toHaveAttribute("aria-current");
  });

  it("legacy：/procurement/chase 走旧菜单叶并保留原路径", async () => {
    navMock.mockRejectedValue(httpError(404, "NAV_CENTERS_DISABLED", "新导航未启用"));
    legacyMock.mockResolvedValue(LEGACY_PROCUREMENT);
    renderApp("/procurement/chase");

    await waitFor(() =>
      expect(
        screen.getByTestId("procurement-workspace-nav-item.procurementChase"),
      ).toBeInTheDocument(),
    );
    expect(screen.getByTestId("page-procurement-chase")).toBeInTheDocument();
    expect(screen.getAllByTestId("procurement-workspace")).toHaveLength(1);
    expect(legacyMock).toHaveBeenCalled();
  });
});
