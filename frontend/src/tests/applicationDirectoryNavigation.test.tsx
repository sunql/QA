/** NAV-R05 · 应用目录 navigation 来源（受控导航叶）：开关来源语义、加载态/失败重试、
 * placement、重复叶去重与请求次数。
 *
 * 与 NAV-06 的 legacy 回退用例拆分，保持单文件 < 800 行；mock 与夹具约定与
 * applicationDirectory.test.tsx 一致。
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
import { useAiAppDirectoryStore } from "../stores/aiAppDirectoryStore";
import ApplicationDirectoryPage from "../components/applications/ApplicationDirectoryPage";
import type { ApplicationLeafInput } from "../components/applications/applicationDirectoryModel";

const aiApi = vi.hoisted(() => ({
  listMyAiApplications: vi.fn(),
  resolveMyAiApplication: vi.fn(),
}));
vi.mock("../api/aiApplications", () => aiApi);

const menuApi = vi.hoisted(() => ({
  fetchMenuConfig: vi.fn(),
}));
vi.mock("../api/menuConfig", () => menuApi);

const orchestrationApi = vi.hoisted(() => ({
  listOrchestrations: vi.fn(),
}));
vi.mock("../api/agentOrchestrationApi", () => orchestrationApi);

const USER = {
  id: 21,
  username: "proc-chase-only",
  displayName: "采购催货员",
  email: null,
  enabled: true,
  mustChangePassword: false,
  roles: ["procurement-operator"],
  organizations: ["A"],
  tenantId: "default",
  lastLoginAt: null,
};

function LocationProbe(): JSX.Element {
  const location = useLocation();
  return <div data-testid="location-probe">{`${location.pathname}${location.search}`}</div>;
}

function renderDirectory(ui: JSX.Element, initial = "/applications") {
  return render(
    <ConfigProvider locale={antdZhCN}>
      <I18nextProvider i18n={i18n}>
        <MemoryRouter initialEntries={[initial]}>
          <Routes>
            <Route
              path="/applications"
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

beforeEach(() => {
  vi.clearAllMocks();
  window.localStorage.clear();
  useAuthStore.setState({
    token: "token-a",
    user: USER as never,
    mustChangePassword: false,
  });
  useAiAppDirectoryStore.getState().reset();
  aiApi.listMyAiApplications.mockResolvedValue({
    items: [],
    total: 0,
    limit: 100,
    offset: 0,
  });
  aiApi.resolveMyAiApplication.mockResolvedValue({});
  orchestrationApi.listOrchestrations.mockResolvedValue([]);
  menuApi.fetchMenuConfig.mockResolvedValue({ version: "2026-09-01", sections: [] });
});

describe("NAV-R05 应用目录 navigation 来源（受控导航叶）", () => {
  const NAV_DESIGN_LEAF: ApplicationLeafInput = {
    code: "item.aiApplications",
    path: "/admin/ai-applications",
    placement: "global",
    flag: "ENABLE_AI_APPLICATIONS",
  };
  const NAV_CHASE_LEAF: ApplicationLeafInput = {
    code: "item.procurementChase",
    path: "/procurement/chase",
    placement: "workspace",
    flag: null,
  };
  const NAV_ORCH_LEAVES: ApplicationLeafInput[] = [
    {
      code: "item.agentOrchestration",
      path: "/agent-orchestrations",
      placement: "global",
      flag: "ENABLE_AGENT_ORCHESTRATION",
    },
    {
      code: "item.agentTasks",
      path: "/agent-tasks",
      placement: "global",
      flag: "ENABLE_AGENT_ORCHESTRATION",
    },
  ];

  it("navigation 来源不按本地开关二次否决：仅催货卡片 1 项直达 chase，设计/编排叶在即显示且不探测", async () => {
    const user = userEvent.setup();
    renderDirectory(
      <ApplicationDirectoryPage
        leaves={[NAV_DESIGN_LEAF, NAV_CHASE_LEAF, ...NAV_ORCH_LEAVES]}
        leavesSource="navigation"
        flags={{
          enableAiApplications: false,
          enableAgentOrchestration: false,
          enableAiAppDesigner: false,
        }}
      />,
    );

    const card = await screen.findByTestId("application-directory-procurement-card");
    expect(card).toHaveTextContent("1 项");
    expect(card).not.toHaveTextContent("采购源绑定");
    expect(
      screen.getByTestId("application-directory-entry-item.aiApplications"),
    ).toBeInTheDocument();
    expect(
      screen.getByTestId("application-directory-entry-item.agentOrchestration"),
    ).toBeInTheDocument();
    expect(
      screen.getByTestId("application-directory-entry-item.agentTasks"),
    ).toBeInTheDocument();

    // 旧菜单 / 编排探测零请求；已发布应用目录按运行目录接口自身状态裁决（一次请求）
    expect(menuApi.fetchMenuConfig).not.toHaveBeenCalled();
    expect(orchestrationApi.listOrchestrations).not.toHaveBeenCalled();
    await waitFor(() => expect(aiApi.listMyAiApplications).toHaveBeenCalledTimes(1));

    await user.click(screen.getByTestId("application-directory-procurement-enter"));
    await waitFor(() =>
      expect(screen.getByTestId("location-probe")).toHaveTextContent(
        "/procurement/chase",
      ),
    );
    expect(aiApi.resolveMyAiApplication).not.toHaveBeenCalled();
  });

  it("navigation 加载中：显示加载态，不冒充空态/无权，不发已发布应用或旧菜单请求", async () => {
    renderDirectory(
      <ApplicationDirectoryPage
        leaves={[]}
        leavesSource="navigation"
        leavesStatus="loading"
      />,
    );
    expect(
      await screen.findByTestId("application-directory-leaves-loading"),
    ).toBeInTheDocument();
    expect(screen.queryByTestId("application-directory-empty")).toBeNull();
    expect(screen.queryByTestId("application-directory-procurement-card")).toBeNull();
    expect(aiApi.listMyAiApplications).not.toHaveBeenCalled();
    expect(menuApi.fetchMenuConfig).not.toHaveBeenCalled();
  });

  it("navigation 未传 leaves 且未传 leavesStatus：缺省按加载中处理（不回落旧菜单）", async () => {
    renderDirectory(
      <ApplicationDirectoryPage leavesSource="navigation" leavesStatus={undefined} />,
    );
    expect(
      await screen.findByTestId("application-directory-leaves-loading"),
    ).toBeInTheDocument();
    expect(menuApi.fetchMenuConfig).not.toHaveBeenCalled();
  });

  it("navigation 加载失败：显式错误 + 重试，不冒充空结果/无权；重试后恢复展示", async () => {
    const user = userEvent.setup();
    const retrySpy = vi.fn();

    function NavLeavesHarness(): JSX.Element {
      const [status, setStatus] = useState<"loading" | "ready" | "error">("error");
      const [leaves, setLeaves] = useState<ApplicationLeafInput[]>([]);
      return (
        <ApplicationDirectoryPage
          leaves={leaves}
          leavesSource="navigation"
          leavesStatus={status}
          leavesError={status === "error" ? "导航接口 500：内部错误" : null}
          onRetryLeaves={() => {
            retrySpy();
            setStatus("ready");
            setLeaves([NAV_CHASE_LEAF]);
          }}
        />
      );
    }

    renderDirectory(<NavLeavesHarness />);
    const errorBox = await screen.findByTestId("application-directory-leaves-error");
    expect(errorBox).toHaveTextContent("菜单加载失败");
    expect(errorBox).toHaveTextContent("导航接口 500：内部错误");
    expect(screen.queryByTestId("application-directory-empty")).toBeNull();
    expect(screen.queryByTestId("application-directory-procurement-card")).toBeNull();
    expect(aiApi.listMyAiApplications).not.toHaveBeenCalled();
    expect(menuApi.fetchMenuConfig).not.toHaveBeenCalled();

    await user.click(screen.getByTestId("application-directory-leaves-retry"));
    expect(retrySpy).toHaveBeenCalledTimes(1);
    const card = await screen.findByTestId("application-directory-procurement-card");
    expect(card).toHaveTextContent("1 项");
    await waitFor(() => expect(aiApi.listMyAiApplications).toHaveBeenCalledTimes(1));
  });

  it("navigation 加载中→就绪：加载期间零已发布应用请求，就绪后仅一次；重复渲染不重复请求", async () => {
    const user = userEvent.setup();

    function LoadingThenReadyHarness(): JSX.Element {
      const [status, setStatus] = useState<"loading" | "ready">("loading");
      const [, setTick] = useState(0);
      return (
        <>
          <button data-testid="nav-to-ready" onClick={() => setStatus("ready")}>
            就绪
          </button>
          <button
            data-testid="nav-force-rerender"
            onClick={() => setTick((value) => value + 1)}
          >
            重绘
          </button>
          <ApplicationDirectoryPage
            leaves={status === "ready" ? [NAV_CHASE_LEAF] : []}
            leavesSource="navigation"
            leavesStatus={status}
          />
        </>
      );
    }

    renderDirectory(<LoadingThenReadyHarness />);
    expect(
      await screen.findByTestId("application-directory-leaves-loading"),
    ).toBeInTheDocument();
    expect(aiApi.listMyAiApplications).not.toHaveBeenCalled();

    await user.click(screen.getByTestId("nav-to-ready"));
    expect(
      await screen.findByTestId("application-directory-procurement-card"),
    ).toBeInTheDocument();
    await waitFor(() => expect(aiApi.listMyAiApplications).toHaveBeenCalledTimes(1));

    await user.click(screen.getByTestId("nav-force-rerender"));
    await user.click(screen.getByTestId("nav-force-rerender"));
    expect(aiApi.listMyAiApplications).toHaveBeenCalledTimes(1);
    expect(aiApi.resolveMyAiApplication).not.toHaveBeenCalled();
    expect(menuApi.fetchMenuConfig).not.toHaveBeenCalled();
    expect(orchestrationApi.listOrchestrations).not.toHaveBeenCalled();
  });

  it("navigation 重复叶码去重：卡片子项与授权计数不重复", async () => {
    renderDirectory(
      <ApplicationDirectoryPage
        leaves={[NAV_CHASE_LEAF, NAV_CHASE_LEAF]}
        leavesSource="navigation"
        leavesStatus="ready"
      />,
    );
    const card = await screen.findByTestId("application-directory-procurement-card");
    expect(card).toHaveTextContent("1 项");
    expect(
      screen.getAllByTestId(
        "application-directory-procurement-leaf-item.procurementChase",
      ),
    ).toHaveLength(1);
  });

  it("navigation placement 语义：utility 不进卡片/入口，workspace 不进目录入口，global 正常展示", async () => {
    renderDirectory(
      <ApplicationDirectoryPage
        leaves={[
          {
            code: "item.procurementChase",
            path: "/procurement/chase",
            placement: "utility",
            flag: null,
          },
          {
            code: "item.aiApplications",
            path: "/admin/ai-applications",
            placement: "utility",
            flag: "ENABLE_AI_APPLICATIONS",
          },
          {
            code: "item.agents",
            path: "/agents",
            placement: "workspace",
            flag: null,
          },
          {
            code: "item.researchSession",
            path: "/research",
            placement: "global",
            flag: null,
          },
        ]}
        leavesSource="navigation"
        leavesStatus="ready"
      />,
    );
    expect(
      await screen.findByTestId("application-directory-entry-item.researchSession"),
    ).toBeInTheDocument();
    expect(screen.queryByTestId("application-directory-procurement-card")).toBeNull();
    expect(
      screen.queryByTestId("application-directory-entry-item.aiApplications"),
    ).toBeNull();
    expect(screen.queryByTestId("application-directory-entry-item.agents")).toBeNull();
  });

  it("重复点击采购卡片进入：只跳目标路径一次，不重复请求目录/不预解析应用", async () => {
    const user = userEvent.setup();
    renderDirectory(
      <ApplicationDirectoryPage
        leaves={[NAV_CHASE_LEAF]}
        leavesSource="navigation"
        leavesStatus="ready"
      />,
    );
    const enter = await screen.findByTestId("application-directory-procurement-enter");
    await user.click(enter);
    await waitFor(() =>
      expect(screen.getByTestId("location-probe")).toHaveTextContent(
        "/procurement/chase",
      ),
    );
    expect(screen.getByTestId("location-probe")).toHaveTextContent(
      /^\/procurement\/chase$/,
    );
    expect(aiApi.listMyAiApplications).toHaveBeenCalledTimes(1);
    expect(aiApi.resolveMyAiApplication).not.toHaveBeenCalled();
    expect(menuApi.fetchMenuConfig).not.toHaveBeenCalled();
  });

  it("navigation 无授权空叶（ready）：未授权态（非空目录、非加载失败），不渲染采购卡片；无旧菜单请求", async () => {
    renderDirectory(
      <ApplicationDirectoryPage
        leaves={[]}
        leavesSource="navigation"
        leavesStatus="ready"
      />,
    );
    expect(
      await screen.findByTestId("application-directory-unauthorized"),
    ).toHaveTextContent("暂无授权菜单");
    expect(screen.queryByTestId("application-directory-empty")).toBeNull();
    expect(screen.queryByTestId("application-directory-procurement-card")).toBeNull();
    expect(menuApi.fetchMenuConfig).not.toHaveBeenCalled();
  });

  it("navigation 有授权叶但非目录条目（ready）：空目录态，与未授权可区分", async () => {
    renderDirectory(
      <ApplicationDirectoryPage
        leaves={[{ code: "item.chat", path: "/chat", placement: "utility" }]}
        leavesSource="navigation"
        leavesStatus="ready"
      />,
    );
    expect(await screen.findByTestId("application-directory-empty")).toHaveTextContent(
      "暂无可用应用",
    );
    expect(screen.queryByTestId("application-directory-unauthorized")).toBeNull();
    expect(menuApi.fetchMenuConfig).not.toHaveBeenCalled();
  });
});

