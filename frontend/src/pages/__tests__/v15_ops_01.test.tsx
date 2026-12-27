import { describe, it, expect, vi, beforeEach } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import { MemoryRouter, useLocation } from "react-router-dom";
import OpsMetricsPanel from "../../components/ops/OpsMetricsPanel";
import OpsFeedbackPanel from "../../components/ops/OpsFeedbackPanel";
import {
  fetchOpsMetricExecutions,
  fetchOpsMetricsExport,
  fetchOpsMetricsSummary,
} from "../../api/opsMetrics";
import {
  fetchOpsFeedbackCases,
  fetchOpsFeedbackTrace,
  fetchOpsOfficialSamples,
} from "../../api/opsFeedback";
import { QUALITY_FALLBACK_PATH } from "../../utils/governanceQualityLink";

// =============================================================================
// OPS-01 · V1.5.1 D 线 —— AI 运营、评测与反馈（前端组件级）
// =============================================================================
//
// ⚠️ **真浏览器未执行**（本环境无浏览器）⇒ 本文件是组件级渲染证据；
// 真实浏览器复跑命令见归档 `verification.md` §「未执行项」。
//
// 覆盖：
// - **零分母显示「无数据」而不是 0**（比率型指标 value=null ⇒ 显示「—」）；
// - 运营视图默认脱敏：明细里不出现任何正文；
// - 反馈闭环面板展示「唯一题数」与待处理案件数（未批准样本不进正式分母）；
// - 加载失败 ⇒ 显式提示，不静默沿用旧值；
// - API 模块整体 mock ⇒ 本文件只证明**渲染规则**；API 层真实现由
//   `src/api/__tests__/opsMetrics.test.ts` 覆盖（真实现 + mock httpClient）。

vi.mock("../../api/opsMetrics", () => ({
  fetchOpsMetricsSummary: vi.fn(),
  fetchOpsMetricExecutions: vi.fn(),
  fetchOpsMetricDictionary: vi.fn(),
  fetchOpsMetricsExport: vi.fn(),
}));

vi.mock("../../api/opsFeedback", () => ({
  fetchOpsFeedbackCases: vi.fn(),
  fetchOpsOfficialSamples: vi.fn(),
  fetchOpsFeedbackCase: vi.fn(),
  fetchOpsFeedbackTrace: vi.fn(),
  fetchOpsReplayComparison: vi.fn(),
  ingestOpsFeedback: vi.fn(),
  attributeOpsFeedbackCase: vi.fn(),
  arbitrateOpsFeedbackCase: vi.fn(),
  approveOpsFeedbackCase: vi.fn(),
  replayOpsFeedbackCase: vi.fn(),
  closeOpsFeedbackCase: vi.fn(),
}));

const summaryMock = fetchOpsMetricsSummary as unknown as ReturnType<typeof vi.fn>;
const executionsMock = fetchOpsMetricExecutions as unknown as ReturnType<typeof vi.fn>;
const exportMock = fetchOpsMetricsExport as unknown as ReturnType<typeof vi.fn>;
const casesMock = fetchOpsFeedbackCases as unknown as ReturnType<typeof vi.fn>;
const officialMock = fetchOpsOfficialSamples as unknown as ReturnType<typeof vi.fn>;
const traceMock = fetchOpsFeedbackTrace as unknown as ReturnType<typeof vi.fn>;

function LocationProbe() {
  const location = useLocation();
  return <div data-testid="location-probe">{`${location.pathname}${location.search}`}</div>;
}

function wrap(node: React.ReactNode, initialEntries: string[] = ["/"]) {
  return render(
    <ConfigProvider locale={zhCN}>
      <MemoryRouter initialEntries={initialEntries}>
        {node}
        <LocationProbe />
      </MemoryRouter>
    </ConfigProvider>,
  );
}

const TRACE_BACK_LINK_PATH =
  "/data-quality?tab=governanceQuality&objectKey=answer%3Aexec-1&versionKey=exec%3Aexec-1&executionId=exec-1&caseId=11";

const TRACE_BASE = {
  protocolVersion: "ops01-feedback-trace/v1",
  caseId: 11,
  state: "APPROVED",
  identifiers: {
    sampleKey: "sample-1",
    questionKey: "sample-1",
    feedbackId: 5,
    executionId: "exec-1",
    sessionId: "s1",
    runId: "run-1",
    answerObjectKey: "answer:exec-1",
    replayExecutionId: "exec-2",
  },
  attribution: {
    attribution: "SQL_MAPPING",
    ownerPackage: "B-语义线",
    firstFailureNote: "首个失败",
  },
  degradation: { known: true, degraded: false, reasons: [] },
  linkedIssues: [
    {
      id: 42,
      ruleKey: "ANSWER_EVIDENCE_MISSING",
      status: "OPEN",
      title: "回答结论缺少证据绑定",
      versionKey: "v1",
      owner: "IT",
      relation: "CONFIRMED",
      versionMatch: true,
      matchedBy: ["evidence.executionId"],
    },
  ],
  navigation: {
    feedbackPath: "/retrieval-evals",
    qualityPath: "/data-quality?tab=governanceQuality",
    originalExecutionId: "exec-1",
    backLink: {
      protocolVersion: "gov01-quality-link/v1",
      objectKey: "answer:exec-1",
      versionKey: "exec:exec-1",
      executionId: "exec-1",
      caseId: 11,
      issueId: null,
      path: TRACE_BACK_LINK_PATH,
    },
  },
};

function makeTrace(overrides: Record<string, unknown> = {}) {
  return {
    ...TRACE_BASE,
    ...overrides,
    identifiers: {
      ...TRACE_BASE.identifiers,
      ...((overrides.identifiers as Record<string, unknown> | undefined) ?? {}),
    },
    navigation: {
      ...TRACE_BASE.navigation,
      ...((overrides.navigation as Record<string, unknown> | undefined) ?? {}),
    },
  };
}

function makeCase(id: number, sampleKey: string, executionId: string) {
  return {
    id,
    sampleKey,
    executionId,
    sessionId: "s1",
    feedbackId: 5,
    rating: "down",
    reasonCode: "WRONG_METRIC",
    state: "APPROVED",
    attribution: "SQL_MAPPING",
    attributionNote: null,
    arbitration: "UPHELD",
    arbitrationNote: null,
    ownerPackage: "B-语义线",
    firstFailureNote: "首个失败",
    replayOfCaseId: null,
    replayExecutionId: null,
    approvedAt: "2026-12-24T08:00:00Z",
    closedAt: null,
    actor: "ops-admin",
    createdAt: "2026-12-24T07:00:00Z",
    updatedAt: "2026-12-24T08:00:00Z",
  };
}

function metric(
  key: string,
  value: number | null,
  state: "OK" | "NO_DATA",
  unit: string | null = null,
) {
  return {
    key,
    label: key,
    numerator: null,
    denominator: null,
    value,
    unit,
    state,
  };
}

function summaryWith(metrics: ReturnType<typeof metric>[]) {
  return {
    dimension: "none",
    generatedAt: "2026-12-24T08:00:00Z",
    state: "OK" as const,
    reason: null,
    executionCount: 3,
    groups: [
      {
        dimension: "none",
        dimensionValue: null,
        executionCount: 3,
        metrics,
      },
    ],
    metricDictionary: [],
  };
}

const HEADLINE_METRICS = [
  metric("questionCount", 3, "OK"),
  metric("activeUsers", 2, "OK"),
  metric("noAnswerCount", 1, "OK"),
  metric("cancelledCount", 0, "OK"),
  metric("retrievalHitRate", null, "NO_DATA"),
  metric("sqlSuccessRate", null, "NO_DATA"),
  metric("responseTimeP95Ms", null, "NO_DATA"),
  metric("totalTokens", 900, "OK"),
  metric("totalCost", 0.03, "OK", "USD"),
];

describe("OPS-01 运营指标面板", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    summaryMock.mockResolvedValue(summaryWith(HEADLINE_METRICS));
    executionsMock.mockResolvedValue({
      generatedAt: "2026-12-24T08:00:00Z",
      state: "OK",
      reason: null,
      total: 1,
      offset: 0,
      limit: 50,
      rows: [
        {
          executionId: "exec-1",
          sessionId: "s1",
          userId: "u1",
          occurredAt: "2026-12-24T08:00:00Z",
          classification: "CANCELLED",
          latencyMs: 120,
          hasSql: false,
          hasCitations: false,
          routingLayer: "L2",
          semanticReleaseId: 7,
          applicationId: null,
          appKey: null,
          versionNo: null,
          runStatus: null,
          errorCode: null,
          modelCallCount: 3,
          primaryModel: "m-1",
          totalTokens: 900,
          totalCost: "0.030000",
        },
      ],
    });
  });

  it("零分母的比率显示「无数据」而不是 0", async () => {
    wrap(<OpsMetricsPanel />);
    await waitFor(() => {
      expect(screen.getByText("检索命中率")).toBeTruthy();
    });
    // 比率 value=null ⇒ 显示占位符「—」，绝不显示 0。
    const placeholders = screen.getAllByText("—");
    expect(placeholders.length).toBeGreaterThanOrEqual(1);
    expect(screen.queryByText("0%")).toBeNull();
  });

  it("展示分类标签与脱敏明细", async () => {
    wrap(<OpsMetricsPanel />);
    await waitFor(() => {
      expect(screen.getByText("exec-1")).toBeTruthy();
    });
    // 「取消」既是指标名也是分类名 ⇒ 用 getAllByText（多处命中是预期）。
    expect(screen.getAllByText("取消").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("m-1")).toBeTruthy();
  });

  it("范围内没有执行时显示空态", async () => {
    summaryMock.mockResolvedValue({
      ...summaryWith(HEADLINE_METRICS),
      state: "NO_DATA",
      reason: "NO_EXECUTION_IN_SCOPE",
      executionCount: 0,
    });
    wrap(<OpsMetricsPanel />);
    await waitFor(() => {
      expect(screen.getByText("无数据（范围内没有执行）")).toBeTruthy();
    });
  });

  it("加载失败时显式提示", async () => {
    summaryMock.mockRejectedValue(new Error("boom"));
    wrap(<OpsMetricsPanel />);
    await waitFor(() => {
      expect(screen.getByText("运营指标加载失败")).toBeTruthy();
    });
  });

  it("撤权 403：清空旧指标与明细并收起导出入口", async () => {
    wrap(<OpsMetricsPanel />);
    await waitFor(() => expect(screen.getByText("exec-1")).toBeTruthy());
    expect(screen.getByRole("button", { name: /导\s*出/ })).toBeTruthy();
    summaryMock.mockRejectedValueOnce(
      Object.assign(new Error("forbidden"), { status: 403 }),
    );
    fireEvent.click(screen.getByRole("button", { name: /刷\s*新/ }));
    await waitFor(() => expect(screen.getByText(/无权查看运营指标/)).toBeTruthy());
    expect(screen.queryByText("exec-1")).toBeNull();
    expect(screen.queryByRole("button", { name: /导\s*出/ })).toBeNull();
  });

  it("导出取件时 403 撤权：清空旧明细并收起导出入口", async () => {
    exportMock.mockRejectedValueOnce(
      Object.assign(new Error("forbidden"), { status: 403 }),
    );
    wrap(<OpsMetricsPanel />);
    await waitFor(() => expect(screen.getByText("exec-1")).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: /导\s*出/ }));
    await waitFor(() => expect(screen.getByText(/无权导出/)).toBeTruthy());
    expect(screen.queryByText("exec-1")).toBeNull();
    expect(screen.queryByRole("button", { name: /导\s*出/ })).toBeNull();
  });
});

describe("OPS-01 反馈闭环面板", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    officialMock.mockResolvedValue({
      approvedCaseCount: 2,
      officialSampleCount: 1,
      pendingCaseCount: 3,
    });
    casesMock.mockResolvedValue({
      total: 1,
      offset: 0,
      limit: 50,
      rows: [
        {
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
          ownerPackage: "B-语义线",
          firstFailureNote: "首个失败",
          replayOfCaseId: null,
          replayExecutionId: "exec-2",
          approvedAt: "2026-12-24T08:00:00Z",
          closedAt: null,
          actor: "ops-admin",
          createdAt: "2026-12-24T07:00:00Z",
          updatedAt: "2026-12-24T08:00:00Z",
        },
      ],
    });
  });

  it("展示唯一题数（正式分母）与待处理案件数", async () => {
    wrap(<OpsFeedbackPanel />);
    await waitFor(() => {
      expect(screen.getByText("唯一题数（正式分母）")).toBeTruthy();
    });
    expect(screen.getByText("待处理案件")).toBeTruthy();
    // 案件列表展示题目键与状态。
    expect(screen.getByText("sample-1")).toBeTruthy();
    expect(screen.getByText("已批准")).toBeTruthy();
  });

  it("加载失败时显式提示，并可点重试恢复", async () => {
    officialMock.mockRejectedValueOnce(new Error("boom"));
    casesMock.mockRejectedValueOnce(new Error("boom"));
    wrap(<OpsFeedbackPanel />);
    await waitFor(() => {
      expect(screen.getByText("反馈闭环加载失败")).toBeTruthy();
    });
    officialMock.mockResolvedValue({
      approvedCaseCount: 2,
      officialSampleCount: 1,
      pendingCaseCount: 3,
    });
    fireEvent.click(screen.getByTestId("ops-feedback-retry"));
    await waitFor(() => expect(screen.getByText("sample-1")).toBeTruthy());
  });

  it("追溯弹窗展示反馈到问题再到原题标识与受权回链（站内导航）", async () => {
    traceMock.mockResolvedValue(makeTrace());
    wrap(<OpsFeedbackPanel />);
    await waitFor(() => {
      expect(screen.getByText("sample-1")).toBeTruthy();
    });
    fireEvent.click(screen.getByTestId("ops-feedback-trace-11"));
    await waitFor(() => {
      expect(traceMock).toHaveBeenCalledWith(11);
      expect(screen.getByText("answer:exec-1")).toBeTruthy();
      expect(screen.getByText(/#42/)).toBeTruthy();
    });
    // 关联强度与问题状态中文显示（不出现裸枚举）。
    expect(screen.getByTestId("ops-trace-relation-42").textContent).toBe(
      "经确认的整改关联",
    );
    expect(screen.getByTestId("ops-trace-issue-42").textContent).toContain("状态：待处理");
    // 授权 backLink 的契约参数被完整保留；每条关联问题额外带 issueId（仍仅契约参数）。
    const qualityLink = screen.getByTestId("ops-trace-quality-link");
    expect(qualityLink.getAttribute("href")).toBe(TRACE_BACK_LINK_PATH);
    const issueLink = screen.getByTestId("ops-trace-open-issue-42");
    const issueParams = new URLSearchParams(
      (issueLink.getAttribute("href") ?? "").split("?")[1],
    );
    expect(issueParams.get("issueId")).toBe("42");
    expect(issueParams.get("objectKey")).toBe("answer:exec-1");
    expect(issueParams.get("caseId")).toBe("11");
    // 键盘可聚焦。
    (issueLink as HTMLElement).focus();
    expect(document.activeElement).toBe(issueLink);
    // 站内导航生效（URL 精确等于回链路径）。
    fireEvent.click(qualityLink);
    await waitFor(() =>
      expect(screen.getByTestId("location-probe").textContent).toBe(
        TRACE_BACK_LINK_PATH,
      ),
    );
    const backLink = screen.getByTestId("ops-trace-feedback-link");
    expect(backLink.getAttribute("href")).toBe("/retrieval-evals");
  });

  it("POSSIBLE 与未过 versionMatch 的关联不展示为已确认", async () => {
    traceMock.mockResolvedValue(
      makeTrace({
        caseId: 11,
        linkedIssues: [
          {
            id: 42,
            ruleKey: "R1",
            status: "OPEN",
            title: "确认",
            versionKey: "exec:exec-1",
            owner: "IT",
            relation: "CONFIRMED",
            versionMatch: true,
            matchedBy: ["evidence.executionId"],
          },
          {
            id: 43,
            ruleKey: "R2",
            status: "CLOSED",
            title: "确认但版本不一致",
            versionKey: "exec:other",
            owner: "IT",
            relation: "CONFIRMED",
            versionMatch: false,
            matchedBy: ["evidence.executionId"],
          },
          {
            id: 44,
            ruleKey: "R3",
            status: "IN_PROGRESS",
            title: "可能相关",
            versionKey: "exec:exec-1",
            owner: "IT",
            relation: "POSSIBLE",
            versionMatch: true,
            matchedBy: ["objectKey"],
          },
          {
            id: 45,
            ruleKey: "R4",
            status: "RESOLVED",
            title: "可能相关且版本不一致",
            versionKey: "exec:other",
            owner: "IT",
            relation: "POSSIBLE",
            versionMatch: false,
            matchedBy: ["objectKey"],
          },
        ],
      }),
    );
    wrap(<OpsFeedbackPanel />);
    await waitFor(() => expect(screen.getByText("sample-1")).toBeTruthy());
    fireEvent.click(screen.getByTestId("ops-feedback-trace-11"));
    await waitFor(() => expect(screen.getByTestId("ops-trace-relation-45")).toBeTruthy());

    expect(screen.getByTestId("ops-trace-relation-42").textContent).toBe("经确认的整改关联");
    expect(screen.getByTestId("ops-trace-relation-43").textContent).toContain("不视为已确认");
    expect(screen.getByTestId("ops-trace-relation-43").textContent).not.toBe("经确认的整改关联");
    expect(screen.getByTestId("ops-trace-relation-44").textContent).toBe(
      "可能相关（未经确认）",
    );
    expect(screen.getByTestId("ops-trace-relation-45").textContent).toContain("未经确认");
    expect(screen.getByTestId("ops-trace-version-match-43").textContent).toBe("版本不一致");
    expect(screen.getByTestId("ops-trace-version-match-44").textContent).toBe("版本一致");
    // 问题状态中文（不显示裸枚举）。
    expect(screen.getByTestId("ops-trace-issue-43").textContent).toContain("已关闭");
    expect(screen.getByTestId("ops-trace-issue-44").textContent).toContain("整改中");
    expect(screen.getByTestId("ops-trace-issue-45").textContent).toContain("已整改待复检");
    const text = document.body.textContent ?? "";
    expect(text).not.toMatch(/CONFIRMED|POSSIBLE/);
  });

  it("缺授权回链 / 外域与编码绕过回链均不导航，只给静态安全退路", async () => {
    const badPaths = [
      undefined,
      "https://evil.com/data-quality?tab=governanceQuality&objectKey=class:DEMO",
      "//evil.com/data-quality?tab=governanceQuality&objectKey=class:DEMO",
      "/data-quality%3Ftab=governanceQuality&objectKey=class:DEMO",
      "/data-quality?tab=governanceQuality&objectKey=class:DEMO&next=https://evil.com",
      "/data-quality?tab=governanceQuality&objectKey=evil:foo",
    ];
    for (const badPath of badPaths) {
      cleanup();
      traceMock.mockReset();
      traceMock.mockResolvedValue(
        makeTrace({
          navigation: {
            backLink: badPath
              ? {
                  protocolVersion: "gov01-quality-link/v1",
                  objectKey: "answer:exec-1",
                  versionKey: "exec:exec-1",
                  executionId: "exec-1",
                  caseId: 11,
                  issueId: null,
                  path: badPath,
                }
              : null,
          },
        }),
      );
      wrap(<OpsFeedbackPanel />);
      await waitFor(() => expect(screen.getByTestId("ops-feedback-trace-11")).toBeTruthy());
      fireEvent.click(screen.getByTestId("ops-feedback-trace-11"));
      await waitFor(() => expect(screen.getByTestId("ops-trace-backlink-fallback")).toBeTruthy());
      expect(screen.queryByTestId("ops-trace-quality-link")).toBeNull();
      const fallback = screen.getByTestId("ops-trace-quality-fallback");
      expect(fallback.getAttribute("href")).toBe(QUALITY_FALLBACK_PATH);
      expect(document.querySelector('a[href*="evil.com"]')).toBeNull();
      expect(screen.queryByTestId("ops-trace-open-issue-42")).toBeNull();
    }
  });

  it("切换记录与迟到响应不串单；切换时清空上一条追溯", async () => {
    casesMock.mockResolvedValue({
      total: 2,
      offset: 0,
      limit: 50,
      rows: [
        makeCase(11, "sample-1", "exec-1"),
        makeCase(12, "sample-2", "exec-12"),
      ],
    });
    let resolveCase11: (value: unknown) => void = () => undefined;
    let resolveCase12: (value: unknown) => void = () => undefined;
    let resolveCase11Again: (value: unknown) => void = () => undefined;
    traceMock
      .mockImplementationOnce(
        () =>
          new Promise((resolve) => {
            resolveCase11 = resolve;
          }),
      )
      .mockImplementationOnce(
        () =>
          new Promise((resolve) => {
            resolveCase12 = resolve;
          }),
      )
      .mockImplementationOnce(
        () =>
          new Promise((resolve) => {
            resolveCase11Again = resolve;
          }),
      );
    const trace12 = makeTrace({
      caseId: 12,
      identifiers: {
        sampleKey: "sample-2",
        questionKey: "sample-2",
        executionId: "exec-12",
        answerObjectKey: "answer:exec-12",
        replayExecutionId: null,
      },
      navigation: {
        backLink: {
          protocolVersion: "gov01-quality-link/v1",
          objectKey: "answer:exec-12",
          versionKey: "exec:exec-12",
          executionId: "exec-12",
          caseId: 12,
          issueId: null,
          path: "/data-quality?tab=governanceQuality&objectKey=answer%3Aexec-12&versionKey=exec%3Aexec-12&executionId=exec-12&caseId=12",
        },
      },
    });
    wrap(<OpsFeedbackPanel />);
    await waitFor(() => expect(screen.getByTestId("ops-feedback-trace-12")).toBeTruthy());

    fireEvent.click(screen.getByTestId("ops-feedback-trace-11"));
    await waitFor(() => expect(traceMock).toHaveBeenCalledWith(11));
    fireEvent.click(screen.getByTestId("ops-feedback-trace-12"));
    await waitFor(() => expect(traceMock).toHaveBeenCalledWith(12));
    resolveCase12(trace12);
    await waitFor(() => expect(screen.getByText("answer:exec-12")).toBeTruthy());

    // 迟到的 11 响应不得覆盖 12。
    resolveCase11(
      makeTrace({
        identifiers: { answerObjectKey: "answer:exec-11", executionId: "exec-11" },
      }),
    );
    await waitFor(() => expect(screen.getByText("answer:exec-12")).toBeTruthy());
    expect(screen.queryByText("answer:exec-11")).toBeNull();
    expect(screen.getByTestId("ops-trace-quality-link").getAttribute("href")).toContain(
      "caseId=12",
    );

    // 再切回 11（在途）：上一条 12 的链接立即清空。
    fireEvent.click(screen.getByTestId("ops-feedback-trace-11"));
    await waitFor(() => expect(traceMock).toHaveBeenCalledTimes(3));
    expect(screen.queryByText("answer:exec-12")).toBeNull();
    expect(screen.queryByTestId("ops-trace-quality-link")).toBeNull();
    resolveCase11Again(makeTrace({ caseId: 11 }));
    await waitFor(() => expect(screen.getByText("answer:exec-1")).toBeTruthy());
  });

  it("追溯 403 撤权后清空旧链接、给中文可操作错误并可重试", async () => {
    traceMock.mockResolvedValueOnce(makeTrace());
    wrap(<OpsFeedbackPanel />);
    await waitFor(() => expect(screen.getByTestId("ops-feedback-trace-11")).toBeTruthy());
    fireEvent.click(screen.getByTestId("ops-feedback-trace-11"));
    await waitFor(() => expect(screen.getByTestId("ops-trace-quality-link")).toBeTruthy());

    traceMock.mockRejectedValueOnce(
      Object.assign(new Error("forbidden"), { status: 403 }),
    );
    fireEvent.click(screen.getByTestId("ops-feedback-trace-11"));
    await waitFor(() => expect(screen.getByTestId("ops-trace-error")).toBeTruthy());
    expect(screen.getByTestId("ops-trace-error").textContent).toContain("无权查看");
    expect(screen.queryByTestId("ops-trace-quality-link")).toBeNull();
    expect(screen.queryByText("answer:exec-1")).toBeNull();
    expect(screen.getByTestId("ops-trace-retry")).toBeTruthy();

    traceMock.mockResolvedValueOnce(makeTrace());
    fireEvent.click(screen.getByTestId("ops-trace-retry"));
    await waitFor(() => expect(screen.getByTestId("ops-trace-quality-link")).toBeTruthy());
  });

  it("案件列表 403 撤权后清空旧案件与分母，不留旧证据", async () => {
    wrap(<OpsFeedbackPanel />);
    await waitFor(() => expect(screen.getByText("sample-1")).toBeTruthy());
    const forbidden = Object.assign(new Error("forbidden"), { status: 403 });
    officialMock.mockRejectedValueOnce(forbidden);
    casesMock.mockRejectedValueOnce(forbidden);
    fireEvent.click(screen.getByRole("button", { name: /刷\s*新/ }));
    await waitFor(() => expect(screen.getByText("反馈闭环加载失败")).toBeTruthy());
    expect(screen.queryByText("sample-1")).toBeNull();
  });

  it("深链 caseId 自动打开对应反馈追踪；非法 caseId 不发起请求", async () => {
    traceMock.mockResolvedValue(makeTrace());
    wrap(<OpsFeedbackPanel />, ["/retrieval-evals?caseId=11"]);
    await waitFor(() => expect(traceMock).toHaveBeenCalledWith(11));
    await waitFor(() => expect(screen.getByText("answer:exec-1")).toBeTruthy());
    expect(screen.getByTestId("ops-trace-quality-link")).toBeTruthy();

    cleanup();
    traceMock.mockReset();
    wrap(<OpsFeedbackPanel />, ["/retrieval-evals?caseId=abc"]);
    await waitFor(() => expect(screen.getByTestId("ops-feedback-trace-11")).toBeTruthy());
    expect(traceMock).not.toHaveBeenCalled();
  });

  it("长文本关联问题标题可完整渲染", async () => {
    const longTitle = "超长回答质量标题".repeat(30);
    traceMock.mockResolvedValue(
      makeTrace({
        linkedIssues: [
          {
            id: 42,
            ruleKey: "ANSWER_EVIDENCE_MISSING",
            status: "OPEN",
            title: longTitle,
            versionKey: "v1",
            owner: "IT",
            relation: "POSSIBLE",
            versionMatch: true,
            matchedBy: ["objectKey"],
          },
        ],
      }),
    );
    wrap(<OpsFeedbackPanel />);
    await waitFor(() => expect(screen.getByTestId("ops-feedback-trace-11")).toBeTruthy());
    fireEvent.click(screen.getByTestId("ops-feedback-trace-11"));
    await waitFor(() => expect(screen.getByText(new RegExp(longTitle))).toBeTruthy());
    expect(screen.getByTestId("ops-trace-relation-42").textContent).toBe("可能相关（未经确认）");
  });
});
