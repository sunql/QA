/** NAV-09 · 视角单一真值（URL）与 DataPerspectiveProvider 集成测试。 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, useLocation } from "react-router-dom";

import { useDataPerspective } from "../pages/data-perspective/DataPerspectiveContext";
import { useAuthStore } from "../stores/authStore";
import { useLayoutStore } from "../stores/layoutStore";
import { useThemeStore } from "../stores/themeStore";
import { clearNavigationPreferences } from "../navigation/navigationPreferences";
import { resetUnsavedChangesGuard } from "../navigation/unsavedChangesGuard";
import type { NavPage, NavigationConfig } from "../types/menuConfig";
import { NAVIGATION_WARNINGS_LOG_TAG } from "../navigation/navigationDiagnostics";
import type { NavigationResponse } from "../pages/data-perspective/dataPerspective";
import { loadNavFixture } from "./navTestFixtures";
import {
  center,
  dualPerspectiveNav,
  httpError,
  leaf,
  navConfig,
  navGroup,
  navItem,
  originalMatchMedia,
  PageProbe,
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

function PerspectiveProbe(): JSX.Element {
  const location = useLocation();
  const context = useDataPerspective();
  return (
    <div data-testid="perspective-probe">
      <span data-testid="probe-path">{location.pathname + location.search}</span>
      <span data-testid="probe-perspective">{context.perspective ?? "none"}</span>
      <span data-testid="probe-requested">
        {context.requestedPerspective ?? "none"}
      </span>
      <span data-testid="probe-fallback">{String(context.fallbackApplied)}</span>
      <span data-testid="probe-available">
        {context.availablePerspectives.join(",")}
      </span>
      <span data-testid="probe-nav-centers">
        {context.navigation
          ? context.navigation.centers.map((center) => center.code).join(",")
          : "none"}
      </span>
    </div>
  );
}

const probeRoutes = (
  <>
    <Route path="business-objects" element={<PerspectiveProbe />} />
    <Route path="local-import" element={<PerspectiveProbe />} />
    <Route path="data-domains" element={<PerspectiveProbe />} />
    <Route path="home" element={<PerspectiveProbe />} />
  </>
);

const LEGACY_CONFIG = {
  version: "2026-09-01",
  sections: [
    {
      code: "section.aiAgent",
      labelKey: "AI Agent",
      iconCode: "robot",
      sortOrder: 100,
      permissionCode: null,
      roles: [],
      path: null,
      children: [
        {
          code: "item.home",
          labelKey: "首页",
          iconCode: "appstore",
          sortOrder: 10,
          permissionCode: null,
          roles: [],
          path: "/home",
        },
      ],
    },
  ],
};

function utilityPage(
  code: string,
  labelKey: string,
  path: string,
  sortOrder = 10,
): NavPage {
  return {
    code,
    kind: "page",
    labelKey,
    iconCode: null,
    sortOrder,
    path,
    placement: "utility",
    flag: null,
    presentationId: `${code}#utility`,
    canonical: true,
    aliasOf: null,
    presentations: [],
  };
}

describe("NAV-09 视角 URL 单一真值与 Provider", () => {
  beforeEach(() => {
    navMock.mockReset();
    legacyMock.mockReset();
    homeApi.fetchHomeFavorites.mockReset().mockResolvedValue([]);
    homeApi.saveHomeFavorites
      .mockReset()
      .mockImplementation(async (codes: string[]) => codes);
    localStorage.clear();
    resetUnsavedChangesGuard();
    useThemeStore.setState({ isDark: false });
    useLayoutStore.setState({ sidebarMode: "auto" });
    useAuthStore.setState({ token: null, user: { id: 1, username: "u1" } as never });
    navMock.mockResolvedValue(dualPerspectiveNav());
    legacyMock.mockResolvedValue(LEGACY_CONFIG);
  });

  afterEach(() => {
    Object.defineProperty(window, "matchMedia", {
      writable: true,
      configurable: true,
      value: originalMatchMedia,
    });
    clearNavigationPreferences();
    resetUnsavedChangesGuard();
  });

  it("URL ?perspective=technical 驱动外壳与 Provider 同一真值，导航含真实 centers", async () => {
    renderShell({
      path: "/business-objects?perspective=technical",
      extraRoutes: probeRoutes,
    });
    await waitFor(() =>
      expect(screen.getByTestId("perspective-probe")).toBeInTheDocument(),
    );
    expect(screen.getByTestId("probe-perspective")).toHaveTextContent("technical");
    expect(screen.getByTestId("probe-requested")).toHaveTextContent("technical");
    expect(screen.getByTestId("probe-available")).toHaveTextContent(
      "business,technical",
    );
    expect(screen.getByTestId("probe-nav-centers")).toHaveTextContent("center.data");
    expect(navGroup("group.data.tech.ingest")).not.toBeNull();
    expect(navGroup("group.data.business.architecture")).toBeNull();
    const switcher = screen.getByTestId("perspective-switch");
    expect(
      within(switcher).getByRole("button", { name: "技术视角" }),
    ).toHaveAttribute("aria-pressed", "true");
  });

  it("非法 URL 视角回落该中心默认（业务视角）并标记 fallbackApplied", async () => {
    renderShell({
      path: "/local-import?perspective=bogus",
      extraRoutes: probeRoutes,
    });
    await waitFor(() =>
      expect(screen.getByTestId("perspective-probe")).toBeInTheDocument(),
    );
    expect(screen.getByTestId("probe-requested")).toHaveTextContent("bogus");
    expect(screen.getByTestId("probe-perspective")).toHaveTextContent("business");
    expect(screen.getByTestId("probe-fallback")).toHaveTextContent("true");
    expect(navGroup("group.data.business.architecture")).not.toBeNull();
    expect(navGroup("group.data.tech.ingest")).toBeNull();
  });

  it("单视角中心的非法 URL 视角回落该中心唯一视角", async () => {
    navMock.mockResolvedValue(loadNavFixture("technical"));
    renderShell({
      path: "/local-import?perspective=business",
      extraRoutes: probeRoutes,
    });
    await waitFor(() =>
      expect(navItem("item.localImport")).not.toBeNull(),
    );
    expect(screen.getByTestId("probe-perspective")).toHaveTextContent("technical");
    expect(screen.getByTestId("probe-available")).toHaveTextContent("technical");
    expect(screen.queryByTestId("perspective-switch")).toBeNull();
    expect(navGroup("group.data.tech.ingest")).not.toBeNull();
  });

  it("切换视角写 ?perspective= 并保留 tab/draftKey/view/domain/q/status/page", async () => {
    const user = userEvent.setup();
    renderShell({
      path: "/business-objects?tab=class&draftKey=ont08-7&view=card&domain=PROC&q=%E4%BE%9B&status=bound&page=2",
      extraRoutes: probeRoutes,
    });
    await waitFor(() => expect(navItem("item.businessObjects")).not.toBeNull());
    const switcher = screen.getByTestId("perspective-switch");
    await user.click(within(switcher).getByRole("button", { name: "技术视角" }));
    await waitFor(() =>
      expect(screen.getByTestId("probe-path").textContent).toContain("/local-import"),
    );
    const currentPath = screen.getByTestId("probe-path").textContent ?? "";
    const url = new URL(`http://example.test${currentPath}`);
    expect(url.pathname).toBe("/local-import");
    expect(url.searchParams.get("perspective")).toBe("technical");
    expect(url.searchParams.get("tab")).toBe("class");
    expect(url.searchParams.get("draftKey")).toBe("ont08-7");
    expect(url.searchParams.get("view")).toBe("card");
    expect(url.searchParams.get("domain")).toBe("PROC");
    expect(url.searchParams.get("q")).toBe("供");
    expect(url.searchParams.get("status")).toBe("bound");
    expect(url.searchParams.get("page")).toBe("2");
    expect(navGroup("group.data.tech.ingest")).not.toBeNull();
    expect(navGroup("group.data.business.architecture")).toBeNull();
    expect(screen.getByTestId("probe-perspective")).toHaveTextContent("technical");
  });

  it("视角切换保留对象上下文：目标视角可见同一叶子时原地保留路径/筛选/草稿参数", async () => {
    const user = userEvent.setup();
    const sharedPage = (perspective: "business" | "technical") =>
      leaf("item.businessObjects", "/business-objects", 10, {
        labelKey: "业务对象",
        presentationId: `item.businessObjects#${perspective}`,
        presentations: [
          {
            id: `item.businessObjects#${perspective}`,
            perspective,
            canonical: true,
            labelKey: "业务对象",
          },
        ],
      });
    navMock.mockResolvedValue(
      navConfig([
        center(
          "center.data",
          40,
          [
            {
              code: "group.data.business.architecture",
              kind: "group",
              labelKey: "业务架构",
              sortOrder: 10,
              perspectives: ["business"],
              children: [sharedPage("business")],
            },
            {
              code: "group.data.tech.ingest",
              kind: "group",
              labelKey: "数据接入与初始化",
              sortOrder: 60,
              perspectives: ["technical"],
              children: [sharedPage("technical")],
            },
          ],
          { perspectives: ["business", "technical"], defaultPerspective: "business" },
        ),
      ]),
    );
    renderShell({
      path: "/business-objects/OBJ-001?view=card&draftKey=d1&q=%E4%BE%9B&perspective=business",
    });
    await waitFor(() =>
      expect(screen.getByTestId("page-path")).toHaveTextContent(
        "/business-objects/OBJ-001?view=card",
      ),
    );
    const switcher = screen.getByTestId("perspective-switch");
    await user.click(
      within(switcher).getByRole("button", { name: "技术视角" }),
    );
    await waitFor(() => {
      const path = screen.getByTestId("page-path").textContent ?? "";
      const url = new URL(`http://example.test${path}`);
      expect(url.pathname).toBe("/business-objects/OBJ-001");
      expect(url.searchParams.get("perspective")).toBe("technical");
      expect(url.searchParams.get("view")).toBe("card");
      expect(url.searchParams.get("draftKey")).toBe("d1");
      expect(url.searchParams.get("q")).toBe("供");
    });
  });

  it("切回默认视角清除 ?perspective= 并保留其它 query", async () => {
    const user = userEvent.setup();
    renderShell({
      path: "/local-import?perspective=technical&view=list&tab=class&draftKey=k",
      extraRoutes: probeRoutes,
    });
    await waitFor(() => expect(navItem("item.localImport")).not.toBeNull());
    const switcher = screen.getByTestId("perspective-switch");
    await user.click(within(switcher).getByRole("button", { name: "业务视角" }));
    await waitFor(() =>
      expect(screen.getByTestId("probe-path").textContent).toContain("/data-domains"),
    );
    const currentPath = screen.getByTestId("probe-path").textContent ?? "";
    const url = new URL(`http://example.test${currentPath}`);
    expect(url.pathname).toBe("/data-domains");
    expect(url.searchParams.has("perspective")).toBe(false);
    expect(url.searchParams.get("view")).toBe("list");
    expect(url.searchParams.get("tab")).toBe("class");
    expect(url.searchParams.get("draftKey")).toBe("k");
    expect(navGroup("group.data.business.architecture")).not.toBeNull();
    expect(navGroup("group.data.tech.ingest")).toBeNull();
  });

  it("换人清空 URL 视角（保留其它 query）", async () => {
    renderShell({
      path: "/business-objects?perspective=technical&view=card",
      extraRoutes: probeRoutes,
    });
    await waitFor(() =>
      expect(screen.getByTestId("perspective-probe")).toBeInTheDocument(),
    );
    expect(screen.getByTestId("probe-path").textContent).toBe(
      "/business-objects?perspective=technical&view=card",
    );
    act(() => {
      useAuthStore.setState({
        user: { id: 2, username: "u2" } as never,
      });
    });
    await waitFor(() =>
      expect(screen.getByTestId("probe-path").textContent).toBe(
        "/business-objects?view=card",
      ),
    );
  });

  it("首次登录恢复（null → 用户）不清深链 URL 视角", async () => {
    useAuthStore.setState({ user: null });
    renderShell({
      path: "/local-import?perspective=technical",
      extraRoutes: probeRoutes,
    });
    await waitFor(() =>
      expect(screen.getByTestId("perspective-probe")).toBeInTheDocument(),
    );
    act(() => {
      useAuthStore.setState({ user: { id: 3, username: "u3" } as never });
    });
    await waitFor(() => expect(railCenter("center.data")).not.toBeNull());
    expect(screen.getByTestId("probe-path").textContent).toBe(
      "/local-import?perspective=technical",
    );
  });

  it("legacy 模式 Provider 收到 null 导航与空视角，不伪造新导航", async () => {
    navMock.mockRejectedValue(httpError(404, "NAV_CENTERS_DISABLED", "新导航未启用"));
    renderShell({ path: "/home", extraRoutes: probeRoutes });
    await waitFor(() =>
      expect(screen.getByTestId("perspective-probe")).toBeInTheDocument(),
    );
    expect(screen.getByTestId("probe-nav-centers")).toHaveTextContent("none");
    expect(screen.getByTestId("probe-perspective")).toHaveTextContent("none");
    expect(screen.getByTestId("probe-available")).toBeEmptyDOMElement();
    expect(railCenter("center.data")).toBeNull();
  });

  it("切换视角后 URL 可刷新恢复（同一路径/参数重新挂载仍为技术视角）", async () => {
    renderShell({ path: "/local-import?perspective=technical&view=list" });
    await waitFor(() => expect(railCenter("center.data")).not.toBeNull());
    expect(navGroup("group.data.tech.ingest")).not.toBeNull();
    expect(screen.getByTestId("page-path").textContent).toBe(
      "/local-import?perspective=technical&view=list",
    );
    const switcher = screen.getByTestId("perspective-switch");
    expect(
      within(switcher).getByRole("button", { name: "技术视角" }),
    ).toHaveAttribute("aria-pressed", "true");
  });

  it("NavigationConfig 与 NAV-05 NavigationResponse 类型已对齐（iconCode 可空）", () => {
    const navWithNullIcon: NavigationConfig = {
      version: "nav-v1",
      configVersion: "nav-config-v1",
      centers: [
        {
          code: "center.data",
          kind: "center",
          labelKey: "nav.center.data",
          shortLabelKey: "nav.center.data.short",
          iconCode: null,
          sortOrder: 40,
          perspectives: ["business"],
          defaultPerspective: "business",
          children: [
            {
              code: "group.data.business.x",
              kind: "group",
              labelKey: "组",
              sortOrder: 10,
              perspectives: ["business"],
              children: [],
            },
          ],
        },
      ],
      utilities: [],
      warnings: [],
    };
    const response: NavigationResponse = navWithNullIcon;
    expect(response.centers[0].iconCode).toBeNull();
    expect(PageProbe).toBeDefined();
  });

  it("外壳消费导航 utilities（UserMenu）并记录 warnings 诊断但不展示给用户", async () => {
    const warnSpy = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    const nav = dualPerspectiveNav();
    const base = loadNavFixture("business").utilities[0];
    navMock.mockResolvedValue({
      ...nav,
      utilities: [
        base,
        utilityPage("item.changePassword", "menu.item.changePassword", "/change-password", 20),
        utilityPage("item.exportCenter", "导出中心", "/export-center", 30),
      ],
      warnings: [{ code: "item.bad", reason: "DUPLICATE_CODE" }],
    });
    const user = userEvent.setup();
    renderShell({ path: "/business-objects" });
    await waitFor(() => expect(navItem("item.businessObjects")).not.toBeNull());
    expect(warnSpy).toHaveBeenCalledWith(NAVIGATION_WARNINGS_LOG_TAG, [
      { code: "item.bad", reason: "DUPLICATE_CODE" },
    ]);
    expect(screen.queryByText(/DUPLICATE_CODE/)).toBeNull();
    await user.click(screen.getByText("u1"));
    expect(await screen.findByText("导出中心")).toBeInTheDocument();
    await user.click(screen.getByText("导出中心"));
    await waitFor(() =>
      expect(screen.getByTestId("page-path").textContent).toBe("/export-center"),
    );
    warnSpy.mockRestore();
  });
});
