/** GOV-01 · 质量联查面板的**交互分支**补测。
 *
 * 既有 `GovernanceQualityPanel.test.tsx` 覆盖的是**渲染口径**（未运行 ≠ 零问题 /
 * 计数不泄露 / admin 写动作可见性）。本文件补的是**操作列与页头按钮**的分支：
 * - 「去维护」⇒ 跳到维护页（`navigate` 带 `maintenancePath`）；
 * - 「流水」⇒ 拉该问题的状态流水，并在「状态流水」页签里回显时间列；
 * - 「扫描批次」页签（admin 专属）⇒ 批次表的时间 / 状态 / 计数三列；
 * - 页头「刷新」与加载失败后的行内「刷新」⇒ 重新拉数据。
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "antd";
import { MemoryRouter } from "react-router-dom";
import GovernanceQualityPanel from "../pages/quality/GovernanceQualityPanel";
import { useAuthStore } from "../stores/authStore";
import type { AuthMeRead } from "../types/auth";
import type {
  GovQualityIssue,
  GovQualityIssueEvent,
  GovQualityScanBatch,
  GovQualitySummary,
} from "../types/governanceQuality";
import * as api from "../api/governanceQuality";

vi.mock("../api/governanceQuality");
vi.mock("../components/EChart", () => ({
  default: ({ testId }: { testId?: string }) => (
    <div data-testid={testId ?? "echart"} />
  ),
}));

/** 只拦 `useNavigate`（其余导出保持真实 ⇒ MemoryRouter 仍可用）。 */
const navMock = vi.hoisted(() => ({ navigate: vi.fn() }));
vi.mock("react-router-dom", async (importOriginal) => {
  const actual = await importOriginal<typeof import("react-router-dom")>();
  return { ...actual, useNavigate: () => navMock.navigate };
});

const ADMIN_USER: AuthMeRead = {
  id: 1,
  username: "admin",
  displayName: "管理员",
  email: null,
  enabled: true,
  mustChangePassword: false,
  roles: ["admin"],
  organizations: [],
  tenantId: "default",
  lastLoginAt: null,
};

const SUMMARY: GovQualitySummary = {
  totalVisible: 1,
  byCategory: { ASSET_OWNERSHIP: 1 },
  byStatus: { OPEN: 1 },
  categoryStates: {
    ASSET_OWNERSHIP: { state: "FINDINGS", issueCount: 1, detail: "" },
  },
  categories: [
    { category: "ASSET_OWNERSHIP", title: "资产责任缺失", ruleCount: 1, ruleKeys: ["A"] },
  ],
};

const ISSUES: GovQualityIssue[] = [
  {
    id: 11,
    objectKey: "class:DEMO",
    objectKind: "class",
    ruleKey: "OWNER_MISSING",
    category: "ASSET_OWNERSHIP",
    categoryTitle: "资产责任缺失",
    versionKey: "v1",
    severity: "HIGH",
    title: "资产缺少责任部门或责任人",
    status: "OPEN",
    owner: "dept-a",
    responsibleUser: null,
    firstSeenAt: "2026-12-24T01:00:00Z",
    lastSeenAt: "2026-12-24T02:00:00Z",
    occurrenceCount: 2,
    firstBatchNo: "GOV-1",
    lastBatchNo: "GOV-2",
    closedAt: null,
    closeEvidence: null,
    evidence: null,
    maintenancePath: "/ontology/objects/class:DEMO",
  },
];

const BATCHES: GovQualityScanBatch[] = [
  {
    batchNo: "GOV-2",
    actor: "admin",
    startedAt: "2026-12-24T03:00:00Z",
    finishedAt: "2026-12-24T03:05:00Z",
    status: "COMPLETED",
    categoryStates: {},
    issueCounts: { created: 1, refreshed: 2, closed: 3, reopened: 4 },
  },
];

const EVENTS: GovQualityIssueEvent[] = [
  {
    id: 21,
    issueId: 11,
    eventType: "OPENED",
    batchNo: "GOV-1",
    actor: "admin",
    detail: null,
    createdTime: "2026-12-24T01:00:00Z",
  },
];

function renderPanel() {
  return render(
    <App>
      <MemoryRouter>
        <GovernanceQualityPanel />
      </MemoryRouter>
    </App>,
  );
}

describe("GovernanceQualityPanel · 交互分支", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useAuthStore.setState({ user: ADMIN_USER });
    vi.mocked(api.getSummary).mockResolvedValue(SUMMARY);
    vi.mocked(api.listIssues).mockResolvedValue(ISSUES);
    vi.mocked(api.getTrend).mockResolvedValue({
      days: ["2026-12-24"],
      opened: [1],
      closed: [0],
    });
    vi.mocked(api.listScanBatches).mockResolvedValue(BATCHES);
    vi.mocked(api.listIssueEvents).mockResolvedValue(EVENTS);
  });

  it("「去维护」跳转维护页（带问题自身的维护路径）", async () => {
    renderPanel();
    await waitFor(() => expect(screen.getByTestId("govq-panel")).toBeTruthy());

    await userEvent.click(screen.getByTestId("govq-maintenance-11"));

    expect(navMock.navigate).toHaveBeenCalledWith("/ontology/objects/class:DEMO");
  });

  it("「流水」拉该问题的状态流水，并在「状态流水」页签回显", async () => {
    renderPanel();
    await waitFor(() => expect(screen.getByTestId("govq-panel")).toBeTruthy());

    await userEvent.click(screen.getByTestId("govq-events-11"));
    await waitFor(() =>
      expect(api.listIssueEvents).toHaveBeenCalledWith(11),
    );

    await userEvent.click(screen.getByText("状态流水"));
    await waitFor(() => expect(screen.getByText("OPENED")).toBeTruthy());
    expect(screen.getByText("GOV-1")).toBeTruthy();
  });

  it("admin 的「扫描批次」页签渲染批次的时间 / 状态 / 计数", async () => {
    renderPanel();
    await waitFor(() => expect(screen.getByTestId("govq-panel")).toBeTruthy());

    await userEvent.click(screen.getByText("扫描批次"));
    await waitFor(() => expect(screen.getByText("GOV-2")).toBeTruthy());
    // 计数列：新建 / 刷新 / 关单 / 重开
    expect(screen.getByText("+1 / ↻2 / ✓3 / ↺4")).toBeTruthy();
    // 枚举状态码按界面规范中文显示（不再直接显示 COMPLETED）。
    expect(screen.getByText("已完成")).toBeTruthy();
  });

  it("页头「刷新」重新拉取汇总", async () => {
    renderPanel();
    await waitFor(() => expect(screen.getByTestId("govq-panel")).toBeTruthy());
    const before = vi.mocked(api.getSummary).mock.calls.length;

    await userEvent.click(
      screen.getAllByRole("button", { name: /刷\s*新/ })[0],
    );

    await waitFor(() =>
      expect(vi.mocked(api.getSummary).mock.calls.length).toBeGreaterThan(before),
    );
  });

  it("加载失败后行内「刷新」也能重试", async () => {
    vi.mocked(api.getSummary).mockRejectedValueOnce(new Error("boom"));
    vi.mocked(api.listIssues).mockRejectedValueOnce(new Error("boom"));
    vi.mocked(api.getTrend).mockRejectedValueOnce(new Error("boom"));

    renderPanel();
    await waitFor(() =>
      expect(screen.getByText("质量联查数据加载失败，请重试。")).toBeTruthy(),
    );

    const alert = document.querySelector(".ant-alert-error");
    expect(alert).toBeTruthy();
    fireEvent.click(within(alert as HTMLElement).getByRole("button"));

    await waitFor(() =>
      expect(screen.queryByText("质量联查数据加载失败，请重试。")).toBeNull(),
    );
  });
});
