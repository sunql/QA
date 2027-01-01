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

import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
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

  it("UI-02/UI-V11：页面说明默认收起，点击「使用帮助」展开用户操作步骤", async () => {
    const user = userEvent.setup();
    renderDirectory(
      <ApplicationDirectoryPage
        leaves={FULL_PROCUREMENT}
        flags={{ enableAiApplications: false }}
      />,
    );
    await screen.findByTestId("application-directory-procurement-card");
    expect(screen.queryByText("这里显示什么")).toBeNull();
    await user.click(screen.getByTestId("ui02-app-directory-help-trigger"));
    const help = await screen.findByTestId("ui02-app-directory-help-content");
    expect(within(help).getByText("这里显示什么")).toBeInTheDocument();
    // UI-V11：帮助正文改为用户操作步骤（不再展示「服务端运行目录 / 有效菜单授权叶」工程文案）
    const steps = within(help).getAllByRole("listitem");
    expect(steps).toHaveLength(3);
    expect(steps[0]).toHaveTextContent("已发布应用");
    expect(steps[1]).toHaveTextContent("采购协同");
    expect(steps[2]).toHaveTextContent("进入");
    expect(within(help).queryByText(/服务端运行目录|有效菜单授权叶/)).toBeNull();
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

  it("无任何授权叶（无已发布应用）⇒ 未授权态（与空目录可区分，不冒充加载失败）", async () => {
    renderDirectory(
      <ApplicationDirectoryPage
        leaves={[]}
        flags={{ enableAiApplications: true }}
      />,
    );
    expect(
      await screen.findByTestId("application-directory-unauthorized"),
    ).toHaveTextContent("暂无授权菜单");
    expect(screen.queryByTestId("application-directory-empty")).toBeNull();
    expect(screen.queryByTestId("application-directory-published-error")).toBeNull();
  });

  it("有授权叶但无目录条目（授权叶不属于应用目录）⇒ 空目录态", async () => {
    renderDirectory(
      <ApplicationDirectoryPage
        leaves={[{ code: "item.chat", path: "/chat", placement: "utility" }]}
        flags={{ enableAiApplications: true }}
      />,
    );
    expect(await screen.findByTestId("application-directory-empty")).toHaveTextContent(
      "暂无可用应用",
    );
    expect(screen.queryByTestId("application-directory-unauthorized")).toBeNull();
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

  it("UI-03：采购协同仍为一张卡片并套用统一外观；授权子页与设计/运行边界不变", async () => {
    renderDirectory(
      <ApplicationDirectoryPage
        leaves={[
          { code: "item.aiApplications", path: "/admin/ai-applications", placement: "global" },
          ...FULL_PROCUREMENT,
        ]}
        flags={{ enableAiApplications: false }}
      />,
    );
    const cards = await screen.findAllByTestId(
      "application-directory-procurement-card",
    );
    expect(cards).toHaveLength(1);
    expect(cards[0]).toHaveAttribute("data-card-surface", "true");
    expect(cards[0]).toHaveTextContent("采购协同");
    expect(cards[0]).toHaveTextContent("已授权子功能 4 项");
    for (const leaf of FULL_PROCUREMENT) {
      expect(screen.getByTestId(`application-directory-procurement-leaf-${leaf.code}`))
        .toBeInTheDocument();
    }
    // 设计入口受开关约束（此处开关关闭 ⇒ 隐藏），采购卡片的授权子页不因此丢失
    expect(screen.queryByTestId("application-directory-design")).toBeNull();
    expect(screen.queryByTestId("application-directory-agents")).toBeNull();
  });
});

// ---------------------------------------------------------------------------
// 4. Q4-C03：对齐 V31 样板（自适应网格 / 单卡不拉满整行 / 工程文案清理）
// ---------------------------------------------------------------------------
describe("Q4-C03 应用目录对齐 V31 样板（UI-V11）", () => {
  const ALL_ENTRY_LEAVES: ApplicationLeafInput[] = [
    { code: "item.aiApplications", path: "/admin/ai-applications", placement: "global" },
    ...FULL_PROCUREMENT,
    { code: "item.agents", path: "/agents", placement: "global" },
    { code: "item.agentRuntime", path: "/agents/run", placement: "global" },
    { code: "item.agentOrchestration", path: "/agent-orchestrations", placement: "global" },
    { code: "item.agentTasks", path: "/agent-tasks", placement: "global" },
    { code: "item.researchSession", path: "/research", placement: "global" },
    { code: "item.researchCompare", path: "/research/compare", placement: "global" },
  ];

  it("目录为自适应网格：单卡不拉满整行，各分区卡片都挂在 grid 容器内", async () => {
    const css = readFileSync(
      resolve(
        __dirname,
        "..",
        "components/applications/ApplicationDirectoryPage.module.css",
      ),
      "utf8",
    );
    expect(css).toMatch(/\.grid\s*\{[^}]*display:\s*grid/);
    expect(css).toMatch(
      /grid-template-columns:\s*repeat\(auto-fill,\s*minmax\(280px,\s*1fr\)\)/,
    );

    aiApi.listMyAiApplications.mockResolvedValue({
      items: [PUBLISHED_APP],
      total: 1,
      limit: 100,
      offset: 0,
    });
    renderDirectory(
      <ApplicationDirectoryPage
        leaves={ALL_ENTRY_LEAVES}
        flags={{ enableAiApplications: true, enableAgentOrchestration: true }}
      />,
    );
    await screen.findByTestId("application-directory-app-procurement-readonly");

    const procurementGrid = screen.getByTestId(
      "application-directory-procurement-grid",
    );
    expect(
      within(procurementGrid).getByTestId("application-directory-procurement-card"),
    ).toBeInTheDocument();
    expect(
      within(screen.getByTestId("application-directory-published-grid"))
        .getByTestId("application-directory-app-procurement-readonly"),
    ).toBeInTheDocument();
    expect(
      within(screen.getByTestId("application-directory-design-grid"))
        .getByTestId("application-directory-entry-item.aiApplications"),
    ).toBeInTheDocument();
    expect(
      within(screen.getByTestId("application-directory-agents-grid"))
        .getByTestId("application-directory-entry-item.agents"),
    ).toBeInTheDocument();
    expect(
      within(screen.getByTestId("application-directory-research-grid"))
        .getByTestId("application-directory-entry-item.researchSession"),
    ).toBeInTheDocument();
  });

  it("移除开关名 / 沿用原页面工程文案与内部应用标识", async () => {
    aiApi.listMyAiApplications.mockResolvedValue({
      items: [PUBLISHED_APP],
      total: 1,
      limit: 100,
      offset: 0,
    });
    renderDirectory(
      <ApplicationDirectoryPage
        leaves={ALL_ENTRY_LEAVES}
        flags={{ enableAiApplications: true, enableAgentOrchestration: true }}
      />,
    );
    await screen.findByTestId("application-directory-app-procurement-readonly");
    expect(
      screen.getByTestId("application-directory-entry-item.aiApplications"),
    ).toBeInTheDocument();

    // 工程文案：开关名（ENABLE_*）与「沿用原…页面」不出现在用户界面
    expect(screen.queryByText(/沿用原/)).toBeNull();
    expect(screen.queryByText(/ENABLE_AGENT_ORCHESTRATION/)).toBeNull();
    expect(screen.queryByText(/开关控制/)).toBeNull();

    // 内部应用标识 appKey 不再展示（卡片仍可用，只是不露内部键）
    const appCard = screen.getByTestId(
      "application-directory-app-procurement-readonly",
    );
    expect(appCard).toHaveTextContent("采购只读问答");
    expect(appCard).not.toHaveTextContent("应用标识");
    expect(appCard).not.toHaveTextContent("procurement-readonly");
  });
});
