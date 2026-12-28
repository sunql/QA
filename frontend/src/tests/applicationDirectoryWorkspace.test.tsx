/** NAV-06 · 采购协同工作区（P0）：局部导航、高亮、收藏、返回目录、深链与授权边界。
 *
 * 覆盖：
 * - 按工作区有效叶码渲染子页（默认 Copilot；只有催货时直达催货；隐藏三项不因聚合显示）；
 * - 保留原路径：导航链接指向旧路径、创建器返回目录 `/applications`、应用内深链带 query 仍高亮；
 * - 已撤权收藏不暴露应用（收藏与有效叶取交集）；
 * - 无授权不渲染导航/子页；legacy 菜单失败显示错误与重试（不冒充空结果）；
 * - 请求次数：显式传叶/收藏时不发请求；legacy 时菜单与收藏各一次；
 * - 工作区根地址重定向：默认 Copilot / 首个合法子页 / 无授权 403。
 */

import { useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ConfigProvider } from "antd";
import antdZhCN from "antd/locale/zh_CN";
import { I18nextProvider } from "react-i18next";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";

import i18n from "../i18n/i18n";
import { useAuthStore } from "../stores/authStore";
import { useHomeFavoritesStore } from "../stores/homeFavoritesStore";
import ProcurementWorkspaceLayout, {
  ProcurementWorkspaceRedirect,
} from "../components/applications/ProcurementWorkspace";
import type { ApplicationLeafInput } from "../components/applications/applicationDirectoryModel";

const menuApi = vi.hoisted(() => ({
  fetchMenuConfig: vi.fn(),
}));
vi.mock("../api/menuConfig", () => menuApi);

const homeApi = vi.hoisted(() => ({
  fetchHomeFavorites: vi.fn(),
  saveHomeFavorites: vi.fn(),
}));
vi.mock("../api/home", () => homeApi);

const USER = {
  id: 33,
  username: "procurement-user",
  displayName: "采购用户",
  email: null,
  enabled: true,
  mustChangePassword: false,
  roles: ["procurement-operator"],
  organizations: ["A"],
  tenantId: "default",
  lastLoginAt: null,
};

const COPILOT: ApplicationLeafInput = {
  code: "item.procurementCopilot",
  path: "/procurement/copilot",
  placement: "workspace",
};
const AGENTS: ApplicationLeafInput = {
  code: "item.procurementAgents",
  path: "/procurement/agents",
  placement: "workspace",
};
const PENDING: ApplicationLeafInput = {
  code: "item.procurementPendingDelivery",
  path: "/procurement/pending-delivery",
  placement: "workspace",
};
const CHASE: ApplicationLeafInput = {
  code: "item.procurementChase",
  path: "/procurement/chase",
  placement: "workspace",
};

function LocationProbe(): JSX.Element {
  const location = useLocation();
  return <div data-testid="location-probe">{`${location.pathname}${location.search}`}</div>;
}

function renderWorkspace(
  ui: JSX.Element,
  initial = "/procurement/chase",
) {
  return render(
    <ConfigProvider locale={antdZhCN}>
      <I18nextProvider i18n={i18n}>
        <MemoryRouter initialEntries={[initial]}>
          <Routes>
            <Route path="/applications" element={<LocationProbe />} />
            <Route
              path="/procurement/*"
              element={
                <>
                  {ui}
                  <LocationProbe />
                </>
              }
            />
            <Route path="*" element={<LocationProbe />} />
          </Routes>
        </MemoryRouter>
      </I18nextProvider>
    </ConfigProvider>,
  );
}

function renderRedirect(ui: JSX.Element, initial = "/procurement") {
  return render(
    <ConfigProvider locale={antdZhCN}>
      <I18nextProvider i18n={i18n}>
        <MemoryRouter initialEntries={[initial]}>
          <Routes>
            <Route
              path="/procurement"
              element={
                <>
                  {ui}
                  <LocationProbe />
                </>
              }
            />
            <Route path="/procurement/chase" element={<LocationProbe />} />
            <Route
              path="/procurement/pending-delivery"
              element={<LocationProbe />}
            />
            <Route path="/applications" element={<LocationProbe />} />
            <Route path="*" element={<LocationProbe />} />
          </Routes>
        </MemoryRouter>
      </I18nextProvider>
    </ConfigProvider>,
  );
}

function legacyMenuWith(codes: string[], paths: Record<string, string>) {
  return {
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
        children: codes.map((code, index) => ({
          code,
          labelKey: code,
          iconCode: null,
          sortOrder: index * 10,
          permissionCode: null,
          roles: [],
          path: paths[code] ?? null,
        })),
      },
    ],
  };
}

beforeEach(() => {
  vi.clearAllMocks();
  window.localStorage.clear();
  useAuthStore.setState({
    token: "token-a",
    user: USER as never,
    mustChangePassword: false,
  });
  useHomeFavoritesStore.getState().reset();
  menuApi.fetchMenuConfig.mockResolvedValue(legacyMenuWith([], {}));
  homeApi.fetchHomeFavorites.mockResolvedValue([]);
  homeApi.saveHomeFavorites.mockImplementation(async (codes: string[]) => codes);
});

describe("NAV-06 采购协同工作区局部导航", () => {
  it("按契约顺序渲染有效子页；保留旧路径；应用内深链带 query 仍高亮当前子页", async () => {
    const user = userEvent.setup();
    renderWorkspace(
      <ProcurementWorkspaceLayout
        leaves={[CHASE, AGENTS, COPILOT, PENDING]}
        favoriteCodes={[]}
        onToggleFavorite={vi.fn()}
      >
        <div data-testid="child-page">子页内容</div>
      </ProcurementWorkspaceLayout>,
      "/procurement/pending-delivery?supplierKeys=F109",
    );

    const workspace = await screen.findByTestId("procurement-workspace");
    expect(workspace).toBeInTheDocument();
    expect(screen.getByTestId("child-page")).toBeInTheDocument();
    expect(screen.getByTestId("location-probe")).toHaveTextContent(
      "/procurement/pending-delivery?supplierKeys=F109",
    );

    const navItems = Array.from(
      document.querySelectorAll("[data-workspace-leaf]"),
    ).map((node) => node.getAttribute("data-workspace-leaf"));
    expect(navItems).toEqual([
      "item.procurementCopilot",
      "item.procurementAgents",
      "item.procurementPendingDelivery",
      "item.procurementChase",
    ]);

    const active = screen.getByTestId(
      "procurement-workspace-nav-item.procurementPendingDelivery",
    );
    expect(active).toHaveAttribute("aria-current", "page");
    expect(active).toHaveAttribute("data-active", "true");
    expect(
      screen.getByTestId("procurement-workspace-nav-item.procurementChase"),
    ).not.toHaveAttribute("aria-current");
    expect(screen.getByText("待到货跟踪")).toBeInTheDocument();
    expect(screen.getByText("催货管理")).toBeInTheDocument();

    // 点旧路径导航 ⇒ 走原 /procurement/chase 路径并切换高亮
    await user.click(
      screen.getByTestId("procurement-workspace-nav-item.procurementChase"),
    );
    await waitFor(() =>
      expect(screen.getByTestId("location-probe")).toHaveTextContent(
        "/procurement/chase",
      ),
    );
    expect(
      screen.getByTestId("procurement-workspace-nav-item.procurementChase"),
    ).toHaveAttribute("aria-current", "page");
    expect(
      screen.getByTestId("procurement-workspace-nav-item.procurementPendingDelivery"),
    ).not.toHaveAttribute("aria-current");

    // 返回应用目录
    await user.click(screen.getByTestId("procurement-workspace-back"));
    await waitFor(() =>
      expect(screen.getByTestId("location-probe")).toHaveTextContent("/applications"),
    );
  });

  it("只有催货叶：无源绑定导航；已撤权的收藏不暴露应用；收藏切换用菜单码", async () => {
    const user = userEvent.setup();
    const onToggleFavorite = vi.fn();
    renderWorkspace(
      <ProcurementWorkspaceLayout
        leaves={[CHASE]}
        favoriteCodes={["item.procurementBindings", "item.procurementChase"]}
        onToggleFavorite={onToggleFavorite}
      />,
      "/procurement/chase",
    );

    await screen.findByTestId("procurement-workspace");
    expect(
      screen.getByTestId("procurement-workspace-nav-item.procurementChase"),
    ).toBeInTheDocument();
    expect(
      screen.queryByTestId("procurement-workspace-nav-item.procurementBindings"),
    ).toBeNull();
    expect(screen.queryByText("采购源绑定")).toBeNull();
    // 已撤权收藏（source binding）不渲染收藏星标
    expect(
      screen.queryByTestId("procurement-workspace-favorite-item.procurementBindings"),
    ).toBeNull();

    const star = screen.getByTestId(
      "procurement-workspace-favorite-item.procurementChase",
    );
    expect(star).toHaveAttribute("aria-pressed", "true");
    expect(star).toHaveAttribute("aria-label", "取消收藏 催货管理");
    expect(star).toHaveAttribute("data-nav-favorite", "item.procurementChase");
    await user.click(star);
    expect(onToggleFavorite).toHaveBeenCalledWith("item.procurementChase");
  });

  it("直达未授权采购子页：不高亮也不渲染未授权导航（不回落首个）", async () => {
    renderWorkspace(
      <ProcurementWorkspaceLayout
        leaves={[CHASE]}
        favoriteCodes={[]}
        onToggleFavorite={vi.fn()}
      />,
      "/procurement/bindings",
    );
    await screen.findByTestId("procurement-workspace");
    // 当前地址对应已知采购叶（bindings）但不在有效叶 ⇒ 明确提示，不高亮任何导航项
    expect(await screen.findByTestId("procurement-workspace-out-of-scope"))
      .toHaveTextContent("不在采购协同授权范围内");
    expect(
      screen.queryByTestId("procurement-workspace-nav-item.procurementBindings"),
    ).toBeNull();
    const nav = screen.getByTestId("procurement-workspace-nav");
    expect(nav.querySelector('[aria-current="page"]')).toBeNull();
  });

  it("无授权叶：不渲染导航与子页（无授权无卡片），给出无权提示与返回目录", async () => {
    renderWorkspace(
      <ProcurementWorkspaceLayout leaves={[]} favoriteCodes={[]} onToggleFavorite={vi.fn()}>
        <div data-testid="child-page">子页内容</div>
      </ProcurementWorkspaceLayout>,
      "/procurement/chase",
    );
    expect(await screen.findByTestId("procurement-workspace-no-access")).toHaveTextContent(
      "当前账号没有可用的采购协同功能",
    );
    expect(screen.queryByTestId("procurement-workspace-nav")).toBeNull();
    expect(screen.queryByTestId("child-page")).toBeNull();
    expect(screen.getByTestId("procurement-workspace-back")).toBeInTheDocument();
  });

  it("显式传叶与收藏时不发任何旧菜单/收藏请求", async () => {
    renderWorkspace(
      <ProcurementWorkspaceLayout
        leaves={[CHASE]}
        favoriteCodes={[]}
        onToggleFavorite={vi.fn()}
      />,
    );
    await screen.findByTestId("procurement-workspace");
    expect(menuApi.fetchMenuConfig).not.toHaveBeenCalled();
    expect(homeApi.fetchHomeFavorites).not.toHaveBeenCalled();
    expect(homeApi.saveHomeFavorites).not.toHaveBeenCalled();
  });
});

describe("NAV-06 采购协同工作区 legacy 回退与请求次数", () => {
  it("legacy 菜单加载失败：错误面板 + 重试；不冒充空结果；重试成功后渲染导航", async () => {
    const user = userEvent.setup();
    menuApi.fetchMenuConfig.mockRejectedValueOnce(new Error("网络错误"));
    renderWorkspace(
      <ProcurementWorkspaceLayout favoriteCodes={[]} onToggleFavorite={vi.fn()} />,
    );
    const errorBox = await screen.findByTestId("procurement-workspace-error");
    expect(errorBox).toHaveTextContent("菜单加载失败");
    expect(screen.queryByTestId("procurement-workspace-no-access")).toBeNull();
    expect(menuApi.fetchMenuConfig).toHaveBeenCalledTimes(1);

    menuApi.fetchMenuConfig.mockResolvedValueOnce(
      legacyMenuWith(["item.procurementChase"], {
        "item.procurementChase": "/procurement/chase",
      }),
    );
    await user.click(screen.getByTestId("procurement-workspace-retry"));
    expect(
      await screen.findByTestId("procurement-workspace-nav-item.procurementChase"),
    ).toBeInTheDocument();
    expect(menuApi.fetchMenuConfig).toHaveBeenCalledTimes(2);
  });

  it("legacy 模式加载中显示加载态（不渲染假导航）", async () => {
    let resolveMenu: (value: unknown) => void = () => undefined;
    menuApi.fetchMenuConfig.mockReturnValue(
      new Promise((resolve) => {
        resolveMenu = resolve;
      }),
    );
    renderWorkspace(
      <ProcurementWorkspaceLayout favoriteCodes={[]} onToggleFavorite={vi.fn()} />,
    );
    expect(await screen.findByTestId("procurement-workspace-loading")).toBeInTheDocument();
    expect(screen.queryByTestId("procurement-workspace-nav")).toBeNull();
    resolveMenu(legacyMenuWith([], {}));
    await waitFor(() =>
      expect(screen.queryByTestId("procurement-workspace-loading")).toBeNull(),
    );
  });

  it("legacy 模式收藏走共享 store：菜单与收藏各请求一次；撤权收藏被交集过滤", async () => {
    menuApi.fetchMenuConfig.mockResolvedValue(
      legacyMenuWith(["item.procurementChase"], {
        "item.procurementChase": "/procurement/chase",
      }),
    );
    homeApi.fetchHomeFavorites.mockResolvedValue([
      "item.procurementChase",
      "item.procurementBindings",
    ]);
    renderWorkspace(<ProcurementWorkspaceLayout />, "/procurement/chase");

    expect(
      await screen.findByTestId("procurement-workspace-favorite-item.procurementChase"),
    ).toBeInTheDocument();
    await waitFor(() => expect(homeApi.fetchHomeFavorites).toHaveBeenCalledTimes(1));
    expect(menuApi.fetchMenuConfig).toHaveBeenCalledTimes(1);
    // 撤权收藏（bindings）不得暴露
    expect(
      screen.queryByTestId("procurement-workspace-favorite-item.procurementBindings"),
    ).toBeNull();
    expect(screen.queryByTestId("procurement-workspace-nav-item.procurementBindings"))
      .toBeNull();
  });
});

describe("NAV-06 采购协同工作区入口重定向", () => {
  it("默认 Copilot", async () => {
    renderRedirect(
      <ProcurementWorkspaceRedirect
        leaves={[CHASE, COPILOT, PENDING]}
      />,
    );
    await waitFor(() =>
      expect(screen.getByTestId("location-probe")).toHaveTextContent(
        "/procurement/copilot",
      ),
    );
  });

  it("无权 Copilot 时跳首个合法子页（待到货优先于催货）", async () => {
    renderRedirect(
      <ProcurementWorkspaceRedirect leaves={[CHASE, PENDING]} />,
    );
    await waitFor(() =>
      expect(screen.getByTestId("location-probe")).toHaveTextContent(
        "/procurement/pending-delivery",
      ),
    );
  });

  it("无任何采购授权叶：显示无权页，不重定向", async () => {
    renderRedirect(<ProcurementWorkspaceRedirect leaves={[]} />);
    expect(
      await screen.findByTestId("procurement-workspace-redirect-no-access"),
    ).toHaveTextContent("无权访问采购协同");
    expect(screen.getByTestId("location-probe")).toHaveTextContent("/procurement");
  });
});

describe("NAV-R05 采购工作区 navigation 来源与加载态", () => {
  const NAV_LEAVES: ApplicationLeafInput[] = [
    {
      code: "item.procurementChase",
      path: "/procurement/chase",
      placement: "workspace",
      flag: null,
    },
    {
      code: "item.procurementCopilot",
      path: "/procurement/copilot",
      placement: "workspace",
      flag: null,
    },
    {
      code: "item.procurementBindings",
      path: "/procurement/bindings",
      placement: "utility",
      flag: null,
    },
    {
      code: "item.aiApplications",
      path: "/admin/ai-applications",
      placement: "global",
      flag: "ENABLE_AI_APPLICATIONS",
    },
  ];

  it("仅渲染有效 workspace 叶（契约顺序）；utility/global 不入局部导航；保留旧路径、高亮、返回目录与收藏交集", async () => {
    const user = userEvent.setup();
    renderWorkspace(
      <ProcurementWorkspaceLayout
        leaves={NAV_LEAVES}
        leavesSource="navigation"
        favoriteCodes={["item.procurementBindings", "item.procurementChase"]}
        onToggleFavorite={vi.fn()}
      >
        <div data-testid="child-page">子页内容</div>
      </ProcurementWorkspaceLayout>,
      "/procurement/chase?tab=1",
    );

    await screen.findByTestId("procurement-workspace");
    expect(screen.getByTestId("child-page")).toBeInTheDocument();
    expect(screen.getByTestId("location-probe")).toHaveTextContent(
      "/procurement/chase?tab=1",
    );
    const navItems = Array.from(
      document.querySelectorAll("[data-workspace-leaf]"),
    ).map((node) => node.getAttribute("data-workspace-leaf"));
    expect(navItems).toEqual([
      "item.procurementCopilot",
      "item.procurementChase",
    ]);
    expect(
      screen.queryByTestId("procurement-workspace-nav-item.procurementBindings"),
    ).toBeNull();
    expect(
      screen.queryByTestId("procurement-workspace-nav-item.aiApplications"),
    ).toBeNull();
    // 已撤权（不在有效叶）收藏不暴露；有效收藏保留
    expect(
      screen.queryByTestId("procurement-workspace-favorite-item.procurementBindings"),
    ).toBeNull();
    expect(
      screen.getByTestId("procurement-workspace-favorite-item.procurementChase"),
    ).toHaveAttribute("aria-pressed", "true");
    expect(
      screen.getByTestId("procurement-workspace-nav-item.procurementChase"),
    ).toHaveAttribute("aria-current", "page");

    // 零旧菜单 / 收藏请求
    expect(menuApi.fetchMenuConfig).not.toHaveBeenCalled();
    expect(homeApi.fetchHomeFavorites).not.toHaveBeenCalled();

    await user.click(screen.getByTestId("procurement-workspace-back"));
    await waitFor(() =>
      expect(screen.getByTestId("location-probe")).toHaveTextContent("/applications"),
    );
  });

  it("navigation 重复叶码去重：局部导航每个子页仅渲染一项", async () => {
    renderWorkspace(
      <ProcurementWorkspaceLayout
        leaves={[CHASE, CHASE, COPILOT, CHASE]}
        leavesSource="navigation"
      />,
      "/procurement/chase",
    );
    await screen.findByTestId("procurement-workspace-nav");
    const navItems = Array.from(
      document.querySelectorAll("[data-workspace-leaf]"),
    ).map((node) => node.getAttribute("data-workspace-leaf"));
    expect(navItems).toEqual([
      "item.procurementCopilot",
      "item.procurementChase",
    ]);
  });

  it("navigation 来源直达未授权子页：不高亮、不回落首个；无授权叶为空时才显示无权", async () => {
    renderWorkspace(
      <ProcurementWorkspaceLayout leaves={[CHASE]} leavesSource="navigation">
        <div data-testid="child-page">子页内容</div>
      </ProcurementWorkspaceLayout>,
      "/procurement/copilot",
    );
    expect(
      await screen.findByTestId("procurement-workspace-out-of-scope"),
    ).toBeInTheDocument();
    const nav = screen.getByTestId("procurement-workspace-nav");
    expect(nav.querySelector('[aria-current="page"]')).toBeNull();
    expect(
      screen.queryByTestId("procurement-workspace-nav-item.procurementCopilot"),
    ).toBeNull();
  });

  it("navigation 加载中：显示加载态，不冒充无权/不渲染子页与导航；加载中零旧菜单请求", async () => {
    renderWorkspace(
      <ProcurementWorkspaceLayout
        leaves={[]}
        leavesSource="navigation"
        leavesStatus="loading"
      >
        <div data-testid="child-page">子页内容</div>
      </ProcurementWorkspaceLayout>,
    );
    expect(
      await screen.findByTestId("procurement-workspace-loading"),
    ).toBeInTheDocument();
    expect(screen.queryByTestId("procurement-workspace-no-access")).toBeNull();
    expect(screen.queryByTestId("procurement-workspace-nav")).toBeNull();
    expect(screen.queryByTestId("child-page")).toBeNull();
    expect(menuApi.fetchMenuConfig).not.toHaveBeenCalled();
  });

  it("navigation 未传 leaves 且未传 leavesStatus：缺省按加载中处理（不回落旧菜单）", async () => {
    renderWorkspace(
      <ProcurementWorkspaceLayout leavesSource="navigation" />,
    );
    expect(
      await screen.findByTestId("procurement-workspace-loading"),
    ).toBeInTheDocument();
    expect(menuApi.fetchMenuConfig).not.toHaveBeenCalled();
  });

  it("navigation 加载失败：显式错误 + 重试，不冒充无权（不显示 403）；重试后恢复导航", async () => {
    const user = userEvent.setup();
    const retrySpy = vi.fn();

    function NavWorkspaceHarness(): JSX.Element {
      const [status, setStatus] = useState<"error" | "ready">("error");
      return (
        <ProcurementWorkspaceLayout
          leaves={status === "ready" ? [CHASE] : []}
          leavesSource="navigation"
          leavesStatus={status}
          leavesError={status === "error" ? "导航接口 500：内部错误" : null}
          onRetryLeaves={() => {
            retrySpy();
            setStatus("ready");
          }}
        />
      );
    }

    renderWorkspace(<NavWorkspaceHarness />, "/procurement/chase");
    const errorBox = await screen.findByTestId("procurement-workspace-error");
    expect(errorBox).toHaveTextContent("菜单加载失败");
    expect(errorBox).toHaveTextContent("导航接口 500：内部错误");
    expect(screen.queryByTestId("procurement-workspace-no-access")).toBeNull();
    expect(screen.queryByTestId("procurement-workspace-nav")).toBeNull();
    expect(menuApi.fetchMenuConfig).not.toHaveBeenCalled();

    await user.click(screen.getByTestId("procurement-workspace-retry"));
    expect(retrySpy).toHaveBeenCalledTimes(1);
    expect(
      await screen.findByTestId("procurement-workspace-nav-item.procurementChase"),
    ).toBeInTheDocument();
    expect(menuApi.fetchMenuConfig).not.toHaveBeenCalled();
    expect(homeApi.fetchHomeFavorites).toHaveBeenCalledTimes(1);
  });

  it("navigation 重复渲染不重复请求（旧菜单零次、收藏仅一次）", async () => {
    const user = userEvent.setup();
    function RerenderHarness(): JSX.Element {
      const [, setTick] = useState(0);
      return (
        <>
          <button
            data-testid="ws-force-rerender"
            onClick={() => setTick((value) => value + 1)}
          >
            重绘
          </button>
          <ProcurementWorkspaceLayout leaves={[CHASE]} leavesSource="navigation" />
        </>
      );
    }
    renderWorkspace(<RerenderHarness />, "/procurement/chase");
    expect(
      await screen.findByTestId("procurement-workspace-nav-item.procurementChase"),
    ).toBeInTheDocument();
    await waitFor(() => expect(homeApi.fetchHomeFavorites).toHaveBeenCalledTimes(1));
    await user.click(screen.getByTestId("ws-force-rerender"));
    await user.click(screen.getByTestId("ws-force-rerender"));
    expect(homeApi.fetchHomeFavorites).toHaveBeenCalledTimes(1);
    expect(menuApi.fetchMenuConfig).not.toHaveBeenCalled();
  });
});

describe("NAV-R05 采购工作区入口重定向（navigation 加载态）", () => {
  it("navigation loading：显示检查中，不重定向也不显示无权", async () => {
    renderRedirect(
      <ProcurementWorkspaceRedirect
        leaves={[]}
        leavesSource="navigation"
        leavesStatus="loading"
      />,
    );
    expect(
      await screen.findByTestId("procurement-workspace-redirect-loading"),
    ).toBeInTheDocument();
    expect(screen.queryByTestId("procurement-workspace-redirect-no-access")).toBeNull();
    expect(screen.getByTestId("location-probe")).toHaveTextContent("/procurement");
    expect(menuApi.fetchMenuConfig).not.toHaveBeenCalled();
  });

  it("navigation error：显式错误 + 重试，不冒充无权", async () => {
    const user = userEvent.setup();
    const retry = vi.fn();
    renderRedirect(
      <ProcurementWorkspaceRedirect
        leaves={[]}
        leavesSource="navigation"
        leavesStatus="error"
        leavesError="导航接口 500"
        onRetryLeaves={retry}
      />,
    );
    const errorBox = await screen.findByTestId("procurement-workspace-redirect-error");
    expect(errorBox).toHaveTextContent("导航接口 500");
    expect(screen.queryByTestId("procurement-workspace-redirect-no-access")).toBeNull();
    await user.click(screen.getByTestId("procurement-workspace-redirect-retry"));
    expect(retry).toHaveBeenCalledTimes(1);
    expect(menuApi.fetchMenuConfig).not.toHaveBeenCalled();
  });

  it("navigation ready：仅催货直达 /procurement/chase；无叶时显示无权不重定向", async () => {
    const first = renderRedirect(
      <ProcurementWorkspaceRedirect
        leaves={[CHASE]}
        leavesSource="navigation"
        leavesStatus="ready"
      />,
    );
    await waitFor(() =>
      expect(screen.getByTestId("location-probe")).toHaveTextContent(
        "/procurement/chase",
      ),
    );
    first.unmount();

    renderRedirect(
      <ProcurementWorkspaceRedirect
        leaves={[]}
        leavesSource="navigation"
        leavesStatus="ready"
      />,
    );
    expect(
      await screen.findByTestId("procurement-workspace-redirect-no-access"),
    ).toBeInTheDocument();
    expect(screen.getByTestId("location-probe")).toHaveTextContent("/procurement");
  });
});
