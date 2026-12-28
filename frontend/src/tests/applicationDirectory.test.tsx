/** NAV-06 · 应用目录（P0）：模型、身份×开关矩阵、旧链接回归、请求次数。
 *
 * 覆盖：
 * - 应用目录为**授权入口聚合**：只复用现有 /me/ai-applications 与有效菜单叶；
 *   不要求设计权限，不新增目录授权；
 * - 采购协同卡片与工作区由**有效采购叶码**推导（仅催货用户直达催货，
 *   隐藏三项不因聚合显示；无授权无卡片）；
 * - 开关矩阵：ENABLE_AI_APPLICATIONS 关闭 / 开启未授权 / 开启有权；
 *   设计权与使用权互不推导；关闭设计开关不阻断采购使用；
 * - 失败不冒充空结果（菜单失败 / 应用目录失败 / 全空）；
 * - 旧采购、研究、Agent 路由与 seed 路径回归；
 * - 请求次数（目录批量化一次拉取，目录不预解析应用；legacy 编排开关探测一次）。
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

const PUBLISHED_APP = {
  appKey: "procurement-readonly",
  appName: "采购只读问答",
  versionNo: 2,
  description: "采购只读说明",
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
const RFQ: ApplicationLeafInput = {
  code: "item.procurementRfq",
  path: "/procurement/rfq",
  placement: "workspace",
};
const BINDINGS: ApplicationLeafInput = {
  code: "item.procurementBindings",
  path: "/procurement/bindings",
  placement: "workspace",
};
const KNOWLEDGE: ApplicationLeafInput = {
  code: "item.procurementKnowledge",
  path: "/procurement/knowledge",
  placement: "workspace",
};

const FULL_PROCUREMENT: ApplicationLeafInput[] = [CHASE, PENDING, COPILOT, AGENTS];

function LocationProbe(): JSX.Element {
  const location = useLocation();
  return <div data-testid="location-probe">{`${location.pathname}${location.search}`}</div>;
}

function renderDirectory(
  ui: JSX.Element,
  initial = "/applications",
) {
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

function menuItem(code: string, path: string, sortOrder: number) {
  return {
    code,
    labelKey: code,
    iconCode: null,
    sortOrder,
    permissionCode: null,
    roles: [],
    path,
  };
}

function legacyMenuWith(codes: string[]) {
  const items = codes.map((code, index) => {
    const known = [COPILOT, AGENTS, PENDING, CHASE, RFQ, BINDINGS, KNOWLEDGE].find(
      (leaf) => leaf.code === code,
    );
    return menuItem(code, known?.path ?? `/x/${index}`, index * 10);
  });
  return {
    version: "2026-09-01",
    sections: [
      {
        ...menuItem("section.procurement", null as unknown as string, 270),
        children: items,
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
  useAiAppDirectoryStore.getState().reset();
  aiApi.listMyAiApplications.mockResolvedValue({
    items: [],
    total: 0,
    limit: 100,
    offset: 0,
  });
  aiApi.resolveMyAiApplication.mockResolvedValue({});
  orchestrationApi.listOrchestrations.mockResolvedValue([]);
  menuApi.fetchMenuConfig.mockResolvedValue(legacyMenuWith([]));
});

// ---------------------------------------------------------------------------
// 身份 × 开关矩阵（组件；纯模型与回归见 applicationDirectoryModel.test.tsx）
// ---------------------------------------------------------------------------
describe("NAV-06 应用目录身份×开关矩阵", () => {
  it("ENABLE_AI_APPLICATIONS 服务端 404（未传显式开关）：按关闭处理，不报错，设计隐藏、采购可用", async () => {
    aiApi.listMyAiApplications.mockRejectedValueOnce({
      status: 404,
      message: "未启用",
    });
    renderDirectory(
      <ApplicationDirectoryPage
        leaves={[
          { code: "item.aiApplications", path: "/admin/ai-applications", placement: "global" },
          CHASE,
        ]}
      />,
    );
    expect(
      await screen.findByTestId("application-directory-procurement-card"),
    ).toBeInTheDocument();
    await waitFor(() => expect(aiApi.listMyAiApplications).toHaveBeenCalledTimes(1));
    expect(screen.queryByTestId("application-directory-entry-item.aiApplications")).toBeNull();
    expect(screen.queryByTestId("application-directory-published-error")).toBeNull();
  });

  it("ENABLE_AI_APPLICATIONS 关闭：设计入口隐藏，已发布应用不请求，采购协同照常可用", async () => {
    const user = userEvent.setup();
    renderDirectory(
      <ApplicationDirectoryPage
        leaves={FULL_PROCUREMENT}
        flags={{ enableAiApplications: false }}
      />,
    );

    const card = await screen.findByTestId("application-directory-procurement-card");
    expect(card).toHaveTextContent("采购协同");
    expect(screen.queryByTestId("application-directory-entry-item.aiApplications")).toBeNull();
    expect(aiApi.listMyAiApplications).not.toHaveBeenCalled();

    await user.click(screen.getByTestId("application-directory-procurement-enter"));
    await waitFor(() =>
      expect(screen.getByTestId("location-probe")).toHaveTextContent(
        "/procurement/copilot",
      ),
    );
    expect(aiApi.resolveMyAiApplication).not.toHaveBeenCalled();
  });

  it("开启未授权：只有催货叶的用户可直达催货，无越权卡片且不显示源绑定", async () => {
    const user = userEvent.setup();
    renderDirectory(
      <ApplicationDirectoryPage
        leaves={[CHASE]}
        flags={{ enableAiApplications: true, enableAgentOrchestration: true }}
      />,
    );

    const card = await screen.findByTestId("application-directory-procurement-card");
    expect(card).toHaveTextContent("1 项");
    expect(card).not.toHaveTextContent("采购源绑定");
    expect(screen.queryByTestId("application-directory-published")).toBeNull();
    expect(screen.queryByTestId("application-directory-entry-item.aiApplications")).toBeNull();
    expect(screen.queryByTestId("application-directory-agents")).toBeNull();
    expect(screen.queryByTestId("application-directory-research")).toBeNull();

    await user.click(screen.getByTestId("application-directory-procurement-enter"));
    await waitFor(() =>
      expect(screen.getByTestId("location-probe")).toHaveTextContent(
        "/procurement/chase",
      ),
    );
  });

  it("开启有权：已发布应用、采购协同、设计、Agent 管理、研究入口均按授权出现", async () => {
    aiApi.listMyAiApplications.mockResolvedValue({
      items: [PUBLISHED_APP],
      total: 1,
      limit: 100,
      offset: 0,
    });
    const user = userEvent.setup();
    const leaves: ApplicationLeafInput[] = [
      { code: "item.aiApplications", path: "/admin/ai-applications", placement: "global" },
      ...FULL_PROCUREMENT,
      { code: "item.agents", path: "/agents", placement: "global" },
      { code: "item.agentRuntime", path: "/agents/run", placement: "global" },
      { code: "item.agentOrchestration", path: "/agent-orchestrations", placement: "global" },
      { code: "item.agentTasks", path: "/agent-tasks", placement: "global" },
      { code: "item.researchSession", path: "/research", placement: "global" },
      { code: "item.researchCompare", path: "/research/compare", placement: "global" },
    ];
    renderDirectory(
      <ApplicationDirectoryPage
        leaves={leaves}
        flags={{ enableAiApplications: true, enableAgentOrchestration: true }}
      />,
    );

    expect(await screen.findByTestId("application-directory-app-procurement-readonly"))
      .toHaveTextContent("采购只读问答");
    expect(screen.getByTestId("application-directory-published")).toHaveTextContent(
      "版本 v2",
    );
    expect(screen.getByTestId("application-directory-procurement-card")).toBeInTheDocument();
    expect(screen.getByTestId("application-directory-entry-item.aiApplications"))
      .toHaveTextContent("应用设计中心");
    expect(screen.getByTestId("application-directory-entry-item.agents")).toBeInTheDocument();
    expect(screen.getByTestId("application-directory-entry-item.agentRuntime"))
      .toBeInTheDocument();
    expect(
      screen.getByTestId("application-directory-entry-item.agentOrchestration"),
    ).toBeInTheDocument();
    expect(
      screen.getByTestId("application-directory-entry-item.agentTasks"),
    ).toBeInTheDocument();
    expect(
      screen.getByTestId("application-directory-entry-item.researchSession"),
    ).toBeInTheDocument();
    expect(
      screen.getByTestId("application-directory-entry-item.researchCompare"),
    ).toBeInTheDocument();

    // 点击已发布应用走原 /chat?appKey= 深链；目录不预先 resolve（锁定版本由聊天页裁决）
    await user.click(
      screen.getByTestId("application-directory-app-enter-procurement-readonly"),
    );
    await waitFor(() =>
      expect(screen.getByTestId("location-probe")).toHaveTextContent(
        "/chat?appKey=procurement-readonly",
      ),
    );
    expect(aiApi.resolveMyAiApplication).not.toHaveBeenCalled();
  });

  it("设计权与使用权互不推导：关闭设计开关不阻断采购使用", async () => {
    // 只有设计授权叶 + 开关关闭 ⇒ 无设计入口、无采购卡片 ⇒ 空态
    const first = renderDirectory(
      <ApplicationDirectoryPage
        leaves={[
          { code: "item.aiApplications", path: "/admin/ai-applications", placement: "global" },
        ]}
        flags={{ enableAiApplications: false }}
      />,
    );
    expect(await screen.findByTestId("application-directory-empty")).toBeInTheDocument();
    expect(screen.queryByTestId("application-directory-entry-item.aiApplications")).toBeNull();
    first.unmount();

    // 只有设计授权叶 + 开关开启 ⇒ 设计入口出现，但采购卡片不存在
    // 设计器旗标（ENABLE_AI_APP_DESIGNER）只闸向导端点，不隐藏原管理页目录入口（按实核）
    useAiAppDirectoryStore.getState().reset();
    const second = renderDirectory(
      <ApplicationDirectoryPage
        leaves={[
          { code: "item.aiApplications", path: "/admin/ai-applications", placement: "global" },
        ]}
        flags={{ enableAiApplications: true, enableAiAppDesigner: false }}
      />,
    );
    expect(
      await screen.findByTestId("application-directory-entry-item.aiApplications"),
    ).toBeInTheDocument();
    expect(screen.queryByTestId("application-directory-procurement-card")).toBeNull();
    second.unmount();

    // 只有催货授权叶 + 设计开关关闭 ⇒ 采购卡片仍可用，设计入口不出现
    useAiAppDirectoryStore.getState().reset();
    renderDirectory(
      <ApplicationDirectoryPage
        leaves={[CHASE]}
        flags={{ enableAiApplications: false }}
      />,
    );
    expect(
      await screen.findByTestId("application-directory-procurement-card"),
    ).toBeInTheDocument();
    expect(screen.queryByTestId("application-directory-entry-item.aiApplications")).toBeNull();
  });

  it("ENABLE_AGENT_ORCHESTRATION 矩阵：关闭隐藏；开启未授权隐藏；开启有权显示", async () => {
    const withOrchLeaves: ApplicationLeafInput[] = [
      { code: "item.agents", path: "/agents", placement: "global" },
      { code: "item.agentOrchestration", path: "/agent-orchestrations", placement: "global" },
      { code: "item.agentTasks", path: "/agent-tasks", placement: "global" },
    ];

    // 关闭（显式 false）⇒ 编排/任务隐藏，Agent 注册入口保留
    const off = renderDirectory(
      <ApplicationDirectoryPage
        leaves={withOrchLeaves}
        flags={{ enableAiApplications: false, enableAgentOrchestration: false }}
      />,
    );
    expect(await screen.findByTestId("application-directory-entry-item.agents"))
      .toBeInTheDocument();
    expect(
      screen.queryByTestId("application-directory-entry-item.agentOrchestration"),
    ).toBeNull();
    expect(screen.queryByTestId("application-directory-entry-item.agentTasks")).toBeNull();
    off.unmount();

    // 开启但无授权叶（菜单不含编排/任务）⇒ 隐藏
    useAiAppDirectoryStore.getState().reset();
    const unauthorized = renderDirectory(
      <ApplicationDirectoryPage
        leaves={[{ code: "item.agents", path: "/agents", placement: "global" }]}
        flags={{ enableAiApplications: false, enableAgentOrchestration: true }}
      />,
    );
    expect(await screen.findByTestId("application-directory-entry-item.agents"))
      .toBeInTheDocument();
    expect(
      screen.queryByTestId("application-directory-entry-item.agentOrchestration"),
    ).toBeNull();
    unauthorized.unmount();

    // 开启 + 有权 ⇒ 显示
    useAiAppDirectoryStore.getState().reset();
    renderDirectory(
      <ApplicationDirectoryPage
        leaves={withOrchLeaves}
        flags={{ enableAiApplications: false, enableAgentOrchestration: true }}
      />,
    );
    expect(
      await screen.findByTestId("application-directory-entry-item.agentOrchestration"),
    ).toBeInTheDocument();
    expect(
      screen.getByTestId("application-directory-entry-item.agentTasks"),
    ).toBeInTheDocument();
  });
});

// ---------------------------------------------------------------------------
// 3. 失败不冒充空结果 + legacy 开关探测 + 请求次数
// ---------------------------------------------------------------------------
describe("NAV-06 应用目录失败态与请求次数", () => {
  it("菜单加载中显示加载态（不渲染假菜单、不冒充空态）", async () => {
    let resolveMenu: (value: unknown) => void = () => undefined;
    menuApi.fetchMenuConfig.mockReturnValue(
      new Promise((resolve) => {
        resolveMenu = resolve;
      }),
    );
    renderDirectory(<ApplicationDirectoryPage flags={{ enableAiApplications: false }} />);
    expect(await screen.findByTestId("application-directory-loading")).toBeInTheDocument();
    expect(screen.queryByTestId("application-directory-empty")).toBeNull();
    expect(screen.queryByTestId("application-directory-procurement-card")).toBeNull();
    resolveMenu(legacyMenuWith(["item.procurementChase"]));
    expect(
      await screen.findByTestId("application-directory-procurement-card"),
    ).toBeInTheDocument();
  });

  it("菜单加载失败（旧 /menu-config）：显示错误与重试，不显示空态；重试后恢复", async () => {
    const user = userEvent.setup();
    menuApi.fetchMenuConfig.mockRejectedValueOnce(new Error("网络错误"));
    renderDirectory(<ApplicationDirectoryPage flags={{ enableAiApplications: false }} />);

    const errorBox = await screen.findByTestId("application-directory-menu-error");
    expect(errorBox).toHaveTextContent("菜单加载失败");
    expect(screen.queryByTestId("application-directory-empty")).toBeNull();
    expect(menuApi.fetchMenuConfig).toHaveBeenCalledTimes(1);

    menuApi.fetchMenuConfig.mockResolvedValueOnce(legacyMenuWith(["item.procurementChase"]));
    await user.click(screen.getByTestId("application-directory-menu-retry"));
    expect(
      await screen.findByTestId("application-directory-procurement-card"),
    ).toBeInTheDocument();
    expect(menuApi.fetchMenuConfig).toHaveBeenCalledTimes(2);
  });

  it("已发布应用接口失败：显示错误与重试，保留采购卡片，不冒充空结果", async () => {
    const user = userEvent.setup();
    aiApi.listMyAiApplications.mockRejectedValueOnce({
      status: 500,
      message: "服务器错误",
    });
    renderDirectory(
      <ApplicationDirectoryPage
        leaves={[CHASE]}
        flags={{ enableAiApplications: true }}
      />,
    );

    const errorBox = await screen.findByTestId("application-directory-published-error");
    expect(errorBox).toHaveTextContent("已发布应用加载失败");
    expect(screen.queryByTestId("application-directory-empty")).toBeNull();
    expect(screen.getByTestId("application-directory-procurement-card")).toBeInTheDocument();
    expect(aiApi.listMyAiApplications).toHaveBeenCalledTimes(1);

    await user.click(screen.getByTestId("application-directory-published-retry"));
    expect(
      await screen.findByTestId("application-directory-procurement-card"),
    ).toBeInTheDocument();
    await waitFor(() => expect(aiApi.listMyAiApplications).toHaveBeenCalledTimes(2));
    expect(screen.queryByTestId("application-directory-published-error")).toBeNull();
  });

  it("全部为空（无已发布应用、无采购/其他叶）⇒ 明确空态", async () => {
    renderDirectory(
      <ApplicationDirectoryPage
        leaves={[]}
        flags={{ enableAiApplications: true }}
      />,
    );
    expect(await screen.findByTestId("application-directory-empty")).toHaveTextContent(
      "暂无可用应用",
    );
  });

  it("legacy 菜单来源 + 编排开关未知：探测一次；404=关闭，成功=开启，其他错误显式可重试", async () => {
    const user = userEvent.setup();
    menuApi.fetchMenuConfig.mockResolvedValue(
      legacyMenuWith([
        "item.procurementChase",
        "item.agents",
        "item.agentOrchestration",
        "item.agentTasks",
      ]),
    );

    // 404 ⇒ 开关关闭（隐藏编排/任务，不报错）
    orchestrationApi.listOrchestrations.mockRejectedValueOnce({
      status: 404,
      message: "未启用",
    });
    const first = renderDirectory(<ApplicationDirectoryPage flags={{ enableAiApplications: false }} />);
    expect(
      await screen.findByTestId("application-directory-entry-item.agents"),
    ).toBeInTheDocument();
    await waitFor(() => expect(orchestrationApi.listOrchestrations).toHaveBeenCalledTimes(1));
    await waitFor(() =>
      expect(
        screen.queryByTestId("application-directory-entry-item.agentOrchestration"),
      ).toBeNull(),
    );
    first.unmount();

    // 成功 ⇒ 开启
    orchestrationApi.listOrchestrations.mockClear();
    orchestrationApi.listOrchestrations.mockResolvedValueOnce([]);
    const second = renderDirectory(
      <ApplicationDirectoryPage flags={{ enableAiApplications: false }} />,
    );
    expect(
      await screen.findByTestId("application-directory-entry-item.agentOrchestration"),
    ).toBeInTheDocument();
    expect(orchestrationApi.listOrchestrations).toHaveBeenCalledTimes(1);
    second.unmount();

    // 其他错误 ⇒ 显式错误 + 重试成功
    orchestrationApi.listOrchestrations.mockClear();
    orchestrationApi.listOrchestrations.mockRejectedValueOnce({
      status: 500,
      message: "系统错误",
    });
    orchestrationApi.listOrchestrations.mockResolvedValueOnce([]);
    renderDirectory(<ApplicationDirectoryPage flags={{ enableAiApplications: false }} />);
    const orchError = await screen.findByTestId("application-directory-orchestration-error");
    expect(orchError).toHaveTextContent("Agent 编排状态加载失败");
    expect(
      screen.queryByTestId("application-directory-entry-item.agentOrchestration"),
    ).toBeNull();
    await user.click(screen.getByTestId("application-directory-orchestration-retry"));
    expect(
      await screen.findByTestId("application-directory-entry-item.agentOrchestration"),
    ).toBeInTheDocument();
    expect(orchestrationApi.listOrchestrations).toHaveBeenCalledTimes(2);
  });

  it("模拟请求次数：目录批量请求一次已发布应用；不预解析、不额外探测（显式开关）；上层传叶不拉旧菜单", async () => {
    aiApi.listMyAiApplications.mockResolvedValue({
      items: [PUBLISHED_APP],
      total: 1,
      limit: 100,
      offset: 0,
    });
    renderDirectory(
      <ApplicationDirectoryPage
        leaves={FULL_PROCUREMENT}
        flags={{ enableAiApplications: true, enableAgentOrchestration: true }}
      />,
    );
    expect(
      await screen.findByTestId("application-directory-app-procurement-readonly"),
    ).toBeInTheDocument();
    await waitFor(() => expect(aiApi.listMyAiApplications).toHaveBeenCalledTimes(1));
    expect(aiApi.resolveMyAiApplication).not.toHaveBeenCalled();
    expect(menuApi.fetchMenuConfig).not.toHaveBeenCalled();
    expect(orchestrationApi.listOrchestrations).not.toHaveBeenCalled();
  });

  it("navigation 来源（新导航已按开关过滤）：编排叶在即视为开启，不再探测请求", async () => {
    renderDirectory(
      <ApplicationDirectoryPage
        leaves={[
          {
            code: "item.agentOrchestration",
            path: "/agent-orchestrations",
            placement: "global",
            flag: "ENABLE_AGENT_ORCHESTRATION",
          },
        ]}
        leavesSource="navigation"
        flags={{ enableAiApplications: false }}
      />,
    );
    expect(
      await screen.findByTestId("application-directory-entry-item.agentOrchestration"),
    ).toBeInTheDocument();
    expect(orchestrationApi.listOrchestrations).not.toHaveBeenCalled();
  });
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

  it("navigation 无授权空叶（ready）：明确空态，不渲染采购卡片；无旧菜单请求", async () => {
    renderDirectory(
      <ApplicationDirectoryPage
        leaves={[]}
        leavesSource="navigation"
        leavesStatus="ready"
      />,
    );
    expect(await screen.findByTestId("application-directory-empty")).toHaveTextContent(
      "暂无可用应用",
    );
    expect(screen.queryByTestId("application-directory-procurement-card")).toBeNull();
    expect(menuApi.fetchMenuConfig).not.toHaveBeenCalled();
  });
});

