/** UI-02 · B 线管理页「长篇说明收起与帮助入口」行为测试。
 *
 * 覆盖台账 `docs/nav/evidence/UI-02-admin-survey.md` 的 S/M 类页面：
 * - AdminMenusPage（S 拆分）
 * - AdminOrganizationsPage（M 迁移）
 * - WorkflowDefinitionsPage（S 拆分）
 * - OpsFeedbackPanel（S 拆分；运行看板反馈闭环）
 *
 * 验收口径（UI-02 任务书 §3）：
 * - 默认不常驻长篇教程/用途说明；帮助入口默认关闭；
 * - 点「使用帮助」按需打开 HelpDrawer，原文与顺序保留；
 * - Esc 关闭且焦点回到触发按钮；不重置筛选、不触发重复请求；
 * - 风险/权限/错误/执行后果提示仍默认可见（不依赖打开帮助）。
 */
import { afterAll, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ConfigProvider } from "antd";
import zhCNLocale from "antd/locale/zh_CN";
import { I18nextProvider } from "react-i18next";
import { MemoryRouter } from "react-router-dom";
import { enUS, i18n, zhCN } from "../i18n";
import AdminMenusPage from "../pages/AdminMenusPage";
import AdminOrganizationsPage from "../pages/AdminOrganizationsPage";
import WorkflowDefinitionsPage from "../pages/WorkflowDefinitionsPage";
import OpsFeedbackPanel from "../components/ops/OpsFeedbackPanel";
import type { MenuRow } from "../types/menuConfig";
import type {
  OrganizationRow,
  OrganizationTreeNode,
} from "../types/rbac";
import type { WorkflowDefinitionAdminRead } from "../types/workflow";
import type { OpsFeedbackCase } from "../types/opsFeedback";

const consoleSpy = vi.spyOn(console, "error").mockImplementation(() => {});

const api = vi.hoisted(() => ({
  menu: {
    listMenuRows: vi.fn(),
    listMenuTree: vi.fn(),
    createMenu: vi.fn(),
    updateMenu: vi.fn(),
    deleteMenu: vi.fn(),
  },
  org: {
    listOrganizations: vi.fn(),
    listOrganizationTree: vi.fn(),
    createOrganization: vi.fn(),
    updateOrganization: vi.fn(),
    deleteOrganization: vi.fn(),
    setOrganizationPermissions: vi.fn(),
    getOrganizationPermissions: vi.fn(),
  },
  workflow: {
    listWorkflowDefinitionAdmin: vi.fn(),
    createWorkflowDefinition: vi.fn(),
    updateWorkflowDefinition: vi.fn(),
    publishWorkflowDefinition: vi.fn(),
    disableWorkflowDefinition: vi.fn(),
  },
  feedback: {
    fetchOpsFeedbackCases: vi.fn(),
    fetchOpsFeedbackTrace: vi.fn(),
    fetchOpsOfficialSamples: vi.fn(),
    ingestOpsFeedback: vi.fn(),
  },
}));

vi.mock("../api/menuConfig", () => api.menu);
vi.mock("../api/organizations", () => api.org);
vi.mock("../api/workflow", () => api.workflow);
vi.mock("../api/opsFeedback", () => api.feedback);

function renderWithProviders(ui: React.ReactElement) {
  return render(
    <ConfigProvider locale={zhCNLocale}>
      <I18nextProvider i18n={i18n}>
        <MemoryRouter>{ui}</MemoryRouter>
      </I18nextProvider>
    </ConfigProvider>,
  );
}

function isDrawerOpen(): boolean {
  return document.querySelector(".ant-drawer.ant-drawer-open") !== null;
}

function leafKeys(value: unknown, prefix = ""): string[] {
  if (typeof value !== "object" || value === null) return [prefix];
  return Object.entries(value as Record<string, unknown>).flatMap(([key, child]) =>
    leafKeys(child, prefix ? `${prefix}.${key}` : key),
  );
}

// ---------------------------------------------------------------------------
// Fixtures
// ---------------------------------------------------------------------------

const MENU_ROWS: MenuRow[] = [
  {
    id: 1,
    code: "center.data",
    parentId: null,
    parentCode: null,
    labelKey: "数据中心",
    iconCode: null,
    sortOrder: 10,
    path: null,
    permissionCode: null,
    visible: true,
    hasChildren: true,
    kind: "center",
  },
  {
    id: 2,
    code: "group.g1",
    parentId: 1,
    parentCode: "center.data",
    labelKey: "业务分组",
    iconCode: null,
    sortOrder: 10,
    path: null,
    permissionCode: null,
    visible: true,
    hasChildren: true,
    kind: "group",
  },
  {
    id: 3,
    code: "item.p1",
    parentId: 2,
    parentCode: "group.g1",
    labelKey: "业务对象",
    iconCode: null,
    sortOrder: 10,
    path: "/p1",
    permissionCode: null,
    visible: true,
    hasChildren: false,
    kind: "page",
    hasGrants: true,
  },
];

const ORG_ROW: OrganizationRow = {
  id: 1,
  code: "org.root",
  name: "根组织",
  parentId: null,
  description: null,
  sortOrder: 0,
  createdTime: "2026-01-01T00:00:00Z",
  updatedTime: null,
};

const ORG_TREE: OrganizationTreeNode[] = [
  {
    id: 1,
    code: "org.root",
    name: "根组织",
    sortOrder: 0,
    description: null,
    children: [],
  },
];

const WORKFLOW_DRAFT: WorkflowDefinitionAdminRead = {
  id: 5,
  domainCode: "procurement",
  capabilityCode: "purchase_order_approve",
  version: "v1",
  status: "DRAFT",
  definitionJson: {
    riskLevel: "MEDIUM",
    steps: [{ code: "collect", order: 0, commandType: "po.write" }],
    approvalMatrix: [],
  },
  createdBy: "admin",
  createdTime: "2026-11-17T08:00:00Z",
  updatedTime: "2026-11-17T08:00:00Z",
};

const FEEDBACK_CASE: OpsFeedbackCase = {
  id: 11,
  sampleKey: "sample-1",
  executionId: "exec-1",
  sessionId: "s1",
  feedbackId: 5,
  rating: "down",
  reasonCode: "WRONG_METRIC",
  state: "APPROVED",
  attribution: "SQL_MAPPING",
  attributionNote: null,
  arbitration: "UPHELD",
  arbitrationNote: null,
  ownerPackage: null,
  firstFailureNote: null,
  replayOfCaseId: null,
  replayExecutionId: null,
  approvedAt: "2026-12-24T08:00:00Z",
  closedAt: null,
  actor: "ops-admin",
  createdAt: "2026-12-24T07:00:00Z",
  updatedAt: "2026-12-24T08:00:00Z",
};

describe("UI-02-B · AdminMenusPage（S 拆分）", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.menu.listMenuRows.mockResolvedValue(MENU_ROWS);
    api.menu.listMenuTree.mockResolvedValue([]);
  });

  it("默认无常驻教程，保留改动后果/删除限制提示；打开帮助展示原文与步骤顺序", async () => {
    const user = userEvent.setup();
    renderWithProviders(<AdminMenusPage />);
    const trigger = await screen.findByTestId("ui02-admin-menus-help-trigger");
    expect(trigger).toHaveTextContent("使用帮助");

    // 默认：长篇教程不在页面与 DOM 中。
    expect(screen.queryByText("本页用途与操作步骤")).toBeNull();
    expect(screen.queryByText(/维护导航菜单结构/)).toBeNull();
    expect(screen.queryByText(/旧根为迁移存档/)).toBeNull();

    // 风险/后果类提示默认可见。
    const keepNotice = screen.getByTestId("admin-menus-keep-notice");
    expect(keepNotice).toHaveTextContent("菜单改动只影响导航与授权入口");
    expect(keepNotice).toHaveTextContent("禁止删除");

    const callsBefore = api.menu.listMenuRows.mock.calls.length;

    await user.click(trigger);
    const content = await screen.findByTestId("ui02-admin-menus-help-content");
    expect(content).toHaveTextContent("本页用途与操作步骤");
    const text = content.textContent ?? "";
    const step1 = text.indexOf("① 选择中心预览");
    const step2 = text.indexOf("② 新建或编辑节点");
    const step3 = text.indexOf("③ 拖动调整归属");
    expect(step1).toBeGreaterThan(-1);
    expect(step2).toBeGreaterThan(step1);
    expect(step3).toBeGreaterThan(step2);
    expect(text).toContain("旧根为迁移存档");
    expect(api.menu.listMenuRows.mock.calls.length).toBe(callsBefore);
  });

  it("打开/关闭帮助不重置中心筛选；Esc 关闭且焦点回到触发按钮", async () => {
    const user = userEvent.setup();
    renderWithProviders(<AdminMenusPage />);
    const trigger = await screen.findByTestId("ui02-admin-menus-help-trigger");
    await waitFor(() => expect(api.menu.listMenuRows).toHaveBeenCalled());

    const radio = await screen.findByRole("radio", { name: /数据中心/ });
    fireEvent.click(radio);
    expect(radio).toBeChecked();
    const callsBefore = api.menu.listMenuRows.mock.calls.length;

    trigger.focus();
    await user.click(trigger);
    expect(await screen.findByTestId("ui02-admin-menus-help-content")).toBeInTheDocument();

    await user.keyboard("{Escape}");
    await waitFor(() => expect(isDrawerOpen()).toBe(false));
    expect(trigger).toHaveFocus();
    expect(screen.getByRole("radio", { name: /数据中心/ })).toBeChecked();
    expect(api.menu.listMenuRows.mock.calls.length).toBe(callsBefore);
  });

  it("删除限制仍默认保留在操作附近（禁用 + 原因）", async () => {
    renderWithProviders(<AdminMenusPage />);
    await waitFor(() => expect(screen.getByRole("tab", { name: /列表视图/ })).toBeInTheDocument());
    fireEvent.click(screen.getByRole("tab", { name: /列表视图/ }));
    await waitFor(() => expect(screen.getByText("item.p1")).toBeInTheDocument());
    const row = screen.getByText("item.p1").closest("tr") as HTMLElement;
    const deleteButton = within(row).getByRole("button", { name: /删\s*除/ });
    expect(deleteButton).toBeDisabled();
    expect(deleteButton.getAttribute("title")).toContain("授权引用");
  });
});

describe("UI-02-B · AdminOrganizationsPage（M 迁移）", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.org.listOrganizations.mockResolvedValue([ORG_ROW]);
    api.org.listOrganizationTree.mockResolvedValue(ORG_TREE);
  });

  it("dragHint 默认不常驻；打开帮助展示原文；Esc 关闭焦点返回且不重置页签/不重复请求", async () => {
    const user = userEvent.setup();
    renderWithProviders(<AdminOrganizationsPage />);
    const trigger = await screen.findByTestId("ui02-admin-organizations-help-trigger");
    expect(trigger).toHaveTextContent("使用帮助");
    expect(screen.queryByText("提示：拖拽节点可调整归属")).toBeNull();

    await waitFor(() => expect(api.org.listOrganizations).toHaveBeenCalled());
    fireEvent.click(screen.getByRole("tab", { name: /列表视图/ }));
    await waitFor(() => expect(screen.getByText("根组织")).toBeInTheDocument());
    const callsBefore = api.org.listOrganizations.mock.calls.length;

    trigger.focus();
    await user.click(trigger);
    const content = await screen.findByTestId("ui02-admin-organizations-help-content");
    expect(content).toHaveTextContent("提示：拖拽节点可调整归属");

    await user.keyboard("{Escape}");
    await waitFor(() => expect(isDrawerOpen()).toBe(false));
    expect(trigger).toHaveFocus();
    expect(screen.getByRole("tab", { name: /列表视图/ })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(api.org.listOrganizations.mock.calls.length).toBe(callsBefore);
  });

  it("表单规则提示仍默认保留在操作附近", async () => {
    renderWithProviders(<AdminOrganizationsPage />);
    await screen.findByTestId("ui02-admin-organizations-help-trigger");
    fireEvent.click(screen.getByRole("button", { name: "新建组织" }));
    expect(await screen.findByText("选择上级组织（留空=根组织）")).toBeInTheDocument();
  });
});

describe("UI-02-B · WorkflowDefinitionsPage（S 拆分）", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.workflow.listWorkflowDefinitionAdmin.mockResolvedValue({
      rows: [WORKFLOW_DRAFT],
      total: 1,
    });
  });

  it("默认无常驻用途说明，保留已发布候选规则；帮助内保序展示；Esc 焦点返回且不重复请求", async () => {
    const user = userEvent.setup();
    renderWithProviders(<WorkflowDefinitionsPage />);
    const trigger = await screen.findByTestId("ui02-workflow-definitions-help-trigger");
    expect(trigger).toHaveTextContent("使用帮助");
    expect(screen.queryByText(/定义（模板）决定实例的步骤与审批层级/)).toBeNull();

    const keepNotice = screen.getByTestId("workflow-definitions-keep-notice");
    expect(keepNotice).toHaveTextContent("只有「已发布」的定义会出现在提交候选集里");
    await waitFor(() => expect(screen.getByText("v1")).toBeInTheDocument());

    const callsBefore = api.workflow.listWorkflowDefinitionAdmin.mock.calls.length;
    trigger.focus();
    await user.click(trigger);
    const content = await screen.findByTestId("ui02-workflow-definitions-help-content");
    expect(content).toHaveTextContent("定义（模板）决定实例的步骤与审批层级");

    await user.keyboard("{Escape}");
    await waitFor(() => expect(isDrawerOpen()).toBe(false));
    expect(trigger).toHaveFocus();
    expect(api.workflow.listWorkflowDefinitionAdmin.mock.calls.length).toBe(callsBefore);
  });

  it("加载失败错误提示默认可见，开关帮助后仍在", async () => {
    const user = userEvent.setup();
    api.workflow.listWorkflowDefinitionAdmin.mockRejectedValue(
      Object.assign(new Error("需要 admin 角色"), { status: 403 }),
    );
    renderWithProviders(<WorkflowDefinitionsPage />);
    const trigger = await screen.findByTestId("ui02-workflow-definitions-help-trigger");
    expect(await screen.findByText(/需要 admin 角色/)).toBeInTheDocument();

    await user.click(trigger);
    await screen.findByTestId("ui02-workflow-definitions-help-content");
    await user.keyboard("{Escape}");
    await waitFor(() => expect(isDrawerOpen()).toBe(false));
    expect(screen.getByText(/需要 admin 角色/)).toBeInTheDocument();
  });
});

describe("UI-02-B · OpsFeedbackPanel（S 拆分）", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.feedback.fetchOpsFeedbackCases.mockResolvedValue({
      rows: [FEEDBACK_CASE],
      total: 1,
      offset: 0,
      limit: 50,
    });
    api.feedback.fetchOpsOfficialSamples.mockResolvedValue({
      officialSampleCount: 1,
      approvedCaseCount: 1,
      pendingCaseCount: 0,
    });
  });

  it("默认无常驻面板说明，保留管理员权限与分母口径提示；帮助内保序展示；开关不重复请求", async () => {
    const user = userEvent.setup();
    renderWithProviders(<OpsFeedbackPanel />);
    const trigger = await screen.findByTestId("ui02-ops-feedback-help-trigger");
    expect(trigger).toHaveTextContent("使用帮助");

    expect(screen.queryByText(/本面板展示反馈闭环案件与正式评分分母/)).toBeNull();
    expect(screen.queryByText(/点击「追溯」可查看反馈/)).toBeNull();

    const keepNotice = screen.getByTestId("ops-feedback-keep-notice");
    expect(keepNotice).toHaveTextContent("导入 / 审批等写动作仅管理员可见");
    expect(screen.getByText(/未批准样本不进，重放不重复入题/)).toBeInTheDocument();

    await waitFor(() => expect(screen.getByText("sample-1")).toBeInTheDocument());
    const callsBefore = api.feedback.fetchOpsFeedbackCases.mock.calls.length;

    trigger.focus();
    await user.click(trigger);
    const content = await screen.findByTestId("ui02-ops-feedback-help-content");
    const text = content.textContent ?? "";
    expect(text).toContain("本面板展示反馈闭环案件与正式评分分母（唯一题数）");
    const step1 = text.indexOf("点击「追溯」可查看反馈");
    const step2 = text.indexOf("可在站内跳转到质量台账");
    expect(step1).toBeGreaterThan(-1);
    expect(step2).toBeGreaterThan(step1);

    await user.keyboard("{Escape}");
    await waitFor(() => expect(isDrawerOpen()).toBe(false));
    expect(trigger).toHaveFocus();
    expect(api.feedback.fetchOpsFeedbackCases.mock.calls.length).toBe(callsBefore);
  });

  it("请求失败提示默认可见，开关帮助后仍可见", async () => {
    const user = userEvent.setup();
    api.feedback.fetchOpsOfficialSamples.mockRejectedValue(new Error("boom"));
    api.feedback.fetchOpsFeedbackCases.mockRejectedValue(new Error("boom"));
    renderWithProviders(<OpsFeedbackPanel />);
    const trigger = await screen.findByTestId("ui02-ops-feedback-help-trigger");
    expect(await screen.findByText("反馈闭环加载失败")).toBeInTheDocument();

    await user.click(trigger);
    await screen.findByTestId("ui02-ops-feedback-help-content");
    await user.keyboard("{Escape}");
    await waitFor(() => expect(isDrawerOpen()).toBe(false));
    expect(screen.getByText("反馈闭环加载失败")).toBeInTheDocument();
  });
});

describe("UI-02-B · i18n 文案键（含 MenuGrantModal 拆分的文案键）", () => {
  it("zh-CN / en-US 的 ui02B 键集完全同步", () => {
    expect(leafKeys(enUS.ui02B).sort()).toEqual(leafKeys(zhCN.ui02B).sort());
  });

  it("MenuGrantModal 树提示拆分为帮助文案与保留的权限保证（本轮仅新增键，组件后接）", () => {
    expect(zhCN.ui02B.menuGrant.helpIntro).toBe(
      "勾选分组=全选其下页面；仅保存页面级授权码。",
    );
    expect(zhCN.ui02B.menuGrant.keepNotice).toBe("隐藏项不会被静默授权或撤权。");
    expect(enUS.ui02B.menuGrant.helpIntro).toContain("page-level grant codes");
    expect(enUS.ui02B.menuGrant.keepNotice).toContain("Hidden items");
  });
});

afterAll(() => {
  consoleSpy.mockRestore();
});
