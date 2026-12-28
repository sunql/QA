/** GOV-01 · 质量联查面板（`GovernanceQualityPanel`）单测。
 *
 * 覆盖两条**硬要求**（各有正反用例）：
 *
 * 1. **未运行 ≠ 零问题**
 *    - `NOT_RUN` / `ERROR` 的类 ⇒ 问题数显示「—」而**不是** 0；
 *    - `OK` 的类（真的跑了、零问题）⇒ 显示 0。
 *    ⇒ 反假绿：不靠「页面渲染没崩」断言，靠**具体数值**。
 *
 * 2. **计数不泄露**
 *    - 页面只展示后端给的 `totalVisible`（可见口径）；
 *    - 页面**不得**出现任何全量 / 隐藏计数 ⇒ 断言 DOM 上只有可见口径那一个数；
 *    - 非 admin 看不到「发起扫描」等写动作（后端 requireAdmin ⇒ 发了也是 403）。
 *
 * 断言一律落在**行为**上：调了哪个 api、传了什么参数、状态落到哪。
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "antd";
import { MemoryRouter, useLocation, useNavigate } from "react-router-dom";
import GovernanceQualityPanel from "../pages/quality/GovernanceQualityPanel";
import { useAuthStore } from "../stores/authStore";
import type { AuthMeRead } from "../types/auth";
import type {
  GovQualityIssue,
  GovQualitySummary,
} from "../types/governanceQuality";
import * as api from "../api/governanceQuality";
import {
  QUALITY_FALLBACK_PATH,
  buildFeedbackReturnPath,
  buildIssueDetailLink,
  buildSafeQualityLink,
  isConfirmedFeedbackLink,
  parseCaseIdParam,
  sanitizeQualityBackLinkParams,
} from "../utils/governanceQualityLink";

vi.mock("../api/governanceQuality");
vi.mock("../components/EChart", () => ({
  default: ({ testId }: { testId?: string }) => (
    <div data-testid={testId ?? "echart"} />
  ),
}));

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

const NORMAL_USER: AuthMeRead = {
  ...ADMIN_USER,
  id: 2,
  username: "alice",
  displayName: "普通用户",
  roles: ["user"],
};

/**
 * 逐类状态刻意取**互不相同**的值：
 * - `OK` ⇒ issueCount 0（真跑了、零问题）
 * - `FINDINGS` ⇒ issueCount 3
 * - `NOT_RUN` ⇒ issueCount 0（**没跑** ⇒ 不能显示 0，要显示「—」）
 * - `ERROR` ⇒ issueCount 0（出错 ⇒ 同上）
 *
 * ⇒ 「NOT_RUN 显示 —」与「OK 显示 0」必须靠**不同的数值**区分开，
 * 否则两个都显示 0 时任何断言都恒真。
 */
const SUMMARY: GovQualitySummary = {
  totalVisible: 3,
  byCategory: { DATA_QUALITY: 3 },
  byStatus: { OPEN: 3 },
  categoryStates: {
    DATA_QUALITY: { state: "FINDINGS", issueCount: 3, detail: "" },
    ASSET_OWNERSHIP: { state: "OK", issueCount: 0, detail: "" },
    ONTOLOGY_ISOLATION: { state: "NOT_RUN", issueCount: 0, detail: "no checker" },
    VECTOR_VERSION: { state: "ERROR", issueCount: 0, detail: "TimeoutError" },
  },
  categories: [
    { category: "DATA_QUALITY", title: "数据空值与重复", ruleCount: 2, ruleKeys: ["A"] },
    { category: "ASSET_OWNERSHIP", title: "资产责任缺失", ruleCount: 1, ruleKeys: ["B"] },
    { category: "ONTOLOGY_ISOLATION", title: "本体孤立与失效映射", ruleCount: 2, ruleKeys: ["C"] },
    { category: "VECTOR_VERSION", title: "向量版本错位", ruleCount: 1, ruleKeys: ["D"] },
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
    maintenancePath: "/ontology",
  },
];

const DETAIL_ISSUE: GovQualityIssue = {
  ...ISSUES[0],
  responsibleUser: "zhangmin",
  remediation: "在本体类卡片补责任部门与责任人",
  sourceRun: {
    executionId: "exec-b4-detail",
    runId: "run-b4-detail",
    appKey: "app-b4",
    versionNo: 2,
    sessionId: "s-b4",
  },
  lastRecheck: {
    outcome: "NOT_HIT",
    eventType: "RECHECK_CLOSED",
    batchNo: "GOV-9",
    actor: "admin",
    checkedAt: "2026-12-27T03:00:00Z",
  },
  feedbackLinks: [
    {
      caseId: 7,
      feedbackId: 3,
      executionId: "exec-b4-detail",
      state: "APPROVED",
      relation: "CONFIRMED",
      versionMatch: true,
    },
  ],
  backLink: {
    protocolVersion: "gov01-quality-link/v1",
    objectKey: "class:DEMO",
    versionKey: "v1",
    executionId: "exec-b4-detail",
    caseId: 7,
    issueId: 11,
    path: "/data-quality?tab=governanceQuality&objectKey=class%3ADEMO&versionKey=v1&caseId=7",
  },
};

function LocationProbe() {
  const location = useLocation();
  return (
    <div data-testid="location-probe">{`${location.pathname}${location.search}`}</div>
  );
}

function renderPanel(initialEntries: string[] = ["/data-quality?tab=governanceQuality"]) {
  return render(
    <App>
      <MemoryRouter initialEntries={initialEntries}>
        <GovernanceQualityPanel />
        <LocationProbe />
      </MemoryRouter>
    </App>,
  );
}

describe("GovernanceQualityPanel", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useAuthStore.setState({ user: ADMIN_USER });
    vi.mocked(api.getSummary).mockResolvedValue(SUMMARY);
    vi.mocked(api.listIssues).mockResolvedValue(ISSUES);
    vi.mocked(api.getTrend).mockResolvedValue({
      days: ["2026-12-23", "2026-12-24"],
      opened: [0, 3],
      closed: [0, 0],
    });
    vi.mocked(api.listScanBatches).mockResolvedValue([]);
    vi.mocked(api.runScan).mockResolvedValue({
      batchNo: "GOV-3",
      status: "COMPLETED",
      categoryStates: {},
      counts: {},
      created: 1,
      refreshed: 2,
      closed: 0,
      reopened: 0,
    });
    vi.mocked(api.acknowledgeIssue).mockResolvedValue(ISSUES[0]);
    vi.mocked(api.resolveIssue).mockResolvedValue(ISSUES[0]);
    vi.mocked(api.recheckIssue).mockResolvedValue({
      ...ISSUES[0],
      status: "CLOSED",
      closeEvidence: { recheck: "NOT_HIT" },
    });
    vi.mocked(api.listIssueEvents).mockResolvedValue([]);
    vi.mocked(api.getIssue).mockResolvedValue(DETAIL_ISSUE);
  });

  it("UI-02：页面说明默认收起；写入后果/权限提示默认可见，使用帮助展开原文", async () => {
    const user = userEvent.setup();
    renderPanel();
    await waitFor(() => expect(screen.getByTestId("govq-panel")).toBeTruthy());
    // 长篇流程默认收起
    expect(screen.queryByText("本页说明")).toBeNull();
    // 执行后果与可见范围提示留在页面
    expect(
      screen.getByText(/只写质量台账，不改业务数据/),
    ).toBeInTheDocument();

    await user.click(screen.getByTestId("ui02-quality-help-trigger"));
    const help = await screen.findByTestId("ui02-quality-help-content");
    expect(within(help).getByText("本页说明")).toBeInTheDocument();
    expect(
      within(help).getByText(/本页汇总数据、本体、知识三类质量检查的问题台账/),
    ).toBeInTheDocument();
  });

  it("未运行的类显示「—」而不是 0；真跑过且零问题的类显示 0", async () => {
    renderPanel();
    await waitFor(() => expect(screen.getByTestId("govq-panel")).toBeTruthy());

    const orphan = screen.getByTestId("govq-category-ONTOLOGY_ISOLATION");
    const vector = screen.getByTestId("govq-category-VECTOR_VERSION");
    const owner = screen.getByTestId("govq-category-ASSET_OWNERSHIP");
    const dataQuality = screen.getByTestId("govq-category-DATA_QUALITY");

    // ⚠️ 未运行 / 出错 ⇒ 「—」（不是 0）。
    expect(orphan.textContent).toContain("—");
    expect(vector.textContent).toContain("—");
    // 真跑了且零问题 ⇒ 0。
    expect(owner.textContent).toContain("0");
    // 跑了且有问题 ⇒ 3。
    expect(dataQuality.textContent).toContain("3");
    // 「未检查」/「检查出错」与「已检查 · 零问题」文案可分。
    expect(orphan.textContent).toContain("未检查");
    expect(vector.textContent).toContain("检查出错");
    expect(owner.textContent).toContain("零问题");
  });

  it("只展示可见口径的计数（不出现任何全量 / 隐藏计数）", async () => {
    renderPanel();
    await waitFor(() => expect(screen.getByTestId("govq-panel")).toBeTruthy());

    // 可见问题数 = 后端给的 totalVisible = 3。
    expect(screen.getByText("可见质量问题")).toBeTruthy();
    // 后端**只**给 totalVisible ⇒ 页面没有第二个总数可渲染。
    // 反假绿：断言页面**没有**「全部 / 隐藏 / 全库」这类口径的字样。
    expect(document.body.textContent).not.toMatch(/隐藏问题|全库问题|全部问题/);
  });

  it("admin 可以发起扫描；扫描后刷新台账", async () => {
    const user = userEvent.setup();
    renderPanel();
    await waitFor(() => expect(screen.getByTestId("govq-panel")).toBeTruthy());

    await user.click(screen.getByTestId("govq-scan"));
    await waitFor(() => expect(api.runScan).toHaveBeenCalledTimes(1));
    // 扫描后重新拉取汇总（逐类状态会变）。
    await waitFor(() =>
      expect(vi.mocked(api.getSummary).mock.calls.length).toBeGreaterThan(1),
    );
  });

  it("扫描开关关闭时给出友好提示（不是「请求失败 404」）", async () => {
    const user = userEvent.setup();
    vi.mocked(api.runScan).mockRejectedValue(
      Object.assign(new Error("quality scan is disabled"), { status: 404, code: "UNKNOWN" }),
    );
    renderPanel();
    await waitFor(() => expect(screen.getByTestId("govq-panel")).toBeTruthy());

    await user.click(screen.getByTestId("govq-scan"));
    // 友好提示文案（含开关名），**不是** axios 的 404 报错。
    await waitFor(() =>
      expect(screen.getByText(/扫描未开启/)).toBeTruthy(),
    );
    expect(screen.queryByText(/请求失败/)).toBeNull();
  });

  it("非 admin 看不到写动作（扫描 / 认领 / 整改 / 复检）", async () => {
    useAuthStore.setState({ user: NORMAL_USER });
    renderPanel();
    await waitFor(() => expect(screen.getByTestId("govq-panel")).toBeTruthy());

    expect(screen.queryByTestId("govq-scan")).toBeNull();
    expect(screen.queryByRole("button", { name: /认\s*领/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /整\s*改/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /复\s*检/ })).toBeNull();
    // 非 admin 也不拉批次列表（后端 403）。
    expect(api.listScanBatches).not.toHaveBeenCalled();
  });

  it("问题台账列出对象键与维护页入口；认领 / 整改 / 复检 调对应接口", async () => {
    const user = userEvent.setup();
    renderPanel();
    await waitFor(() => expect(screen.getByTestId("govq-panel")).toBeTruthy());

    expect(screen.getByText("class:DEMO")).toBeTruthy();
    expect(screen.getByTestId("govq-maintenance-11")).toBeTruthy();

    // ⚠️ **antd 会把两个汉字的按钮文案中间插一个空格**（"认领" ⇒ "认 领"）⇒
    // 精确文本匹配必然落空 ⇒ 用容忍空白的正则。
    await user.click(screen.getByRole("button", { name: /认\s*领/ }));
    await waitFor(() => expect(api.acknowledgeIssue).toHaveBeenCalledTimes(1));
    expect(vi.mocked(api.acknowledgeIssue).mock.calls[0][0]).toBe(11);

    await user.click(screen.getByRole("button", { name: /整\s*改/ }));
    await waitFor(() => expect(api.resolveIssue).toHaveBeenCalledTimes(1));
    expect(vi.mocked(api.resolveIssue).mock.calls[0][0]).toBe(11);

    await user.click(screen.getByRole("button", { name: /复\s*检/ }));
    await waitFor(() => expect(api.recheckIssue).toHaveBeenCalledTimes(1));
    expect(vi.mocked(api.recheckIssue).mock.calls[0][0]).toBe(11);
  });

  it("回链参数按 objectKey / versionKey 精确过滤，admin 才显示来源反馈案件", async () => {
    renderPanel([
      "/data-quality?tab=governanceQuality&objectKey=class:DEMO&versionKey=v1&caseId=7",
    ]);
    await waitFor(() => expect(screen.getByTestId("govq-panel")).toBeTruthy());

    await waitFor(() =>
      expect(api.listIssues).toHaveBeenCalledWith({
        limit: 200,
        objectKey: "class:DEMO",
        versionKey: "v1",
      }),
    );
    const banner = screen.getByTestId("govq-backlink-banner");
    expect(banner.textContent).toContain("class:DEMO");
    expect(banner.textContent).toContain("v1");
    expect(banner.textContent).toContain("来源反馈案件 #7");
    expect(screen.getByTestId("govq-backlink-open-feedback")).toBeTruthy();
  });

  it("普通用户打开回链参数：不显示反馈案件号与管理员链接", async () => {
    useAuthStore.setState({ user: NORMAL_USER });
    renderPanel([
      "/data-quality?tab=governanceQuality&objectKey=class:DEMO&versionKey=v1&caseId=7",
    ]);
    await waitFor(() => expect(screen.getByTestId("govq-panel")).toBeTruthy());

    const banner = screen.getByTestId("govq-backlink-banner");
    expect(banner.textContent).not.toContain("来源反馈案件");
    expect(screen.queryByTestId("govq-backlink-open-feedback")).toBeNull();
  });

  it("问题详情显示原运行、版本、责任人、原因、复检结果与 admin 回链", async () => {
    const user = userEvent.setup();
    renderPanel();
    await waitFor(() => expect(screen.getByTestId("govq-panel")).toBeTruthy());

    await user.click(screen.getByTestId("govq-detail-11"));
    await waitFor(() => expect(api.getIssue).toHaveBeenCalledWith(11));
    await waitFor(() => expect(screen.getByText("问题详情")).toBeTruthy());

    const body = document.body.textContent ?? "";
    expect(body).toContain("exec-b4-detail");
    expect(body).toContain("run-b4-detail");
    expect(body).toContain("v1");
    expect(body).toContain("zhangmin");
    expect(body).toContain("在本体类卡片补责任部门与责任人");
    expect(body).toContain("复检通过（未再命中）");
    expect(body).toContain("反馈案件 #7");
    // admin 能看到反馈回链与详情里的管理员操作。
    expect(screen.getByTestId("govq-detail-feedback-7")).toBeTruthy();
    expect(screen.getByTestId("govq-detail-recheck")).toBeTruthy();
  });

  it("详情 404 只给通用错误文案，不泄露标题、版本或链接", async () => {
    useAuthStore.setState({ user: NORMAL_USER });
    vi.mocked(api.getIssue).mockRejectedValueOnce(
      Object.assign(new Error("not found"), { status: 404 }),
    );
    renderPanel(["/data-quality?tab=governanceQuality&issueId=99"]);
    await waitFor(() => expect(screen.getByTestId("govq-panel")).toBeTruthy());

    await waitFor(() =>
      expect(screen.getByTestId("govq-detail-error")).toBeTruthy(),
    );
    const errorText = screen.getByTestId("govq-detail-error").textContent ?? "";
    expect(errorText).toContain("无法查看该问题");
    expect(document.body.textContent).not.toContain("详情里的隐藏对象");
    expect(document.body.textContent).not.toContain("zhangmin");
    expect(screen.queryByTestId("govq-detail-recheck")).toBeNull();
    expect(screen.queryByTestId("govq-detail-feedback-7")).toBeNull();
  });

  it("普通用户打开详情也看不到管理员专属操作", async () => {
    useAuthStore.setState({ user: NORMAL_USER });
    const user = userEvent.setup();
    renderPanel();
    await waitFor(() => expect(screen.getByTestId("govq-panel")).toBeTruthy());

    await user.click(screen.getByTestId("govq-detail-11"));
    await waitFor(() => expect(api.getIssue).toHaveBeenCalledWith(11));
    await waitFor(() => expect(screen.getByText("问题详情")).toBeTruthy());
    expect(screen.queryByTestId("govq-detail-recheck")).toBeNull();
    expect(screen.queryByTestId("govq-detail-acknowledge")).toBeNull();
    expect(screen.queryByTestId("govq-detail-open-run")).toBeNull();
    expect(screen.queryByTestId("govq-detail-feedback-7")).toBeNull();
  });

  it("POSSIBLE 与未过 versionMatch 的关联不展示为已确认（中文可区分）", async () => {
    const user = userEvent.setup();
    vi.mocked(api.getIssue).mockResolvedValue({
      ...DETAIL_ISSUE,
      feedbackLinks: [
        {
          caseId: 7,
          feedbackId: 3,
          executionId: "exec-b4-detail",
          state: "APPROVED",
          relation: "CONFIRMED",
          versionMatch: true,
        },
        {
          caseId: 8,
          feedbackId: 4,
          executionId: "exec-b4-detail",
          state: "APPROVED",
          relation: "CONFIRMED",
          versionMatch: false,
        },
        {
          caseId: 9,
          feedbackId: 5,
          executionId: "exec-b4-detail",
          state: "OPEN",
          relation: "POSSIBLE",
          versionMatch: true,
        },
        {
          caseId: 10,
          feedbackId: 6,
          executionId: "exec-b4-detail",
          state: "OPEN",
          relation: "POSSIBLE",
          versionMatch: false,
        },
      ],
    });
    renderPanel();
    await waitFor(() => expect(screen.getByTestId("govq-panel")).toBeTruthy());
    await user.click(screen.getByTestId("govq-detail-11"));
    await waitFor(() => expect(screen.getByTestId("govq-detail-feedback-10")).toBeTruthy());

    expect(screen.getByTestId("govq-detail-relation-7").textContent).toBe(
      "经确认的整改关联",
    );
    expect(screen.getByTestId("govq-detail-relation-8").textContent).toContain(
      "不视为已确认",
    );
    expect(screen.getByTestId("govq-detail-relation-8").textContent).not.toBe(
      "经确认的整改关联",
    );
    expect(screen.getByTestId("govq-detail-relation-9").textContent).toBe(
      "可能相关（未经确认）",
    );
    expect(screen.getByTestId("govq-detail-relation-10").textContent).toContain(
      "未经确认",
    );
    // 状态 / 版本都是中文可区分，不暴露裸枚举。
    expect(screen.getByTestId("govq-detail-version-match-7").textContent).toBe("版本一致");
    expect(screen.getByTestId("govq-detail-version-match-8").textContent).toBe("版本不一致");
    const text = document.body.textContent ?? "";
    expect(text).not.toMatch(/CONFIRMED|POSSIBLE/);
    expect(text).toContain("已批准");
  });

  it("问题详情去反馈页带 caseId（返回原反馈并自动打开对应追踪）", async () => {
    const user = userEvent.setup();
    renderPanel([
      "/data-quality?tab=governanceQuality&objectKey=class:DEMO&versionKey=v1&caseId=7&issueId=11",
    ]);
    await waitFor(() => expect(api.getIssue).toHaveBeenCalledWith(11));
    await user.click(screen.getByTestId("govq-detail-open-feedback-7"));
    await waitFor(() =>
      expect(screen.getByTestId("location-probe").textContent).toBe(
        "/retrieval-evals?caseId=7",
      ),
    );

  });

  it("回链横幅去反馈页带 caseId（不是裸 /retrieval-evals）", async () => {
    const user = userEvent.setup();
    renderPanel([
      "/data-quality?tab=governanceQuality&objectKey=class:DEMO&versionKey=v1&caseId=7",
    ]);
    await waitFor(() => expect(screen.getByTestId("govq-backlink-open-feedback")).toBeTruthy());
    await user.click(screen.getByTestId("govq-backlink-open-feedback"));
    await waitFor(() =>
      expect(screen.getByTestId("location-probe").textContent).toBe(
        "/retrieval-evals?caseId=7",
      ),
    );
  });

  it("拒绝非法回链参数 / 伪造对象 / 未知查询串，并给清除定位的安全退路", async () => {
    const user = userEvent.setup();
    renderPanel([
      "/data-quality?tab=governanceQuality&objectKey=javascript:alert(1)&evil=1",
    ]);
    await waitFor(() => expect(screen.getByTestId("govq-panel")).toBeTruthy());
    expect(screen.getByTestId("govq-backlink-invalid")).toBeTruthy();
    expect(screen.queryByTestId("govq-backlink-banner")).toBeNull();
    expect(screen.queryByTestId("govq-backlink-open-feedback")).toBeNull();
    await waitFor(() => expect(api.listIssues).toHaveBeenCalledWith({ limit: 200 }));
    for (const call of vi.mocked(api.listIssues).mock.calls) {
      expect(call[0]?.objectKey).toBeUndefined();
      expect(call[0]?.versionKey).toBeUndefined();
    }
    await user.click(screen.getByTestId("govq-backlink-clear"));
    await waitFor(() =>
      expect(screen.getByTestId("location-probe").textContent).toBe(
        QUALITY_FALLBACK_PATH,
      ),
    );
  });

  it("伪造 issueId / caseId 不触发详情请求也不显示案件号", async () => {
    renderPanel([
      "/data-quality?tab=governanceQuality&issueId=999abc&caseId=abc",
    ]);
    await waitFor(() => expect(screen.getByTestId("govq-panel")).toBeTruthy());
    expect(screen.getByTestId("govq-backlink-invalid")).toBeTruthy();
    expect(api.getIssue).not.toHaveBeenCalled();
    expect(document.body.textContent).not.toContain("来源反馈案件");
  });

  it("切换回链记录时不以迟到响应覆盖新记录（无旧详情）", async () => {
    const user = userEvent.setup();
    let resolveOld: (value: GovQualityIssue) => void = () => undefined;
    vi.mocked(api.getIssue)
      .mockImplementationOnce(
        () =>
          new Promise<GovQualityIssue>((resolve) => {
            resolveOld = resolve;
          }),
      )
      .mockResolvedValueOnce({
        ...DETAIL_ISSUE,
        id: 12,
        objectKey: "class:OTHER",
        title: "新详情标题",
      });
    function SwitchHarness() {
      const navigate = useNavigate();
      return (
        <>
          <button
            type="button"
            data-testid="go-to-issue-12"
            onClick={() =>
              navigate("/data-quality?tab=governanceQuality&issueId=12")
            }
          >
            go
          </button>
          <GovernanceQualityPanel />
          <LocationProbe />
        </>
      );
    }
    render(
      <App>
        <MemoryRouter
          initialEntries={["/data-quality?tab=governanceQuality&issueId=11"]}
        >
          <SwitchHarness />
        </MemoryRouter>
      </App>,
    );
    await waitFor(() => expect(api.getIssue).toHaveBeenCalledWith(11));
    await user.click(screen.getByTestId("go-to-issue-12"));
    await waitFor(() => expect(api.getIssue).toHaveBeenCalledWith(12));
    await waitFor(() => expect(screen.getByText("新详情标题")).toBeTruthy());

    resolveOld({
      ...DETAIL_ISSUE,
      id: 11,
      title: "旧详情标题",
    });
    await waitFor(() => expect(screen.getByText("新详情标题")).toBeTruthy());
    expect(screen.queryByText("旧详情标题")).toBeNull();
  });

  it("撤权（403）后清空列表 / 汇总 / 详情旧证据", async () => {
    const user = userEvent.setup();
    renderPanel();
    await waitFor(() => expect(screen.getByText("class:DEMO")).toBeTruthy());
    const forbidden = Object.assign(new Error("forbidden"), { status: 403 });
    vi.mocked(api.getSummary).mockRejectedValue(forbidden);
    vi.mocked(api.listIssues).mockRejectedValue(forbidden);
    vi.mocked(api.getTrend).mockRejectedValue(forbidden);
    await user.click(screen.getAllByRole("button", { name: /刷\s*新/ })[0]);
    await waitFor(() => expect(screen.getByText("质量联查数据加载失败，请重试。")).toBeTruthy());
    expect(screen.queryByText("class:DEMO")).toBeNull();
    expect(screen.queryByTestId("govq-detail-11")).toBeNull();
  });

  it("详情 403 给出中文可操作提示并可重试；纯键盘可打开详情", async () => {
    const user = userEvent.setup();
    vi.mocked(api.getIssue).mockRejectedValueOnce(
      Object.assign(new Error("forbidden"), { status: 403 }),
    );
    renderPanel();
    await waitFor(() => expect(screen.getByTestId("govq-panel")).toBeTruthy());
    const detailButton = screen.getByTestId("govq-detail-11");
    detailButton.focus();
    await user.keyboard("{Enter}");
    await waitFor(() => expect(api.getIssue).toHaveBeenCalledWith(11));
    await waitFor(() => expect(screen.getByTestId("govq-detail-error")).toBeTruthy());
    expect(screen.getByTestId("govq-detail-error").textContent).toContain("无权查看");
    // 失败重试：点重试后重新拉取成功。
    vi.mocked(api.getIssue).mockResolvedValueOnce(DETAIL_ISSUE);
    await user.click(screen.getByTestId("govq-detail-retry"));
    await waitFor(() => expect(screen.getByText("问题详情")).toBeTruthy());
    await waitFor(() => expect(screen.getByText("反馈案件 #7")).toBeTruthy());
  });

  it("空数据：空态可读（不等于未运行）", async () => {
    vi.mocked(api.listIssues).mockResolvedValueOnce([]);
    renderPanel();
    await waitFor(() => expect(screen.getByTestId("govq-panel")).toBeTruthy());
    expect(screen.getByText("当前可见范围内没有问题。")).toBeTruthy();
  });

  it("长文本：长标题完整渲染不崩", async () => {
    const longTitle = "超长问题标题".repeat(30);
    vi.mocked(api.getIssue).mockResolvedValueOnce({
      ...DETAIL_ISSUE,
      title: longTitle,
    });
    renderPanel();
    await waitFor(() => expect(screen.getByTestId("govq-panel")).toBeTruthy());
    const user = userEvent.setup();
    await user.click(screen.getByTestId("govq-detail-11"));
    await waitFor(() => expect(screen.getByText(longTitle)).toBeTruthy());
  });
});

describe("governanceQualityLink 安全校验", () => {
  const VALID_PATH =
    "/data-quality?tab=governanceQuality&objectKey=answer%3Aexec-1&versionKey=exec%3Aexec-1&executionId=exec-1&caseId=7&issueId=11";

  it("合法契约回链规范化后保留全部允许参数", () => {
    const safe = buildSafeQualityLink(VALID_PATH);
    expect(safe).toBeTruthy();
    const params = new URLSearchParams((safe as string).split("?")[1]);
    expect(params.get("tab")).toBe("governanceQuality");
    expect(params.get("objectKey")).toBe("answer:exec-1");
    expect(params.get("versionKey")).toBe("exec:exec-1");
    expect(params.get("executionId")).toBe("exec-1");
    expect(params.get("caseId")).toBe("7");
    expect(params.get("issueId")).toBe("11");
    // 含 # 的对象键也允许（answer:<pageId>#<claimId>）。
    expect(
      buildSafeQualityLink(
        "/data-quality?tab=governanceQuality&objectKey=answer%3Apage1%23claim2",
      ),
    ).toContain("objectKey=answer%3Apage1%23claim2");
  });

  it("拒绝外域 / 协议相对 / 其它协议 / 编码绕过 / 未知与重复参数 / 伪造对象键", () => {
    const badPaths = [
      "https://evil.com/data-quality?tab=governanceQuality&objectKey=class:DEMO",
      "//evil.com/data-quality?tab=governanceQuality&objectKey=class:DEMO",
      "/\\evil.com/data-quality?tab=governanceQuality&objectKey=class:DEMO",
      "javascript:alert(1)",
      "/data-quality?tab=governanceQuality&objectKey=class:DEMO#frag",
      "/data-quality%3Ftab=governanceQuality&objectKey=class:DEMO",
      "/data-quality/../data-quality?tab=governanceQuality&objectKey=class:DEMO",
      "/data-quality?tab=governanceQuality&objectKey=class:DEMO&next=https://evil.com",
      "/data-quality?tab=governanceQuality&objectKey=class:DEMO&objectKey=answer:x",
      "/data-quality?tab=governanceQuality&objectKey=evil%3Afoo",
      "/data-quality?tab=governanceQuality&objectKey=class%3ADEMO%2F%2F..",
      "/data-quality?tab=other&objectKey=class:DEMO",
      "/data-quality?tab=governanceQuality&caseId=abc",
      "/data-quality?tab=governanceQuality&issueId=0",
      "",
      null,
      undefined,
    ];
    for (const bad of badPaths) {
      expect(buildSafeQualityLink(bad)).toBeNull();
    }
  });

  it("无授权回链不推测 URL；附 issueId 仍仅用已授权回链参数", () => {
    expect(buildIssueDetailLink(null, 42)).toBeNull();
    expect(
      buildIssueDetailLink(
        {
          protocolVersion: "gov01-quality-link/v1",
          objectKey: "answer:exec-1",
          versionKey: "exec:exec-1",
          executionId: "exec-1",
          caseId: 7,
          issueId: null,
          path: "https://evil.com/x",
        },
        42,
      ),
    ).toBeNull();
    const link = buildIssueDetailLink(
      {
        protocolVersion: "gov01-quality-link/v1",
        objectKey: "answer:exec-1",
        versionKey: "exec:exec-1",
        executionId: "exec-1",
        caseId: 7,
        issueId: null,
        path: VALID_PATH,
      },
      42,
    );
    expect(link).toBeTruthy();
    const params = new URLSearchParams((link as string).split("?")[1]);
    expect(params.get("issueId")).toBe("42");
    expect(params.get("objectKey")).toBe("answer:exec-1");
  });

  it("反馈返回路径只接受正整数 caseId；caseId 深链解析同口径", () => {
    expect(buildFeedbackReturnPath(7)).toBe("/retrieval-evals?caseId=7");
    expect(buildFeedbackReturnPath("7")).toBe("/retrieval-evals?caseId=7");
    for (const bad of [null, undefined, "", 0, -1, "abc", "7;evil"]) {
      expect(buildFeedbackReturnPath(bad as never)).toBeNull();
    }
    expect(parseCaseIdParam("11")).toBe(11);
    expect(parseCaseIdParam("abc")).toBeNull();
    expect(parseCaseIdParam("0")).toBeNull();
    expect(parseCaseIdParam(null)).toBeNull();
  });

  it("质量页 query 清洗：白名单外键 / 非法值整组作废", () => {
    const ok = sanitizeQualityBackLinkParams(
      new URLSearchParams(
        "tab=governanceQuality&objectKey=class:DEMO&versionKey=v1&caseId=7&issueId=11",
      ),
    );
    expect(ok).toEqual({
      objectKey: "class:DEMO",
      versionKey: "v1",
      caseId: "7",
      issueId: 11,
      rejected: false,
    });
    expect(sanitizeQualityBackLinkParams(new URLSearchParams("tab=governanceQuality"))).toEqual({
      rejected: false,
    });
    expect(
      sanitizeQualityBackLinkParams(
        new URLSearchParams("tab=governanceQuality&objectKey=class:DEMO&evil=1"),
      ).rejected,
    ).toBe(true);
    expect(
      sanitizeQualityBackLinkParams(
        new URLSearchParams("tab=governanceQuality&objectKey=evil:foo"),
      ).rejected,
    ).toBe(true);
    expect(
      sanitizeQualityBackLinkParams(new URLSearchParams("tab=governanceQuality&caseId=abc"))
        .rejected,
    ).toBe(true);
  });

  it("只有 CONFIRMED 且 versionMatch=true 才算已确认关联", () => {
    expect(isConfirmedFeedbackLink({ relation: "CONFIRMED", versionMatch: true })).toBe(true);
    expect(isConfirmedFeedbackLink({ relation: "CONFIRMED", versionMatch: false })).toBe(false);
    expect(isConfirmedFeedbackLink({ relation: "POSSIBLE", versionMatch: true })).toBe(false);
    expect(isConfirmedFeedbackLink({ relation: "POSSIBLE", versionMatch: false })).toBe(false);
    expect(isConfirmedFeedbackLink({})).toBe(false);
  });
});
